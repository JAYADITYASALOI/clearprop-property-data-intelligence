import unittest
from core.normalizer import normalize_record, parse_number, parse_date
from core.pipeline import process_rows, summarize


class NormalizerTests(unittest.TestCase):
    def test_currency_and_units_parse(self):
        self.assertEqual(parse_number("$144,000.0"), 144000)
        self.assertEqual(parse_number("2,630 sqft"), 2630)
        self.assertEqual(parse_number("1.5"), 1.5)

    def test_date_formats_normalize(self):
        self.assertEqual(parse_date("2026/03/09"), "2026-03-09")
        self.assertEqual(parse_date("17-11-2026"), "2026-11-17")

    def test_ambiguous_date_is_not_guessed(self):
        self.assertIsNone(parse_date("02-04-2026"))

    def test_never_infers_missing_zip(self):
        raw = {"address": "1 Main St", "city": "Dallas", "state": "tx", "zip": "", "list_price": "100000"}
        normalized, _, issues = normalize_record(raw)
        self.assertEqual(normalized["zip"], "")
        self.assertIn("ZIP_MISSING", {i["code"] for i in issues})

    def test_whitespace_normalization_records_before_and_after(self):
        raw = {"address": "  1 Main St  ", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "100000"}
        normalized, changes, _ = normalize_record(raw)
        address_change = next(change for change in changes if change["field"] == "address")
        self.assertEqual(normalized["address"], "1 Main St")
        self.assertEqual(address_change["before"], "  1 Main St  ")
        self.assertEqual(address_change["after"], "1 Main St")

    def test_suspicious_price_is_flagged_not_repaired(self):
        raw = {"address": "1 Main St", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "9999999"}
        normalized, _, issues = normalize_record(raw)
        self.assertEqual(normalized["list_price"], 9999999)
        self.assertIn("PRICE_OUTLIER", {i["code"] for i in issues})


class PipelineTests(unittest.TestCase):
    def test_exact_duplicate_group_is_reviewed_not_merged(self):
        base = {"address": "10 Oak Rd", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "150000", "record_id": "A"}
        second = {**base, "record_id": "B", "source": "Partner Feed", "list_price": "155000"}
        result = process_rows([base, second])
        self.assertEqual(result[0]["duplicate_group"], result[1]["duplicate_group"])
        self.assertEqual(result[0]["status"], "needs_review")
        self.assertEqual(result[1]["status"], "needs_review")
        self.assertEqual(len(result), 2)

    def test_different_house_number_not_duplicate(self):
        a = {"address": "10 Oak Rd", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "150000"}
        b = {"address": "12 Oak Rd", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "150000"}
        result = process_rows([a, b])
        self.assertIsNone(result[0]["duplicate_group"])
        self.assertIsNone(result[1]["duplicate_group"])

    def test_repeated_property_id_with_conflicting_address_is_flagged(self):
        a = {"record_id": "R-1", "id": "P-9", "address": "10 Oak Rd", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "150000"}
        b = {"record_id": "R-2", "id": "P-9", "address": "12 Pine Rd", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "155000"}
        result = process_rows([a, b])
        self.assertEqual(result[0]["duplicate_group"], result[1]["duplicate_group"])
        self.assertEqual(result[0]["duplicate_type"], "property_id_conflict")
        self.assertIn("DUPLICATE_PROPERTY_ID", {x["code"] for x in result[1]["issues"]})

    def test_near_duplicate_requires_same_house_number_and_locality(self):
        a = {"record_id": "A", "address": "123 Walnut Dr", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "150000"}
        b = {"record_id": "B", "address": "123 Walnut Drr", "city": "Dallas", "state": "TX", "zip": "75236", "list_price": "152000"}
        result = process_rows([a, b])
        self.assertEqual(result[0]["duplicate_group"], result[1]["duplicate_group"])
        self.assertEqual(result[0]["duplicate_type"], "possible")

    def test_summary_counts_issues(self):
        rows = process_rows([{"address": "", "city": "Dallas", "state": "TX", "zip": "", "list_price": ""}])
        summary = summarize(rows)
        self.assertEqual(summary["total"], 1)
        self.assertEqual(summary["needs_review"], 1)
        self.assertGreaterEqual(summary["issue_counts"].get("MISSING_REQUIRED", 0), 1)


if __name__ == "__main__":
    unittest.main()
