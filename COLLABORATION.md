# sesac-team04 / project-01 팀 협업 가이드

4인 팀이 GitHub, Linear, Slack 및 다양한 AI 코딩 도구(Codex, Antigravity, Cursor, Claude 등)를 활용해 안전하고 일관되게 협업하기 위한 프로젝트 운영 규칙입니다.

---

## 0. 멀티 AI 도구 협업 원칙

팀원마다 사용하는 AI 코딩 에이전트가 다르더라도 동일한 코드 품질과 Git 규칙을 유지하기 위해, 프로젝트 루트의 [AGENTS.md](AGENTS.md)를 **모든 AI 에이전트 공통 규칙(Single Source of Truth)**으로 관리합니다.

- **Codex / Cursor / Antigravity 등**: 프로젝트 루트의 `AGENTS.md`를 자동으로 로드합니다. (Antigravity 사용자는 `GEMINI.md`와 함께 참조)
- **기타 AI 도구 사용 시**: 작업 전 `AGENTS.md 규칙을 준수해 작업해 달라`고 지시합니다.
- **최종 책임 원칙**: AI가 생성한 코드·커밋·명령어라도 반드시 담당 팀원이 로컬에서 직접 실행·테스트하고 `git diff --cached`를 확인한 뒤 커밋·푸시합니다.

---

## 1. 초기 로컬 환경 세팅

개인 실습 저장소(`Workspace`)와 분리된 별도 폴더에서 작업해야 Git 저장소 중첩 오류를 방지할 수 있습니다.

### 1.1 Git 작성자 정보 확인 (최초 1회)
성과 평가 및 GitHub 기여도 집계 누락을 방지하기 위해, 반드시 **GitHub 계정에 등록된 본인 이메일**로 설정합니다.

```bash
git config --global user.name "본인이름 또는 GitHub아이디"
git config --global user.email "github-registered-email@example.com"
```

### 1.2 저장소 클론 및 가상환경 구성 (Windows PowerShell 기준)

```powershell
cd C:\Projects
git clone https://github.com/sesac-team04/project-01.git
cd project-01

# 통합 개발 브랜치(dev)로 이동 및 최신화
git switch dev
git pull --ff-only origin dev

# Python 가상환경 생성 및 활성화
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 의존성 설치 (requirements.txt 생성 후)
pip install -r requirements.txt
```

### 1.3 환경변수(`.env`) 설정

[.env.example](.env.example)을 복사해 `.env` 파일을 생성한 뒤, 팀 내 별도 보안 채널(Slack DM 등)로 공유받은 `OPENAI_API_KEY`와 로컬 `DATABASE_URL`을 입력합니다.

```powershell
Copy-Item .env.example .env
```

> **주의**: `.env` 파일은 [.gitignore](.gitignore)에 의해 Git 추적에서 제외되어 있습니다. **절대 `.env` 파일이나 실제 API 키, DB 비밀번호를 GitHub에 커밋하거나 문서·채팅에 붙여넣지 마세요.**

---

## 2. 보안, 대용량 파일 및 OpenAI 비용 안전 수칙

### 2.1 대용량 파일 및 산출물 제외
- GitHub는 개별 파일 100 MiB 초과 업로드를 차단합니다.
- AI 모델 가중치·체크포인트(`*.pt`, `*.pth`, `*.ckpt`, `*.safetensors`, `checkpoints/`), 대규모 데이터셋, 임시 산출물(`outputs/`)은 Git에 커밋하지 않습니다.

### 2.2 OpenAI 허용 모델 및 호출 상한
팀원 4명이 공용 OpenAI API 키를 함께 사용하므로 비용 폭증을 막기 위해 아래 규칙을 지킵니다.

- **채팅 / 추론(LLM)**: `gpt-4o-mini` (`.env`의 `LLM_MODEL`, `OPENAI_MODEL`)
- **임베딩(Embedding)**: `text-embedding-3-small` (`OPENAI_EMBEDDING_MODEL`) 또는 로컬 `intfloat/multilingual-e5-small`
- **리랭커(Reranker)**: 로컬 `BAAI/bge-reranker-v2-m3`
- **고비용 모델 제한**: `gpt-4o`, `o1`, `o3` 등은 팀 전원 합의 없이 코드에 하드코딩하거나 `.env`를 변경하지 않습니다.
- **비용 안전장치**: 모델명은 반드시 환경변수에서 읽어오고, `MAX_TOOL_CALLS`(기본 4) · `MAX_MODEL_CALLS`(기본 14) 상한을 준수하며, 전체 데이터 실행 전 소량 샘플(1건 - 3건)로 먼저 검증합니다.

---

## 3. Linear + GitHub + Slack 협업 워크플로우

- **이슈 관리**: Linear (`Yijiyoon` 팀 / 키 `YIJ`, 프로젝트 `sesac-team04`) — GitHub Issues는 사용하지 않습니다.
- **코드 리뷰 및 통합**: GitHub (`sesac-team04/project-01`)
- **실시간 소통 및 알림**: Slack (`sesac-team04`)

