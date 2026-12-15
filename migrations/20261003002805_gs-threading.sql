-- Email threading: link every message by RFC 5322 Message-ID so replies join their deal,
-- and separate chat-simulator deals from real email leads.

alter table public.gs_emails
  add column if not exists cc_addrs    jsonb not null default '[]'::jsonb,
  add column if not exists in_reply_to text,
  add column if not exists refs        jsonb not null default '[]'::jsonb;

create unique index if not exists gs_emails_message_id_uq
  on public.gs_emails(message_id) where message_id is not null;

alter table public.gs_enquiries
  add column if not exists channel text not null default 'email',
  add column if not exists subject text;

update public.gs_enquiries set channel = 'chat' where thread_id like 'chat-%';
