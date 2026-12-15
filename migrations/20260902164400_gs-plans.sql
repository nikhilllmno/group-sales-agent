-- Versioned booking Plan (the single source of truth, shaped like the intake form).
-- One row per turn: plan_v1, plan_v2, ... Full history kept (append-only).
create table if not exists public.gs_plans (
  id          uuid primary key default gen_random_uuid(),
  deal_id     text not null,
  version     int  not null,
  fields      jsonb,          -- intake-form-shaped current values (facts are read from here)
  assumptions jsonb,          -- list of strings (e.g. "conference room: none assumed")
  open_items  jsonb,          -- list of strings (still needed / to confirm)
  narrative   text,           -- short human-readable summary of what the guest wants
  plan_md     text,           -- rendered markdown of the plan
  created_at  timestamptz not null default now()
);
create index if not exists gs_plans_deal_idx on public.gs_plans(deal_id, version);
alter table public.gs_plans enable row level security;
