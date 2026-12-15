-- Per-turn agent trace (steps: planner, deployer, pricing, availability, compose ...) for the
-- in-app observability panel. One trace per plan version.
alter table public.gs_plans add column if not exists trace jsonb;
