# sesac-team04 / project-01 협업 가이드

4인 팀이 GitHub, Linear, Slack을 기반으로 안전하고 일관되게 협업하기 위한 프로젝트 운영 규칙입니다.

---

## 1. 초기 로컬 환경 세팅

개인 실습 저장소(`Workspace`)와 분리된 별도 폴더에서 작업해야 Git 저장소 중첩 오류를 방지할 수 있습니다.

### 1.1 저장소 클론 및 가상환경 구성 (Windows PowerShell 기준)

```powershell
cd C:\Projects
git clone https://github.com/sesac-team04/project-01.git
cd project-01

# Python 가상환경 생성 및 활성화
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 의존성 설치 (requirements.txt 생성 후)
pip install -r requirements.txt
```

### 1.2 환경변수(`.env`) 설정

`.env.example`을 복사해 `.env` 파일을 생성한 뒤, 팀 내 별도 보안 채널(Slack DM 등)로 공유받은 `OPENAI_API_KEY`를 입력합니다.

```powershell
Copy-Item .env.example .env
```

> **주의**: `.env` 파일은 `.gitignore`에 의해 Git 추적에서 제외되어 있습니다. **절대 `.env` 파일이나 실제 API 키를 GitHub에 커밋하거나 문서에 붙여넣지 마세요.**

---

## 2. OpenAI API 및 가성비 모델 사용 규칙

팀원 4명이 하나의 공용 OpenAI API 키를 함께 사용하므로, 비용 폭증을 막기 위해 아래 규칙을 반드시 지킵니다.

### 2.1 허용 모델 목록
- **채팅 / 추론(LLM)**: `gpt-4o-mini` (기본값, `.env`의 `LLM_MODEL` 및 `OPENAI_MODEL`에 설정)
- **임베딩(Embedding)**: `text-embedding-3-small` (`.env`의 `OPENAI_EMBEDDING_MODEL`에 설정) 또는 로컬 HuggingFace 모델(`intfloat/multilingual-e5-small`)
- **사용 금지(사전 합의 필수)**: `gpt-4o`, `o1`, `o3` 등 고비용 모델은 팀 전원 합의 없이 코드에 하드코딩하거나 `.env`를 변경하지 않습니다.

### 2.2 코드 작성 시 비용 안전장치
- 모델명은 코드에 직접 하드코딩하지 말고 반드시 환경변수(`os.getenv("LLM_MODEL", "gpt-4o-mini")`)를 통해 읽어옵니다.
- 루프 안에서 LLM을 반복 호출하는 테스트를 돌릴 때는 `MAX_TOOL_CALLS`(기본 4), `MAX_MODEL_CALLS`(기본 14) 상한을 준수하고, 소량 샘플(1건 - 3건)로 먼저 검증한 뒤 전체 데이터를 실행합니다.

---

## 3. Linear + GitHub + Slack 협업 워크플로우

우리 팀은 **이슈 관리는 Linear**, **코드 리뷰와 병합은 GitHub**, **알림은 Slack(`sesac-team04`)**으로 일원화합니다. (GitHub Issues는 중복 관리를 막기 위해 사용하지 않습니다.)

### 3.1 이슈 생성 및 상태 관리 (Linear)
모든 작업은 먼저 Linear의 `sesac-team04` 프로젝트에 이슈로 등록한 뒤 시작합니다.

| 상태 (State) | 의미 및 전환 시점 |
| :--- | :--- |
| `Backlog` | 아이디어, 주제 논의, 추후 진행할 작업 |
| `Todo` | 이번 스프린트/주차에 진행하기로 확정된 작업 |
| `In Progress` | 담당자가 배정되어 브랜치를 파고 실제 구현 중인 상태 |
| `In Review` | GitHub PR을 생성해 팀원 리뷰를 기다리는 상태 |
| `Done` | PR이 머지되어 완료된 상태 (PR 본문에 `Closes <이슈ID>` 작성 시 자동 전환) |
| `Canceled` | 진행하지 않기로 결정되어 폐기된 이슈 |

### 3.2 브랜치 전략
4인 규모에 맞춰 복잡도를 줄인 3단계 브랜치 전략을 사용합니다.

- `main`: 최종 안정 버전 및 발표/데모용 브랜치 (**직접 push 금지**)
- `dev`: 팀원들의 기능이 모이는 통합 개발 브랜치 (**PR을 통해서만 머지**)
- `feat/<이슈ID>-<간단한설명>`: 개인 작업 브랜치

