-- HOMOLOGAÇÃO primeiro. Ajuste o limite global do projeto para pelo menos 2 GB.
-- Aplicar antes de levantar API/worker do piloto; não cria autorização de API.
begin;
alter table public.projects add column if not exists source_fingerprint text;
alter table public.projects add column if not exists source_upload_id text;
alter table public.projects drop constraint if exists projects_source_size_bytes_check;
alter table public.projects add constraint projects_source_size_bytes_check check (
    (source_fingerprint is null and (source_size_bytes is null or source_size_bytes between 1024 and 200000000))
    or (source_fingerprint is not null and source_fingerprint ~ '^[a-f0-9]{64}$'
        and source_size_bytes is not null and source_size_bytes between 200000001 and 2000000000
        and source_path is not null and source_path in (user_id::text||'/'||id::text||'/source-tus-v1.mp4',user_id::text||'/'||id::text||'/source-s3-v1.mp4')
        and lower_media_ext is null and lower_size_bytes is null and music_bytes is null)
);
create unique index if not exists rabbit_tus_one_open_large_draft
    on public.projects (user_id) where source_fingerprint is not null and status in ('draft','uploaded','processing');
insert into storage.buckets (id,name,public,file_size_limit,allowed_mime_types)
    values ('rabbit-large-video-v1','rabbit-large-video-v1',false,2000000000,array['video/mp4']);
-- Existing orders/outputs and object layouts are not migrated. No read/update policies
-- here: an authenticated browser may create only the exact original of its own draft.
-- Railway objects are written outside this bucket; never allow that path here.
create policy rabbit_tus_owner_draft_insert on storage.objects for insert to authenticated
with check (
    bucket_id='rabbit-large-video-v1' and exists (
        select 1 from public.projects p where p.user_id=(select auth.uid())
        and p.status='draft' and p.source_fingerprint is not null
        and p.source_path like '%/source-tus-v1.mp4' and p.source_size_bytes between 200000001 and 2000000000 and p.source_path=storage.objects.name
    )
);
commit;
