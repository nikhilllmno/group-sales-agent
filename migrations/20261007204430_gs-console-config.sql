-- Agent console: editable hotel config (knowledge), tool prompts, reusable skills and a change log.
-- Code holds the defaults; a row here overrides them. Server-only (RLS on, no policies).

create table if not exists public.gs_hotel_config (
  hotel_id   text not null,
  section    text not null,
  value      jsonb not null,
  updated_at timestamptz not null default now(),
  updated_by text,
  primary key (hotel_id, section)
);
alter table public.gs_hotel_config enable row level security;

create table if not exists public.gs_tool_config (
  tool_name          text primary key,
  description        text,
  field_descriptions jsonb not null default '{}'::jsonb,
  updated_at         timestamptz not null default now(),
  updated_by         text
);
alter table public.gs_tool_config enable row level security;

create table if not exists public.gs_skills (
  id         uuid primary key default gen_random_uuid(),
  name       text not null unique,
  content    text not null,
  enabled    boolean not null default true,
  updated_at timestamptz not null default now(),
  updated_by text
);
alter table public.gs_skills enable row level security;

alter table public.gs_agent_config
  add column if not exists skills     jsonb not null default '[]'::jsonb,
  add column if not exists updated_by text;

create table if not exists public.gs_config_history (
  id     uuid primary key default gen_random_uuid(),
  kind   text not null,          -- agent | tool | skill | config
  key    text not null,
  before jsonb,
  after  jsonb,
  by     text,
  at     timestamptz not null default now()
);
create index if not exists gs_config_history_key_idx on public.gs_config_history(kind, key, at desc);
alter table public.gs_config_history enable row level security;
