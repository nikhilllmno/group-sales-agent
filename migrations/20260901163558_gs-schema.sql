-- Group sales agent schema. Server-only tables (accessed by the backend admin key);
-- RLS enabled with no anon/authenticated policies -> locked to the backend.

-- enquiry state (the durable EnquiryState; conversation memory lives in mem0)
create table if not exists public.gs_enquiries (
  id                uuid primary key default gen_random_uuid(),
  thread_id         text unique not null,
  hotel_id          text not null,
  status            text not null default 'COLLECTING',
  company           text,
  contact_name      text,
  client_email      text,
  facts             jsonb not null default '{}'::jsonb,
  assumptions       jsonb not null default '[]'::jsonb,
  quote             jsonb,
  displacement      jsonb,
  budget            jsonb,
  negotiation_round int  not null default 0,
  discount_given    numeric not null default 0,
  overrides         jsonb not null default '[]'::jsonb,
  pending_confirms  jsonb not null default '[]'::jsonb,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);

-- email thread (transcript; each row a message)
create table if not exists public.gs_emails (
  id           uuid primary key default gen_random_uuid(),
  thread_id    text not null,
  direction    text not null,            -- inbound | outbound
  from_addr    text,
  to_addr      text,
  subject      text,
  body         text,
  sent_at      timestamptz,
  message_id   text,
  ai_extracted jsonb,
  created_at   timestamptz not null default now()
);
create index if not exists gs_emails_thread_idx on public.gs_emails(thread_id, created_at);

-- append-only audit log (provenance of every number/decision)
create table if not exists public.gs_audit (
  id        uuid primary key default gen_random_uuid(),
  thread_id text,
  event     text not null,
  payload   jsonb,
  at        timestamptz not null default now()
);
create index if not exists gs_audit_thread_idx on public.gs_audit(thread_id, at);

-- PMS inventory (rooms have counts; spaces are unit rows with total=1)
create table if not exists public.gs_pms_inventory (
  hotel_id    text not null,
  resource_id text not null,
  kind        text not null default 'room',   -- room | space
  date        date not null,
  total       int  not null,
  sold        int  not null default 0,
  primary key (hotel_id, resource_id, date)
);

-- PMS holds (rooms per-night; space holds carry a time window)
create table if not exists public.gs_pms_holds (
  id          uuid primary key default gen_random_uuid(),
  hotel_id    text not null,
  resource_id text not null,
  kind        text not null default 'room',
  start_date  date,
  end_date    date,
  start_ts    timestamptz,
  end_ts      timestamptz,
  qty         int  not null default 1,
  status      text not null default 'ACTIVE', -- ACTIVE | RELEASED | CONFIRMED | EXPIRED
  expires_at  timestamptz,
  thread_id   text,
  created_at  timestamptz not null default now()
);
create index if not exists gs_holds_res_idx on public.gs_pms_holds(hotel_id, resource_id, status);

-- keep updated_at fresh on enquiries
create or replace function public.gs_touch_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end $$;

drop trigger if exists gs_enquiries_touch on public.gs_enquiries;
create trigger gs_enquiries_touch before update on public.gs_enquiries
  for each row execute function public.gs_touch_updated_at();

-- server-only: enable RLS with no policies (admin key bypasses; nothing else can read/write)
alter table public.gs_enquiries     enable row level security;
alter table public.gs_emails        enable row level security;
alter table public.gs_audit         enable row level security;
alter table public.gs_pms_inventory enable row level security;
alter table public.gs_pms_holds     enable row level security;
