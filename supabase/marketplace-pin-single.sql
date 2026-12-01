-- Exactly one pinned listing per transaction type. Admin-only, RLS-respecting, atomic.
create unique index if not exists listings_one_pinned_per_type_idx on public.listings (listing_type) where is_featured;
create or replace function public.pin_marketplace_listing(target_listing_id uuid, expected_updated_at timestamptz)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare kind text; pinned_id uuid;
begin
  if not (select private.is_admin()) then raise exception 'Admin only' using errcode='42501'; end if;
  select listing_type into kind from public.listings where id=target_listing_id;
  if kind is null then return null; end if;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('lumi-pin:'||kind,0));
  perform 1 from public.listings where id=target_listing_id and updated_at=expected_updated_at
    and status='approved' and contact_public and (expires_at is null or expires_at>clock_timestamp()) for update;
  if not found then return null; end if;
  update public.listings set is_featured=false,sort_priority=0 where listing_type=kind and is_featured and id<>target_listing_id;
  update public.listings set is_featured=true,sort_priority=100 where id=target_listing_id returning id into pinned_id;
  return pinned_id;
end; $$;
revoke all on function public.pin_marketplace_listing(uuid,timestamptz) from public,anon,authenticated;
grant execute on function public.pin_marketplace_listing(uuid,timestamptz) to authenticated;
