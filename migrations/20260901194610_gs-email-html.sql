-- Store the formatted HTML body for outbound proposal/clarifier emails, so the
-- thread history renders the same formatted email the client received.
alter table public.gs_emails add column if not exists html text;
