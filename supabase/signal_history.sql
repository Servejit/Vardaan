-- Run once in the SQL Editor of the shared 6thense-Vardaan Supabase project.
create table if not exists public.signal_history (
 id uuid primary key default gen_random_uuid(),
 trade_date date not null,
 symbol text not null,
 side text not null check (side in ('BUY','SELL')),
 entry_price numeric(18,4) not null,
 target_price numeric(18,4) not null,
 status text not null default 'RUNNING' check (status in ('RUNNING','HIT')),
 signal_at timestamptz not null,
 target_hit_at timestamptz,
 created_at timestamptz not null default now()
);
create index if not exists signal_history_trade_date_symbol_idx
 on public.signal_history (trade_date,symbol,signal_at);
create unique index if not exists signal_history_one_running_per_stock_day
 on public.signal_history (trade_date,symbol) where status='RUNNING';
alter table public.signal_history enable row level security;
revoke all on public.signal_history from anon, authenticated;
grant all on public.signal_history to service_role;

create or replace function public.advance_signal_history(
 p_symbol text,p_side text,p_live_price numeric,p_entry_price numeric,p_target_price numeric,p_now timestamptz
) returns jsonb language plpgsql security definer set search_path=public as $$
declare
 v_symbol text:=upper(trim(p_symbol)); v_side text:=upper(trim(p_side));
 v_trade_date date:=(p_now at time zone 'Asia/Kolkata')::date;
 v_active public.signal_history%rowtype; v_hits integer;
begin
 if auth.role()<>'service_role' then raise exception 'service role required'; end if;
 if v_symbol='' or v_side not in ('BUY','SELL') then raise exception 'invalid signal'; end if;
 perform pg_advisory_xact_lock(hashtext(v_trade_date::text||':'||v_symbol));
 select * into v_active from public.signal_history
  where trade_date=v_trade_date and symbol=v_symbol and status='RUNNING'
  order by signal_at desc limit 1 for update;
 if found then
  if (v_active.side='BUY' and p_live_price>=v_active.target_price)
     or (v_active.side='SELL' and p_live_price<=v_active.target_price) then
   update public.signal_history set status='HIT',target_hit_at=p_now
    where id=v_active.id returning * into v_active;
  else
   return jsonb_build_object('action','RUNNING','trade',to_jsonb(v_active));
  end if;
 end if;
 select count(*) into v_hits from public.signal_history
  where trade_date=v_trade_date and symbol=v_symbol and status='HIT';
 if v_hits>=10 then return jsonb_build_object('action','LIMIT_REACHED','hit_count',v_hits); end if;
 -- Keep only the current trading day's history. This runs only when a new
 -- signal is actually about to be inserted, not on ordinary sidebar reads.
 if exists (select 1 from public.signal_history where trade_date < v_trade_date) then
  -- Serialize only the one-time cleanup; ordinary signals avoid this lock.
  perform pg_advisory_xact_lock(hashtext('signal_history_cleanup:'||v_trade_date::text));
  if exists (select 1 from public.signal_history where trade_date < v_trade_date) then
   delete from public.signal_history where trade_date < v_trade_date;
  end if;
 end if;

 insert into public.signal_history(trade_date,symbol,side,entry_price,target_price,status,signal_at)
 values(v_trade_date,v_symbol,v_side,p_entry_price,p_target_price,'RUNNING',p_now)
 returning * into v_active;
 return jsonb_build_object('action','STARTED','trade',to_jsonb(v_active),'hit_count',v_hits);
end; $$;
revoke all on function public.advance_signal_history(text,text,numeric,numeric,numeric,timestamptz)
 from public,anon,authenticated;
grant execute on function public.advance_signal_history(text,text,numeric,numeric,numeric,timestamptz)
 to service_role;
