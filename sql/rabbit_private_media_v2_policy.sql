-- Additive, deliberately no data changes. Apply only after isolated tests and
-- before enabling new Railway-backed drafts. Old drafts retain their policies.
begin;
drop policy if exists rabbit_railway_draft_no_supabase_insert on storage.objects;
create policy rabbit_railway_draft_no_supabase_insert on storage.objects
 as restrictive for insert to authenticated with check (
 bucket_id not in ('videos-originais','project-upload-parts','project-lower-media','project-soundtracks')
 or not exists (
  select 1 from public.projects p
  where p.user_id=(select auth.uid())
    and p.user_id::text=(storage.foldername(name))[1]
    and p.id::text=(storage.foldername(name))[2]
    and p.source_path=p.user_id::text||'/'||p.id::text||'/source-railway-v2.mp4'
 )
);
commit;
