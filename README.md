# AI 코드 기반 컨설팅 스크립트 생성 챗봇 (Streamlit)

Supabase에 저장된 프로젝트 코드를 불러와 OpenAI로 발표·컨설팅용 마크다운 스크립트를 생성합니다. **UI와 API 호출은 모두 Python(Streamlit)** 에서 처리하며, OpenAI·Supabase 키는 **서버 측(로컬에서 Streamlit 프로세스)** 에만 둡니다.

## 사전 준비

1. [Supabase](https://supabase.com/) 프로젝트
2. SQL Editor에서 [`supabase/migrations/001_init.sql`](supabase/migrations/001_init.sql) 전체 실행  
   (이미 예전 스키마만 있다면 [`supabase/optional_patch_anon_write.sql`](supabase/optional_patch_anon_write.sql)도 필요할 수 있음)
3. Python 3.11+ 권장, OpenAI API 키

## 환경 변수

프로젝트 **루트**에 `.env` 파일을 둡니다. ([`.env.example`](.env.example) 참고)

- `OPENAI_API_KEY`, `OPENAI_MODEL`(선택, 기본 `gpt-4o-mini`)
- `SUPABASE_URL`, `SUPABASE_ANON_KEY` 또는 `SUPABASE_SERVICE_ROLE_KEY`

기존에 `server/.env`만 쓰고 있었다면, 내용을 **루트 `.env`**로 옮기면 됩니다.

## 실행 (PowerShell)

```powershell
cd "c:\Users\samsung-user\consulting program"
py -m pip install -r streamlit_app/requirements.txt
py -m streamlit run streamlit_app/app.py
```

브라우저에서 표시되는 주소(기본 **http://localhost:8501**)로 접속합니다.

## 로컬 코드 → Supabase

1. [`local-projects/`](local-projects/)에 프로젝트별 하위 폴더를 만들고 코드를 넣습니다. ([`local-projects/README.md`](local-projects/README.md))
2. 앱 **사이드바**의 **「로컬 폴더 → Supabase 동기화」** 버튼을 누르거나, 터미널에서:

```powershell
cd "c:\Users\samsung-user\consulting program"
py -m streamlit_app.sync_local
```

## 구성

- [`streamlit_app/app.py`](streamlit_app/app.py) — UI, OpenAI 호출
- [`streamlit_app/context_builder.py`](streamlit_app/context_builder.py) — 코드 컨텍스트 상한·트리
- [`streamlit_app/sync_local.py`](streamlit_app/sync_local.py) — `local-projects` 동기화
- [`supabase/migrations/`](supabase/migrations/) — DB 스키마
