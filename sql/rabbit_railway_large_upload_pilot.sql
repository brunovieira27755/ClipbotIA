-- Migração de metadados: originais grandes ficam no bucket privado Railway.
-- Não altera o limite global de armazenamento Supabase nem habilita contas.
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
        and source_path is not null and source_path in (user_id::text||'/'||id::text||'/source-tus-v1.mp4',user_id::text||'/'||id::text||'/source-s3-v1.mp4')
        and lower_media_ext is null and lower_size_bytes is null and music_bytes is null)
);
-- Fila e processamento já passaram do envio; não disputam o único rascunho.
drop index if exists public.rabbit_tus_one_open_large_draft;
create unique index rabbit_tus_one_open_large_draft
    on public.projects (user_id) where source_fingerprint is not null and status in ('draft','uploaded');
commit;
