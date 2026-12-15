-- Slack thread of a guest query (top-level so the events handler can look it up).
alter table public.gs_enquiries add column if not exists slack_ts text;
create index if not exists gs_enquiries_slack_ts_idx on public.gs_enquiries(slack_ts);
