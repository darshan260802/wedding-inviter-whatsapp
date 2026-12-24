-- Replace __DIGEST__ with SHA-256 of the deployment secret before applying.
create schema if not exists inviter;
revoke all on schema inviter from public,anon,authenticated;
create table inviter.records (
 k text primary key, v text not null, expires timestamptz, created timestamptz default now()
);
-- Values are encrypted, so compressing them only slows large saves down.
alter table inviter.records alter column v set storage external;
alter table inviter.records enable row level security;
create index records_expiry on inviter.records(expires) where expires is not null;
create or replace function public.inviter_store(token text, op text, item text, payload text, ttl integer)
returns text language plpgsql security definer set search_path='' set statement_timeout='20s' as $$
declare result text;
begin
 if token is null or encode(sha256(convert_to(token,'UTF8')),'hex') <> '__DIGEST__' then
  raise insufficient_privilege;
 end if;
 if op='read' then
  select v into result from inviter.records where k=item and (expires is null or expires>now());
 elsif op='take' then
  delete from inviter.records where k=(select k from inviter.records where k like 'cmd/%' and expires>now() order by created for update skip locked limit 1) returning v into result;
 elsif op='delete' then
  delete from inviter.records where k=item;
 elsif op='put' then
  insert into inviter.records(k,v,expires) values(item,payload,now()+ttl*interval '1 second')
  on conflict(k) do update set v=excluded.v, expires=excluded.expires returning 'ok' into result;
 elsif op='create' then
  insert into inviter.records(k,v,expires) values(item,payload,now()+ttl*interval '1 second')
  on conflict(k) do update set v=excluded.v, expires=excluded.expires where inviter.records.expires<=now() returning 'ok' into result;
 end if;
 if random()<0.02 then delete from inviter.records where expires<=now(); end if;
 return result;
end $$;
revoke all on function public.inviter_store from public;
grant execute on function public.inviter_store to anon;
