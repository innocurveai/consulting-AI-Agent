-- =============================================================================
-- 컨설팅 스크립트 챗봇 — 스키마 + 내부용 anon 읽기 정책 + 샘플 데이터 (한 파일)
-- Supabase SQL Editor에서 이 파일 전체를 한 번에 실행하면 됩니다.
-- =============================================================================
-- 키 사용:
--   · SUPABASE_ANON_KEY: 아래 anon 정책으로 읽기/로컬폴더 동기화(쓰기) 가능
--   · SUPABASE_SERVICE_ROLE_KEY: RLS 우회(서버에만 보관)
-- =============================================================================

-- --- 스키마 -----------------------------------------------------------------

create extension if not exists "pgcrypto";

create table if not exists public.projects (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  created_at timestamptz not null default now()
);

create table if not exists public.project_files (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects (id) on delete cascade,
  path text not null,
  content text not null,
  created_at timestamptz not null default now(),
  unique (project_id, path)
);

create index if not exists project_files_project_id_idx on public.project_files (project_id);

alter table public.projects enable row level security;
alter table public.project_files enable row level security;

-- --- RLS: 내부/로컬 전용 anon SELECT (anon 키만 쓸 때 필요) -------------------
-- 외부 공개 프로젝트에는 사용하지 마세요.

drop policy if exists "internal_anon_select_projects" on public.projects;
create policy "internal_anon_select_projects"
on public.projects
for select
to anon
using (true);

drop policy if exists "internal_anon_select_project_files" on public.project_files;
create policy "internal_anon_select_project_files"
on public.project_files
for select
to anon
using (true);

-- 로컬 폴더 → project_files 동기화 스크립트용(내부 전용). anon INSERT/UPDATE/DELETE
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

-- API(anon 키)로 테이블 접근 시 필요할 수 있는 권한
grant usage on schema public to anon;
grant select, insert, update, delete on public.projects to anon;
grant select, insert, update, delete on public.project_files to anon;

-- --- 샘플 데이터 (개발/E2E) ---------------------------------------------------

insert into public.projects (id, name)
values
  ('11111111-1111-1111-1111-111111111101', '데모: 할 일 앱'),
  ('11111111-1111-1111-1111-111111111102', '데모: API 서비스')
on conflict (id) do nothing;

insert into public.project_files (project_id, path, content)
values
  (
    '11111111-1111-1111-1111-111111111101',
    'README.md',
    '# Todo App

React 기반 할 일 관리. 로컬 스토리지에 저장.'
  ),
  (
    '11111111-1111-1111-1111-111111111101',
    'src/App.tsx',
    'import { useState } from "react";

export function App() {
  const [items, setItems] = useState<string[]>([]);
  return (
    <main>
      <h1>할 일</h1>
      <ul>{items.map((t) => <li key={t}>{t}</li>)}</ul>
    </main>
  );
}
'
  ),
  (
    '11111111-1111-1111-1111-111111111101',
    'package.json',
    '{"name":"todo-demo","dependencies":{"react":"^19"}}'
  ),
  (
    '11111111-1111-1111-1111-111111111102',
    'src/index.ts',
    'import express from "express";
const app = express();
app.get("/health", (_req, res) => res.json({ ok: true }));
app.listen(3000);
'
  ),
  (
    '11111111-1111-1111-1111-111111111102',
    'Dockerfile',
    'FROM node:22-alpine
WORKDIR /app
COPY . .
CMD ["node","dist/index.js"]'
  )
on conflict (project_id, path) do update set
  content = excluded.content;