### 3.1 이슈 상태 흐름 (Linear)
모든 작업은 먼저 Linear `sesac-team04` 프로젝트에 이슈로 등록한 뒤 시작합니다.

| 상태 (State) | 의미 및 전환 시점 |
| :--- | :--- |
| `Backlog` | 아이디어, 주제 논의, 추후 진행할 작업 |
| `Todo` | 이번 주차/마일스톤에 진행하기로 확정된 작업 |
| `In Progress` | 담당자 배정 후 작업 시작 시 변경 (이슈 ID 커밋·PR 연동) |
| `In Review` | GitHub PR 생성 시 자동 전환 (팀원 리뷰 대기) |
| `Done` | PR 본문에 `Closes YIJ-<번호>` 작성 후 머지 시 자동 전환 |
| `Canceled` | 진행하지 않기로 결정되어 폐기된 이슈 |

- **기본 라벨**: `Feature`, `Improvement`, `Bug`, `docs`, `chore`, `backend`, `rag-agent`, `data-ml`, `frontend`

### 3.2 브랜치 전략 및 공통 파일 협의
4인 팀에 맞춘 **인당 1개 개인 브랜치 기반 3단계 전략**(`main` / `dev` / 인당 1개)을 사용합니다.

- `main`: 최종 안정 버전 및 발표/데모용 브랜치 (**직접 커밋·push 금지**, Ruleset 보호 적용)
- `dev`: 팀원들의 기능이 모이는 통합 개발 브랜치 (**직접 개발·push 금지**, PR로만 통합)
- **개인 브랜치 (인당 1개)**: 팀원별로 본인 전용 브랜치 1개를 유지하며 작업 후 `dev`로 PR을 올립니다. (예: `feat/kihoon`, `feat/yiji`, `feat/minkyung`, `feat/junha`)

**개인 브랜치 운영 시 필수 수칙** (이력을 깔끔하게 유지하기 위해 반드시 준수):
1. **작업 시작 전 최신 `dev` 동기화**: PR 머지 후에도 같은 브랜치를 계속 사용하므로, 새 작업을 시작할 때 반드시 `git fetch origin` -> `git merge --no-edit origin/dev`를 먼저 실행합니다.
2. **PR 리뷰 중 추가 푸시 자제**: 열어둔 PR이 `dev`에 머지되기 전에는 다음 기능 커밋을 같은 브랜치에 바로 push하지 않습니다. (리뷰 중인 PR에 다른 작업이 섞이는 것을 방지)
3. **Linear 이슈 ID는 커밋·PR에 필수 기입**: 브랜치명에 이슈 ID가 없으므로 커밋 제목(`[YIJ-<번호>]`)과 PR 본문(`Closes YIJ-<번호>`)으로 이슈를 연결합니다.
4. **PR 병합 방식 통일**: 재사용 브랜치의 이력 충돌을 막기 위해 반드시 **`Create a merge commit`** 방식으로 병합합니다. (`Squash and merge` 사용 지양)

**공통 파일 수정 원칙**:
- `main.py`, `requirements.txt`, DB 스키마(ERD), API 입출력 규격 등 공통 파일은 수정 전 Slack에서 사전 협의합니다.
- 다른 팀원이 작업 중인 브랜치에는 허락 없이 push하지 않습니다.

### 3.3 커밋 메시지 컨벤션 및 파일별 커밋 원칙
성과 평가 및 변경 이력 가시성을 위해 **한국어로 상세한 커밋 메시지(제목 + 본문)**를 작성합니다.

- **제목 형식**: `<type>: [YIJ-<번호>] <작업 내용 요약>`
- **본문 구성**:
  - 변경 이유(Why)
  - 주요 변경 내용(What)
  - 검증 및 영향 범위(Test/Impact)

```text
feat: [YIJ-12] pgvector 기반 맛집 리뷰 하이브리드 검색 API 구현

- 변경 이유(Why): 자연어 조건 검색 시 키워드 매칭과 의미 검색을 함께 제공하기 위함
- 주요 변경 내용(What):
  1. SQL 속성 필터와 pgvector 코사인 유사도 결합 조회 구현
  2. bge-reranker-v2-m3 기반 상위 결과 재정렬 추가
- 검증/영향 범위(Test/Impact): 샘플 질의 3건 로컬 테스트 통과, 기존 CRUD API 영향 없음
```

**주요 타입**: `feat` (기능 추가), `fix` (버그 수정), `refactor` (리팩토링), `docs` (문서), `test` (테스트), `chore` (설정·의존성)

**파일별 커밋 원칙**:
- 여러 파일을 수정한 경우 한 번에 묶어 커밋하지 않고 **독립적인 파일(문서·설정·단독 모듈)별로 개별 스테이징·커밋**합니다.
- **예외(원자성 보호)**: 서로 import·호출로 강하게 결합되어 한 파일만 커밋하면 실행·테스트가 깨지는 코드 파일은 최소 동작 단위(구현 + 관련 테스트)로 묶어 커밋합니다.
- `git push`는 커밋들을 마친 뒤 논리적 작업 단위 끝에서 실행합니다.

