-- CLEARPROP schema for Supabase PostgreSQL. Run once in Supabase SQL Editor.
create table if not exists public.import_batches (
  id uuid primary key,
  source_name text not null,
  total_records integer not null default 0,
  summary jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists public.property_records (
  id uuid primary key,
  batch_id uuid not null references public.import_batches(id) on delete cascade,
  record_id text not null,
  raw_record jsonb not null,
  normalized_record jsonb not null,
  issues jsonb not null default '[]'::jsonb,
  changes jsonb not null default '[]'::jsonb,
  duplicate_group text,
  duplicate_type text,
  status text not null check (status in ('approved', 'needs_review', 'rejected')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.audit_log (
  id uuid primary key,
  batch_id uuid not null references public.import_batches(id) on delete cascade,
  record_pk uuid not null references public.property_records(id) on delete cascade,
  action text not null,
  actor text not null,
  before_state jsonb,
  after_state jsonb,
  reason text not null,
  created_at timestamptz not null default now()
);

create index if not exists idx_property_records_batch on public.property_records(batch_id);
create index if not exists idx_property_records_status on public.property_records(status);
create index if not exists idx_property_records_duplicate on public.property_records(duplicate_group);
create index if not exists idx_audit_log_batch on public.audit_log(batch_id);

-- This challenge demo uses the server-side service_role key stored only in Streamlit secrets.
-- Do NOT expose service_role keys in browser code or commit them to GitHub.
-- Because this is a public evaluator demo, avoid enabling unauthenticated direct table access.
-- Optional hardening: enable RLS on all three tables and add no anon policies.
alter table public.import_batches enable row level security;
alter table public.property_records enable row level security;
alter table public.audit_log enable row level security;
