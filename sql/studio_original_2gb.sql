-- Apply after pro_minutes_and_large_uploads.sql, while new large uploads are off.
-- 2,000,000,000 fits the existing integer column. Parts and Storage RLS stay intact.
BEGIN;
ALTER TABLE public.projects
  DROP CONSTRAINT projects_source_size_bytes_check,
  ADD CONSTRAINT projects_source_size_bytes_check CHECK (source_size_bytes BETWEEN 1024 AND 2000000000);
COMMIT;
