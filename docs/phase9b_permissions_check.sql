-- Run after installation, from NEW TEST project SQL Editor. Read-only catalog checks.
-- Does not replace live JWT/tenant permission testing.
do $$
declare r record; who text; fn record; n int;
begin
  foreach who in array array['anon','authenticated'] loop
    if has_schema_privilege(who,'wealth9b','USAGE') or has_schema_privilege(who,'wealth9b','CREATE') then
      raise exception 'unexpected private schema privilege: %',who;
    end if;
    for r in select c.oid,c.relname,c.relrowsecurity from pg_class c join pg_namespace ns on ns.oid=c.relnamespace
      where ns.nspname='wealth9b' and c.relkind='r'
    loop
      if not r.relrowsecurity or has_table_privilege(who,r.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
         or has_any_column_privilege(who,r.oid,'SELECT,INSERT,UPDATE,REFERENCES')
      then raise exception 'unexpected table access: % %',who,r.relname; end if;
    end loop;
  end loop;
  select count(*) into n from pg_class c join pg_namespace ns on ns.oid=c.relnamespace
    where ns.nspname='wealth9b' and c.relkind='r';
  if n<>4 then raise exception 'unexpected table count: %',n; end if;
  if exists(select 1 from pg_policies where schemaname='wealth9b') then
    raise exception 'unexpected direct table policy';
  end if;
  select count(*) into n from pg_proc p join pg_namespace ns on ns.oid=p.pronamespace
    where ns.nspname='public' and p.proname in ('wo9b_list','wo9b_create','wo9b_get','wo9b_save',
        'wo9b_members','wo9b_invite','wo9b_respond','wo9b_revoke','wo9b_leave');
  if n<>9 then raise exception 'unexpected RPC count: %',n; end if;
  for fn in select p.oid,p.proname,p.prosecdef,p.proconfig from pg_proc p join pg_namespace ns on ns.oid=p.pronamespace
    where (ns.nspname='public' and p.proname in ('wo9b_list','wo9b_create','wo9b_get','wo9b_save',
        'wo9b_members','wo9b_invite','wo9b_respond','wo9b_revoke','wo9b_leave')) or ns.nspname='wealth9b'
  loop
    if not fn.prosecdef or not coalesce('search_path=""'=any(fn.proconfig),false)
       or has_function_privilege('anon',fn.oid,'EXECUTE')
    then raise exception 'unexpected RPC configuration: %',fn.proname; end if;
    if fn.proname like 'wo9b_%' and not has_function_privilege('authenticated',fn.oid,'EXECUTE') then
      raise exception 'missing authenticated RPC: %',fn.proname;
    end if;
    if fn.proname not like 'wo9b_%' and has_function_privilege('authenticated',fn.oid,'EXECUTE') then
      raise exception 'unexpected helper access: %',fn.proname;
    end if;
  end loop;
  raise notice 'PASS: private schema, RLS, no direct grants, restricted RPC catalog';
end $$;
