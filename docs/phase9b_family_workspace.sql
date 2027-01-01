-- Phase 9B V0.31.0. NEW isolated Supabase TEST project only.
-- Run as project database owner in SQL Editor. No data migration. No exposed tables.
-- All calls use the caller's Auth JWT. SECURITY DEFINER is required for private tables;
-- each public RPC checks identity and scope explicitly. Do not grant table access.
begin;
create schema wealth9b;
revoke all on schema wealth9b from public, anon, authenticated;
create table wealth9b.family (
    id uuid primary key default pg_catalog.gen_random_uuid(),
    owner_id uuid not null references auth.users(id) on delete cascade,
    label text not null check (char_length(label) between 1 and 40),
    created_at timestamptz not null default now()
);
create table wealth9b.member (
    family_id uuid not null references wealth9b.family(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    role text not null check (role in ('editor','viewer')),
    primary key (family_id,user_id)
);
create index wo9b_member_user on wealth9b.member(user_id);
create table wealth9b.invite (
    id uuid primary key default pg_catalog.gen_random_uuid(),
    family_id uuid not null references wealth9b.family(id) on delete cascade,
    recipient_id uuid not null references auth.users(id) on delete cascade,
    role text not null check (role in ('editor','viewer')),
    expires_at timestamptz not null default (now()+interval '7 days'),
    unique(family_id,recipient_id)
);
create index wo9b_invite_recipient on wealth9b.invite(recipient_id);
create table wealth9b.snapshot (
    family_id uuid primary key references wealth9b.family(id) on delete cascade,
    revision bigint not null check (revision >= 1),
    as_of date not null,
    -- Integer NTD, unknown = NULL, no free-text or personal identifiers.
    cash bigint check (cash between 0 and 1000000000000),
    investments bigint check (investments between 0 and 1000000000000),
    other_assets bigint check (other_assets between 0 and 1000000000000),
    debt bigint check (debt between 0 and 1000000000000),
    monthly_income bigint check (monthly_income between 0 and 1000000000000),
    monthly_expenses bigint check (monthly_expenses between 0 and 1000000000000),
    monthly_debt bigint check (monthly_debt between 0 and 1000000000000),
    monthly_reserve bigint check (monthly_reserve between 0 and 1000000000000),
    updated_at timestamptz not null default now()
);
-- RLS default deny, even if someone mistakenly grants privileges later.
alter table wealth9b.family enable row level security;
alter table wealth9b.member enable row level security;
alter table wealth9b.invite enable row level security;
alter table wealth9b.snapshot enable row level security;
revoke all on all tables in schema wealth9b from public, anon, authenticated;
-- No policies or direct CRUD grants: access only via the narrow RPCs below.
create function wealth9b.actor() returns uuid
language plpgsql security definer set search_path = '' as $$
declare u uuid := auth.uid();
begin
    if u is null or not exists (
      select 1 from auth.users a where a.id=u and a.email_confirmed_at is not null
      and (a.banned_until is null or a.banned_until <= now())
    ) then raise exception 'authentication required' using errcode='42501'; end if;
    return u;
end; $$;
create function wealth9b.scope(p_family uuid, p_actor uuid) returns text
language sql stable security definer set search_path = '' as $$
    select case when f.owner_id=p_actor then 'owner' else m.role end
    from wealth9b.family f left join wealth9b.member m
    on m.family_id=f.id and m.user_id=p_actor where f.id=p_family;
$$;
-- Serialize writes/authorization changes by family. A read locks shared, mutations exclusive.
-- Membership is checked AFTER acquiring the lock. Missing and forbidden share an error.
create function wealth9b.require_scope(p_family uuid,p_actor uuid,p_write boolean,p_roles text[])
returns text language plpgsql security definer set search_path = '' as $$
declare r text;
begin
    -- Never hold arbitrary households' locks for an unauthorized caller.
    r := wealth9b.scope(p_family,p_actor);
    if r is null or not (r=any(p_roles)) then
        raise exception 'access denied' using errcode='42501';
    end if;
    if p_write then
        perform 1 from wealth9b.family f where f.id=p_family for update;
    else
        perform 1 from wealth9b.family f where f.id=p_family for share;
    end if;
    r := wealth9b.scope(p_family,p_actor);
    if r is null or not (r=any(p_roles)) then
        raise exception 'access denied' using errcode='42501';
    end if;
    return r;
end; $$;
revoke all on all functions in schema wealth9b from public, anon, authenticated;

create function public.wo9b_list() returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor(); families jsonb; invitations jsonb;
begin
    select coalesce(jsonb_agg(jsonb_build_object('id',f.id,'label',f.label,'role',
        case when f.owner_id=u then 'owner' else m.role end) order by f.label,f.id),'[]'::jsonb)
      into families from wealth9b.family f left join wealth9b.member m
      on m.family_id=f.id and m.user_id=u where f.owner_id=u or m.user_id=u;
    select coalesce(jsonb_agg(jsonb_build_object('id',i.id,'label',f.label,'role',i.role,
      'expires_at',i.expires_at) order by i.expires_at),'[]'::jsonb)
      into invitations from wealth9b.invite i join wealth9b.family f on f.id=i.family_id
      where i.recipient_id=u and i.expires_at>now();
    return jsonb_build_object('families',families,'invitations',invitations);
end; $$;

create function public.wo9b_create(p_label text) returns uuid
language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor(); fid uuid;
begin
    if p_label is null or char_length(btrim(p_label)) not between 1 and 40
      or p_label ~ '[[:cntrl:]]' then raise exception 'invalid label' using errcode='22023'; end if;
    -- Serialize per account, bound pilot resource usage.
    perform 1 from auth.users a where a.id=u for update;
    if (select count(*) from wealth9b.family f where f.owner_id=u)>=5 then
        raise exception 'test workspace limit' using errcode='22023';
    end if;
    insert into wealth9b.family(owner_id,label) values(u,btrim(p_label)) returning id into fid;
    return fid;
end; $$;

create function public.wo9b_get(p_family uuid) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor(); r text; f record; s jsonb;
begin
    r:=wealth9b.require_scope(p_family,u,false,array['owner','editor','viewer']);
    select id,label into f from wealth9b.family where id=p_family;
    select to_jsonb(x)-'family_id' into s from wealth9b.snapshot x where x.family_id=p_family;
    return jsonb_build_object('id',f.id,'label',f.label,'role',r,'snapshot',s);
end; $$;

create function public.wo9b_save(p_family uuid,p_revision bigint,p_as_of date,
    p_cash bigint,p_investments bigint,p_other_assets bigint,p_debt bigint,
    p_monthly_income bigint,p_monthly_expenses bigint,p_monthly_debt bigint,p_monthly_reserve bigint)
returns bigint language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor(); oldrev bigint; newrev bigint;
begin
    perform wealth9b.require_scope(p_family,u,true,array['owner','editor']);
    if p_revision is null or p_revision<0 or p_as_of is null
       or p_as_of<date '2000-01-01' or p_as_of>(now() at time zone 'Asia/Taipei')::date then
       raise exception 'invalid revision or date' using errcode='22023'; end if;
    select revision into oldrev from wealth9b.snapshot where family_id=p_family;
    if coalesce(oldrev,0)<>p_revision then
        raise exception 'revision conflict' using errcode='23505';
    end if;
    newrev:=p_revision+1;
    insert into wealth9b.snapshot(family_id,revision,as_of,cash,investments,other_assets,debt,
      monthly_income,monthly_expenses,monthly_debt,monthly_reserve)
      values(p_family,newrev,p_as_of,p_cash,p_investments,p_other_assets,p_debt,
      p_monthly_income,p_monthly_expenses,p_monthly_debt,p_monthly_reserve)
      on conflict(family_id) do update set revision=excluded.revision,as_of=excluded.as_of,
      cash=excluded.cash,investments=excluded.investments,other_assets=excluded.other_assets,
      debt=excluded.debt,monthly_income=excluded.monthly_income,monthly_expenses=excluded.monthly_expenses,
      monthly_debt=excluded.monthly_debt,monthly_reserve=excluded.monthly_reserve,updated_at=now();
    return newrev;
end; $$;

create function public.wo9b_members(p_family uuid) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor(); m jsonb; i jsonb;
begin
    perform wealth9b.require_scope(p_family,u,false,array['owner']);
    select coalesce(jsonb_agg(jsonb_build_object('id',x.user_id,'email',a.email,'role',x.role)
      order by x.user_id),'[]'::jsonb) into m from wealth9b.member x join auth.users a on a.id=x.user_id
      where x.family_id=p_family;
    select coalesce(jsonb_agg(jsonb_build_object('id',x.id,'email',a.email,'role',x.role,'expires_at',x.expires_at)
      order by x.expires_at),'[]'::jsonb) into i from wealth9b.invite x join auth.users a on a.id=x.recipient_id
      where x.family_id=p_family and x.expires_at>now();
    return jsonb_build_object('members',m,'invitations',i);
end; $$;

create function public.wo9b_invite(p_family uuid,p_email text,p_role text) returns uuid
language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor(); target uuid; iid uuid;
begin
    perform wealth9b.require_scope(p_family,u,true,array['owner']);
    if p_role is null or p_role not in ('editor','viewer') or p_email is null
      or char_length(p_email)>254 then raise exception 'invalid invite' using errcode='22023'; end if;
    -- Closed pilot, only pre-provisioned and confirmed accounts. Bind to UUID, not mutable email.
    select a.id into target from auth.users a where lower(a.email)=lower(btrim(p_email))
      and a.email_confirmed_at is not null and (a.banned_until is null or a.banned_until<=now());
    if target is null or target=u or exists(select 1 from wealth9b.member
        where family_id=p_family and user_id=target) then
        raise exception 'invite unavailable' using errcode='22023'; end if;
    if (select count(*) from wealth9b.member where family_id=p_family)
       +(select count(*) from wealth9b.invite where family_id=p_family and expires_at>now()
         and recipient_id<>target)>=20 then raise exception 'test member limit' using errcode='22023'; end if;
    delete from wealth9b.invite where family_id=p_family and expires_at<=now();
    insert into wealth9b.invite(family_id,recipient_id,role) values(p_family,target,p_role)
      on conflict(family_id,recipient_id) do update set role=excluded.role,
      expires_at=excluded.expires_at,id=pg_catalog.gen_random_uuid() returning id into iid;
    return iid;
end; $$;

create function public.wo9b_respond(p_invite uuid,p_accept boolean) returns boolean
language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor(); i record; fid uuid;
begin
    if p_accept is null then raise exception 'invalid response' using errcode='22023'; end if;
    select family_id into fid from wealth9b.invite where id=p_invite and recipient_id=u and expires_at>now();
    if fid is null then raise exception 'invite unavailable' using errcode='42501'; end if;
    perform 1 from wealth9b.family where id=fid for update;
    select * into i from wealth9b.invite where id=p_invite and recipient_id=u and expires_at>now();
    if not found then raise exception 'invite unavailable' using errcode='42501'; end if;
    if p_accept then
        insert into wealth9b.member(family_id,user_id,role) values(i.family_id,u,i.role)
          on conflict(family_id,user_id) do nothing;
    end if;
    delete from wealth9b.invite where id=p_invite;
    return true;
end; $$;

create function public.wo9b_revoke(p_family uuid,p_target uuid,p_kind text) returns boolean
language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor();
begin
    perform wealth9b.require_scope(p_family,u,true,array['owner']);
    if p_kind='member' then
        delete from wealth9b.member where family_id=p_family and user_id=p_target;
        delete from wealth9b.invite where family_id=p_family and recipient_id=p_target;
    elsif p_kind='invite' then
        delete from wealth9b.invite where family_id=p_family and id=p_target;
    else raise exception 'invalid revoke' using errcode='22023'; end if;
    return true;
end; $$;
create function public.wo9b_leave(p_family uuid) returns boolean
language plpgsql security definer set search_path = '' as $$
declare u uuid := wealth9b.actor();
begin
    perform wealth9b.require_scope(p_family,u,true,array['editor','viewer']);
    delete from wealth9b.member where family_id=p_family and user_id=u;
    return true;
end; $$;
-- Function privileges are explicit, including defaults granted by Supabase.
revoke all on function public.wo9b_list(),public.wo9b_create(text),public.wo9b_get(uuid),
 public.wo9b_save(uuid,bigint,date,bigint,bigint,bigint,bigint,bigint,bigint,bigint,bigint),
 public.wo9b_members(uuid),public.wo9b_invite(uuid,text,text),public.wo9b_respond(uuid,boolean),
 public.wo9b_revoke(uuid,uuid,text),public.wo9b_leave(uuid) from public,anon,authenticated;
grant execute on function public.wo9b_list(),public.wo9b_create(text),public.wo9b_get(uuid),
 public.wo9b_save(uuid,bigint,date,bigint,bigint,bigint,bigint,bigint,bigint,bigint,bigint),
 public.wo9b_members(uuid),public.wo9b_invite(uuid,text,text),public.wo9b_respond(uuid,boolean),
 public.wo9b_revoke(uuid,uuid,text),public.wo9b_leave(uuid) to authenticated;
notify pgrst,'reload schema';
commit;
