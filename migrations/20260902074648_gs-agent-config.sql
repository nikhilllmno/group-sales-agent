-- Editable overrides for AI agent prompts/models. Code holds the defaults; a row here
-- (if present) overrides the system prompt and/or model for that agent. Server-only.
create table if not exists public.gs_agent_config (
  agent_id      text primary key,
  system_prompt text,
  model         text,
  updated_at    timestamptz not null default now()
);
alter table public.gs_agent_config enable row level security;
