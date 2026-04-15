# 로컬 코드 넣는 곳

여기 **안에 프로젝트마다 폴더 하나**를 만들고, 그 안에 코드 파일을 그대로 두면 됩니다.

## 폴더 구조 예시

```text
local-projects/
  README.md
  내-쇼핑몰-프로젝트/
    README.md
    src/
      main.ts
  다른-서비스/
    app.py
```

- **`local-projects/바로 아래`의 각 하위 폴더**가 하나의 프로젝트입니다. (폴더 이름이 Supabase `projects.name`이 됩니다.)
- `node_modules`, `.git`, `dist` 등은 동기화 시 자동으로 건너뜁니다.

## Supabase로 올리기

1. 프로젝트 **루트**에 `.env` (`SUPABASE_URL`, `SUPABASE_ANON_KEY` 등)가 있어야 합니다.
2. **anon만 쓰는 경우:** DB에 쓰기 정책이 있어야 합니다. [`../supabase/migrations/001_init.sql`](../supabase/migrations/001_init.sql) 전체 또는 [`../supabase/optional_patch_anon_write.sql`](../supabase/optional_patch_anon_write.sql)를 참고하세요.
3. **Streamlit 앱 사이드바**의 **「로컬 폴더 → Supabase 동기화」** 를 누르거나, 터미널에서:

```powershell
cd "c:\Users\samsung-user\consulting program"
py -m streamlit_app.sync_local
```

## Git

`local-projects/**` 안의 프로젝트 폴더는 기본적으로 Git에 포함되지 않습니다. (`README.md`만 예외)
