-- One optional, immutable attachment per draft project. Existing projects use Smart Face.
alter table public.projects add column if not exists lower_media_ext text
    check (lower_media_ext in ('mp4', 'png', 'jpg', 'webp'));

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('project-lower-media', 'project-lower-media', false, 50000000,
        array['video/mp4','image/png','image/jpeg','image/webp'])
on conflict (id) do nothing;

create policy lower_media_insert on storage.objects for insert to authenticated
with check (
    bucket_id = 'project-lower-media'
    and exists (
        select 1 from public.projects p
        where p.user_id = (select auth.uid()) and p.status = 'draft'
          and name = p.user_id::text || '/' || p.id::text || '/bottom.' || p.lower_media_ext
    )
    and exists (
        select 1 from public.subscriptions s
        where s.user_id = (select auth.uid()) and s.status = 'active' and s.period_end > now()
    )
);
