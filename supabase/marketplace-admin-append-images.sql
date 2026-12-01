-- Admin-only photo attachment; storage policy and RLS remain in force.
grant insert (listing_id,storage_path,sort_order,alt_text) on public.listing_images to authenticated;
create or replace function public.append_marketplace_listing_images(target_listing_id uuid, expected_updated_at timestamptz, images jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare current_title text; existing_count int; new_count int; start_order int; result_version timestamptz;
begin
  if not (select private.is_admin()) then raise exception 'Admin only' using errcode='42501'; end if;
  if jsonb_typeof(images) is distinct from 'array' then raise exception 'Invalid images' using errcode='22023'; end if;
  new_count := jsonb_array_length(images);
  if new_count < 1 or new_count > 12 then raise exception 'Chọn từ 1 đến 12 ảnh' using errcode='22023'; end if;
  select title into current_title from public.listings where id=target_listing_id and updated_at=expected_updated_at for update;
  if not found then raise exception 'Tin đã thay đổi. Hãy tải lại tin.' using errcode='40001'; end if;
  select count(*),coalesce(max(sort_order),-1)+1 into existing_count,start_order from public.listing_images where listing_id=target_listing_id;
  if existing_count+new_count>12 then raise exception 'Mỗi tin tối đa 12 ảnh' using errcode='22023'; end if;
  if exists (select 1 from jsonb_array_elements(images) as a(item)
    where jsonb_typeof(a.item) is distinct from 'string'
      or (a.item #>> '{}') !~ ('^pending/'||target_listing_id::text||'/admin-[0-9a-f-]{36}\.(jpg|jpeg|png|webp)$')
      or not exists (select 1 from storage.objects o where o.bucket_id='listing-images' and o.name=(a.item #>> '{}')))
    then raise exception 'Ảnh tải lên không hợp lệ' using errcode='22023'; end if;
  if start_order+new_count-1>30 then
    with ranked as (select id,(row_number() over(order by sort_order,id)-1)::smallint as new_order from public.listing_images where listing_id=target_listing_id)
    update public.listing_images i set sort_order=r.new_order from ranked r where i.id=r.id;
    start_order:=existing_count;
  end if;
  insert into public.listing_images(listing_id,storage_path,sort_order,alt_text)
  select target_listing_id, a.path, (start_order+a.n-1)::smallint, left(current_title||' – ảnh '||(existing_count+a.n),180)
  from jsonb_array_elements_text(images) with ordinality as a(path,n);
  update public.listings set updated_at=clock_timestamp() where id=target_listing_id returning updated_at into result_version;
  return jsonb_build_object('updated_at',result_version,'listing_images',(select coalesce(jsonb_agg(to_jsonb(i) order by i.sort_order,i.id),'[]'::jsonb) from public.listing_images i where i.listing_id=target_listing_id));
end; $$;
revoke all on function public.append_marketplace_listing_images(uuid,timestamptz,jsonb) from public,anon,authenticated;
grant execute on function public.append_marketplace_listing_images(uuid,timestamptz,jsonb) to authenticated;
