"""CSV ingestion pipeline: normalization, deterministic validation and duplicate detection."""
from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any
import hashlib
import re

from .normalizer import normalize_record


def _identity(record: dict[str, Any]) -> tuple[str, str, str] | None:
    address = re.sub(r"[^a-z0-9]", "", str(record.get("address", "")).casefold())
    city = re.sub(r"\s+", " ", str(record.get("city", "")).casefold()).strip()
    state = str(record.get("state", "")).upper().strip()
    if not address or not city or not state:
        return None
    return address, city, state


def _property_id(record: dict[str, Any]) -> str:
    """The source `id` is a candidate property identifier; record_id is row-specific."""
    return str(record.get("id", "")).strip().casefold()


def _group_id(members: list[str]) -> str:
    seed = "|".join(sorted(members))
    return "DUP-" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8].upper()


class _UnionFind:
    def __init__(self, size: int):
        self.parent = list(range(size))

    def find(self, value: int) -> int:
        while self.parent[value] != value:
            self.parent[value] = self.parent[self.parent[value]]
            value = self.parent[value]
        return value

    def union(self, left: int, right: int) -> None:
        a, b = self.find(left), self.find(right)
        if a != b:
            self.parent[b] = a


def process_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize rows and identify exact/near duplicate candidates without auto-merging."""
    processed: list[dict[str, Any]] = []
    for index, raw in enumerate(rows, start=1):
        normalized, changes, issues = normalize_record(raw)
        external_id = str(normalized.get("record_id") or normalized.get("id") or f"ROW-{index:04d}")
        processed.append({
            "record_id": external_id,
            "raw_record": dict(raw),
            "normalized_record": normalized,
            "changes": changes,
            "issues": issues,
            "duplicate_group": None,
            "duplicate_type": None,
            "status": "needs_review" if issues else "approved",
        })

    # Exact candidate clusters use either a repeated source property ID or a repeated
    # normalized address/city/state tuple. Multiple match signals are unioned into one group.
    exact_uf = _UnionFind(len(processed))
    id_owner: dict[str, int] = {}
    addr_owner: dict[tuple[str, str, str], int] = {}
    id_conflicts: set[int] = set()
    for i, item in enumerate(processed):
        record = item["normalized_record"]
        pid = _property_id(record)
        if pid:
            if pid in id_owner:
                other = id_owner[pid]
                exact_uf.union(i, other)
                if _identity(processed[other]["normalized_record"]) != _identity(record):
                    id_conflicts.update((i, other))
            else:
                id_owner[pid] = i
        addr = _identity(record)
        if addr:
            if addr in addr_owner:
                exact_uf.union(i, addr_owner[addr])
            else:
                addr_owner[addr] = i

    exact_groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(processed)):
        exact_groups[exact_uf.find(i)].append(i)
    assigned: set[int] = set()
    for indices in exact_groups.values():
        if len(indices) <= 1:
            continue
        assigned.update(indices)
        ids = [processed[i]["record_id"] for i in indices]
        group_id = _group_id(ids)
        is_id_conflict = any(i in id_conflicts for i in indices)
        same_address = len({_identity(processed[i]["normalized_record"]) for i in indices}) == 1
        duplicate_type = "exact" if same_address and not is_id_conflict else "property_id_conflict"
        code = "DUPLICATE_EXACT" if duplicate_type == "exact" else "DUPLICATE_PROPERTY_ID"
        message = (
            "Another imported row has the same normalized address, city and state. Review before merging."
            if duplicate_type == "exact" else
            "The same source property ID appears with conflicting address details. Verify identity before merging."
        )
        for i in indices:
            item = processed[i]
            item["duplicate_group"] = group_id
            item["duplicate_type"] = duplicate_type
            item["status"] = "needs_review"
            item["issues"].append({"code": code, "field": "id" if duplicate_type != "exact" else "address", "severity": "review", "message": message})

    # Near-match candidates: same locality and house number, with a cautious string threshold.
    near_uf = _UnionFind(len(processed))
    possible_pairs: list[tuple[int, int, float]] = []
    remaining = [(i, _identity(item["normalized_record"])) for i, item in enumerate(processed) if i not in assigned]
    for pos, (i, key_a) in enumerate(remaining):
        if not key_a:
            continue
        for j, key_b in remaining[pos + 1:]:
            if not key_b or key_a[1:] != key_b[1:]:
                continue
            num_a = re.match(r"\d+", key_a[0])
            num_b = re.match(r"\d+", key_b[0])
            if not num_a or not num_b or num_a.group() != num_b.group():
                continue
            similarity = SequenceMatcher(None, key_a[0], key_b[0]).ratio()
            if similarity >= 0.93 and key_a[0] != key_b[0]:
                near_uf.union(i, j)
                possible_pairs.append((i, j, similarity))

    near_groups: dict[int, list[int]] = defaultdict(list)
    for i, _ in remaining:
        near_groups[near_uf.find(i)].append(i)
    similarity_by_root: dict[int, float] = defaultdict(float)
    for i, j, similarity in possible_pairs:
        root = near_uf.find(i)
        similarity_by_root[root] = max(similarity_by_root[root], similarity)
    for root, indices in near_groups.items():
        if len(indices) <= 1:
            continue
        ids = [processed[i]["record_id"] for i in indices]
        group_id = _group_id(ids)
        similarity = similarity_by_root[root]
        for i in indices:
            item = processed[i]
            item["duplicate_group"] = group_id
            item["duplicate_type"] = "possible"
            item["status"] = "needs_review"
            item["issues"].append({
                "code": "DUPLICATE_POSSIBLE", "field": "address", "severity": "review",
                "message": f"Possible near-duplicate detected (address similarity {similarity:.0%}); human confirmation required.",
            })

    return processed


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = defaultdict(int)
    for item in records:
        for issue in item.get("issues", []):
            counts[issue["code"]] += 1
    fixed = sum(len(item.get("changes", [])) for item in records)
    return {
        "total": len(records),
        "approved": sum(item.get("status") == "approved" for item in records),
        "needs_review": sum(item.get("status") == "needs_review" for item in records),
        "rejected": sum(item.get("status") == "rejected" for item in records),
        "auto_changes": fixed,
        "issue_counts": dict(sorted(counts.items())),
    }
