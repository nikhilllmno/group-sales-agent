-- store the latest agent-drafted email awaiting human approval
alter table public.gs_enquiries add column if not exists draft jsonb;