**브랜치 네이밍 예시** (Linear 이슈 ID를 반드시 포함하면 Linear가 브랜치와 PR을 자동으로 연결합니다):
- `feat/YIJ-12-rag-pipeline`
- `fix/YIJ-15-env-loader`
- `docs/YIJ-18-architecture`

### 3.3 커밋 메시지 컨벤션
커밋 메시지는 **타입: [Linear 이슈ID] 작업 내용** 형식을 따릅니다.

```text
feat: [YIJ-12] PDF 문서 청킹 및 벡터 인덱스 구축
fix: [YIJ-15] 빈 입력 시 validator 예외 처리 추가
docs: [YIJ-18] README 실행 방법 및 환경변수 안내 보완
chore: [YIJ-20] requirements.txt 패키지 버전 고정
```

주요 타입:
- `feat`: 새로운 기능 추가
- `fix`: 버그 수정
- `refactor`: 동작 변경 없는 코드 구조 개선
- `docs`: 문서(`README.md`, 가이드 등) 수정
- `test`: 테스트 코드 추가 및 수정
- `chore`: 설정 파일, 패키지 의존성 등 기타 작업

---

## 4. 작업 시작부터 PR 머지까지 (Daily Workflow)

1. **최신 통합 브랜치 동기화**
   ```powershell
   git checkout dev
   git pull origin dev
   ```
2. **이슈 단위 작업 브랜치 생성**
   ```powershell
   git checkout -b feat/YIJ-12-my-feature
   ```
3. **구현 및 로컬 검증**
   - 작업 전 `git status`로 `.env`나 불필요한 캐시 파일이 잡히지 않는지 수시로 확인합니다.
   - 코드 변경 후 로컬에서 직접 실행 및 테스트가 통과하는지 확인합니다.
4. **커밋 및 원격 푸시**
   ```powershell
   git add <수정한_파일들>
   git commit -m "feat: [YIJ-12] 기능 요약"
   git push -u origin feat/YIJ-12-my-feature
   ```
5. **GitHub PR 생성**
   - Base 브랜치를 `dev`로 지정합니다. (최종 배포/마일스톤 시점에만 `dev` -> `main` PR 생성)
   - PR 템플릿 상단의 `Closes ` 뒤에 Linear 이슈 ID를 적습니다. (예: `Closes YIJ-12`)
   - Slack에 PR 링크를 공유해 팀원에게 리뷰를 요청합니다.
6. **코드 리뷰 및 머지**
   - 최소 1명 이상의 팀원이 리뷰 및 Approve한 뒤 `Squash and merge` 또는 `Merge pull request`로 병합합니다.
   - 머지 완료 후 작업한 로컬/원격 feature 브랜치는 정리합니다.

---

## 5. GitHub 저장소 추천 보호 설정 (팀장/리드용)

GitHub Repository의 **Settings > Branches > Add branch protection rule**에서 아래 항목을 켜두면 실수로 인한 코드 유실을 막을 수 있습니다.

- Branch name pattern: `main` (및 `dev`)
- **Require a pull request before merging** 체크 (Require approvals: `1`)
- **Do not allow bypassing the above settings** 체크

---

## 6. 실수 방지 및 트러블슈팅

### Q1. 실수로 `.env` 파일을 `git add` 해버렸습니다.
커밋하기 전이라면 아래 명령어로 스테이징에서 즉시 내릴 수 있습니다.
```powershell
git reset HEAD .env
```

### Q2. 이미 커밋까지 했는데 아직 `git push`는 안 했습니다.
직전 커밋을 취소(파일 내용은 유지)하고 `.env`를 제외한 뒤 다시 커밋합니다.
```powershell
git reset --soft HEAD~1
git reset HEAD .env
```
만약 **이미 `git push`까지 완료했다면** 즉시 팀원들에게 알리고 OpenAI 대시보드에서 해당 API 키를 폐기(Revoke)한 뒤 새 키를 발급받아야 합니다.

### Q3. 팀원이 올린 코드 때문에 충돌(Conflict)이 났습니다.
내 feature 브랜치에서 최신 `dev`를 먼저 받아 로컬에서 충돌을 해결한 뒤 다시 push하세요.
```powershell
git checkout feat/YIJ-12-my-feature
git fetch origin
git merge origin/dev
# 충돌 파일 수정 후
git add .
git commit -m "chore: dev 최신 변경사항 병합 및 충돌 해결"
git push
```
