-- 이미 예전 001_init.sql만 실행한 DB용: 로컬 폴더 동기화(anon 쓰기) 정책만 추가
-- 한 번 실행하면 됩니다.
--
-- 오류 예: new row violates row-level security policy for table "projects"
-- → anon 키로 INSERT할 정책이 없을 때. 이 파일 전체를 실행하세요.

grant usage on schema public to anon;
grant select, insert, update, delete on public.projects to anon;
grant select, insert, update, delete on public.project_files to anon;

drop policy if exists "internal_anon_insert_projects" on public.projects;
create policy "internal_anon_insert_projects"
on public.projects for insert to anon with check (true);

drop policy if exists "internal_anon_update_projects" on public.projects;
create policy "internal_anon_update_projects"
on public.projects for update to anon using (true) with check (true);

drop policy if exists "internal_anon_insert_project_files" on public.project_files;
create policy "internal_anon_insert_project_files"
on public.project_files for insert to anon with check (true);

drop policy if exists "internal_anon_update_project_files" on public.project_files;
create policy "internal_anon_update_project_files"
on public.project_files for update to anon using (true) with check (true);

drop policy if exists "internal_anon_delete_project_files" on public.project_files;
create policy "internal_anon_delete_project_files"
on public.project_files for delete to anon using (true);
