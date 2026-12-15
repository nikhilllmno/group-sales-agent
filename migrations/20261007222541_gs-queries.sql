-- Master orchestrator: each email deal has a kind (group sales, guest query, other), guest-query
-- state (Slack loop), the guest knowledge base, and Slack event dedup. Server-only.
alter table public.gs_enquiries
  add column if not exists kind  text not null default 'group',
  add column if not exists query jsonb;

create table if not exists public.gs_kb_docs (
  hotel_id   text primary key,
  content    text not null,
  updated_at timestamptz not null default now(),
  updated_by text
);
alter table public.gs_kb_docs enable row level security;

create table if not exists public.gs_slack_events (
  event_id text primary key,
  at       timestamptz not null default now()
);
alter table public.gs_slack_events enable row level security;
