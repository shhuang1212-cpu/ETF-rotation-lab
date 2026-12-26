-- Run only in a NEW test project. Review before executing. No service-role use in app.
begin;
create table public.wealth_os_demo_ledgers (
    owner_id uuid primary key references auth.users(id) on delete cascade,
    revision bigint not null default 1 check (revision >= 1),
    ledger jsonb not null check (
        jsonb_typeof(ledger) = 'object'
        and ledger @> '{"schema_version":2,"mode":"demo"}'::jsonb
        and octet_length(ledger::text) <= 5000000
    ),
    updated_at timestamptz not null default now()
);
alter table public.wealth_os_demo_ledgers enable row level security;
alter table public.wealth_os_demo_ledgers force row level security;
revoke all on public.wealth_os_demo_ledgers from public, anon, authenticated;
grant select on public.wealth_os_demo_ledgers to authenticated;
grant insert (owner_id, revision, ledger) on public.wealth_os_demo_ledgers to authenticated;
grant update (revision, ledger) on public.wealth_os_demo_ledgers to authenticated;
create policy own_select on public.wealth_os_demo_ledgers
for select to authenticated using ((select auth.uid()) = owner_id);
create policy own_insert on public.wealth_os_demo_ledgers
for insert to authenticated with check ((select auth.uid()) = owner_id and revision = 1);
create policy own_update on public.wealth_os_demo_ledgers
for update to authenticated using ((select auth.uid()) = owner_id)
with check ((select auth.uid()) = owner_id);
-- Enforce sequential revisions, independently of client behavior.
create function public.wealth_os_demo_revision_guard() returns trigger
language plpgsql security invoker set search_path = pg_catalog as $$
begin
    if new.owner_id <> old.owner_id or new.revision <> old.revision+1 then
        raise exception 'invalid owner or revision';
    end if;
    new.updated_at := now();
    return new;
end;
$$;
revoke all on function public.wealth_os_demo_revision_guard() from public, anon, authenticated;
create trigger wealth_os_demo_revision_guard
before update on public.wealth_os_demo_ledgers
for each row execute function public.wealth_os_demo_revision_guard();
commit;
