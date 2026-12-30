-- Additive metadata for opt-in private direct 2 GB uploads. Do not apply before QA.
begin;
set local lock_timeout = '4s';
set local statement_timeout = '25s';
alter table public.projects add column if not exists source_fingerprint text;
alter table public.projects add column if not exists source_upload_id text;
alter table public.projects drop constraint if exists projects_source_size_bytes_check;
alter table public.projects add constraint projects_source_size_bytes_check check (
 (source_fingerprint is null and (source_size_bytes is null or source_size_bytes between 1024 and 200000000))
 or (source_fingerprint is not null and source_fingerprint ~ '^[a-f0-9]{64}$'
  and source_size_bytes is not null and source_size_bytes between 200000001 and 2000000000
  and source_path is not null and source_path=user_id::text||'/'||id::text||'/source-railway-multipart-v3.mp4'
  and lower_media_ext is null and lower_size_bytes is null and music_bytes is null)
);
create unique index if not exists rabbit_direct_one_open_large_draft on public.projects(user_id)
 where source_fingerprint is not null and status in ('draft','uploaded');
drop policy if exists rabbit_railway_draft_no_supabase_insert on storage.objects;
create policy rabbit_railway_draft_no_supabase_insert on storage.objects
 as restrictive for insert to authenticated with check (
 bucket_id not in ('videos-originais','project-upload-parts','project-lower-media','project-soundtracks')
 or not exists (
  select 1 from public.projects p
  where p.user_id=(select auth.uid())
    and p.user_id::text=(storage.foldername(name))[1]
    and p.id::text=(storage.foldername(name))[2]
    and p.source_path in (p.user_id::text||'/'||p.id::text||'/source-railway-v2.mp4',p.user_id::text||'/'||p.id::text||'/source-railway-multipart-v3.mp4')
 )
);
commit;