---

## 4. 매일 반복하는 개발 절차 (Daily Workflow)

1. **본인 개인 브랜치로 이동 및 최신 `dev` 동기화**
   ```powershell
   git status
   git switch feat/kihoon   # 본인 개인 브랜치명 사용
   git fetch origin
   git merge --no-edit origin/dev
   ```
2. **구현 및 로컬 검증**
   - Linear에서 담당 이슈를 `In Progress`로 바꾸고 기능을 구현합니다.
   - 로컬에서 직접 실행 및 테스트를 통과시킵니다.
   - `git status`와 `git diff`로 불필요한 파일이나 `.env`가 포함되지 않았는지 확인합니다.
3. **파일별 스테이징·커밋**
   ```powershell
   git add <수정한_파일_경로>
   git diff --cached
   git commit -m "feat: [YIJ-12] 작업 요약" -m "- 변경 이유(Why): ...`n- 주요 변경 내용(What): ...`n- 검증/영향 범위(Test/Impact): ..."
   ```
4. **원격 푸시**
   ```powershell
   git fetch origin
   git merge --no-edit origin/dev
   # 충돌 시 해결 및 재테스트 후 푸시 (최초 1회는 git push -u origin feat/kihoon)
   git push
   ```
5. **GitHub PR 생성 및 리뷰 병합**
   - Base 브랜치는 `dev`, Compare 브랜치는 본인 개인 브랜치로 지정합니다. (`dev` -> `main` PR은 중간/최종 마일스톤 안정화 시점에만 생성)
   - [.github/pull_request_template.md](.github/pull_request_template.md)에 맞춰 상단에 `Closes YIJ-12`를 기입하고 체크리스트를 확인합니다.
   - Slack에 PR 링크를 공유하고 팀원 1명 이상 Approve 후 **`Create a merge commit`** 방식으로 병합합니다.
   - 머지 완료 후 개인 브랜치는 삭제하지 않고 유지하며, 다음 작업 시작 시 1번(`git fetch origin` -> `git merge --no-edit origin/dev`)을 실행해 이어서 작업합니다.

---

## 5. 파일 형식 및 코드 스타일 일관성

[.editorconfig](.editorconfig) 및 [.gitattributes](.gitattributes) 기준을 따릅니다.
- 인코딩: UTF-8
- 줄바꿈: 기본 `LF` (단, Windows `.bat`/`.cmd` 파일은 `CRLF` 및 순수 영문 ASCII)
- 들여쓰기: Python 4스페이스 / YAML·JSON·Markdown 2스페이스

---

## 6. 실수 방지 및 트러블슈팅

> **위험 명령어 주의**: 오류 해결용으로 `git push --force`, `git reset --hard`, `git clean -fd`(특히 `.env`·`.venv`를 지우는 `-x` 옵션)를 무작정 실행하지 마세요.

### Q1. 실수로 `.env` 파일을 `git add` 했습니다.
커밋 전이라면 스테이징에서만 즉시 내립니다.
```powershell
git restore --staged -- .env
```

### Q2. `.env`를 이미 커밋했거나 원격에 `git push` 했습니다.
- **아직 push 전**: `git reset --soft HEAD~1` -> `git restore --staged -- .env` 후 다시 커밋합니다.
- **이미 push 완료**: 즉시 팀원에게 알리고 OpenAI 대시보드에서 **API 키를 폐기(Revoke) 및 재발급**한 뒤, `git rm --cached -- .env`로 추적을 해제합니다.

### Q3. 실수로 `dev` 또는 `main`에서 바로 작업·커밋했습니다.
`reset`으로 날리지 말고 **먼저 임시 분기(또는 본인 개인 브랜치)로 작업을 보존**한 뒤 로컬 `dev`를 원격 기준으로 맞춥니다.
```powershell
git switch -c fix/recover-work
git push -u origin fix/recover-work
```
이후 로컬 `dev`는 백업 브랜치 생성 후 원격 `origin/dev`와 동기화하고, 보존한 변경사항은 본인 개인 브랜치로 병합합니다.

### Q4. 이미 `dev`에 병합된 코드에 치명적 오류가 발견되었습니다.
공용 이력을 강제로 되돌리지 말고, `git revert`로 취소 커밋을 만들어 PR로 통합합니다.
```powershell
git switch dev
git pull --ff-only origin dev
git switch -c fix/YIJ-99-revert-broken
git revert --no-edit <문제_커밋_해시>
git push -u origin fix/YIJ-99-revert-broken
```

### Q5. 충돌(Conflict)이 발생했습니다.
작업 브랜치에서 `git fetch origin` -> `git merge --no-edit origin/dev` 실행 후 충돌 표시(`<<<<<<<`, `=======`, `>>>>>>>`)를 팀원과 합의해 정리하고, 로컬 테스트 통과 뒤 `git add <파일>` -> `git commit` -> `git push`로 반영합니다. 병합을 포기하려면 커밋 전에 `git merge --abort`를 실행합니다.
