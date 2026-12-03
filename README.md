# 팀 프로젝트

## 프로젝트 소개
- 프로젝트명: 맛집
- 해결할 문제: TBD
- 주요 사용자: TBD

---

## 팀 소개
- A: TBD
- B: TBD
- C: TBD
- D: TBD



# project-01
SeSAC 4기 team04 협업 프로젝트 저장소입니다.

## 시작하기

자세한 협업 규칙, Linear 연동, 브랜치/PR 전략 및 API 비용 안전 수칙은 [COLLABORATION.md](COLLABORATION.md)를 먼저 확인해 주세요.

### 빠른 로컬 세팅 (Windows PowerShell)

```powershell
# 1. 저장소 클론 (기존 개인 실습 폴더와 분리된 경로 권장)
cd C:\Projects
git clone https://github.com/sesac-team04/project-01.git
cd project-01

# 2. 가상환경 생성 및 활성화
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. 환경변수 템플릿 복사 후 실제 키 입력 (.env는 절대 커밋 금지)
Copy-Item .env.example .env
```

## 팀 공통 정책 요약
- **이슈 트래커**: Linear (`sesac-team04` 프로젝트)
- **기본 브랜치 흐름**: `feat/<LINEAR-ISSUE-ID>-<설명>` -> `dev` -> `main`
- **OpenAI 모델 정책**: 비용 관리를 위해 `gpt-4o-mini` / `text-embedding-3-small` 등 가성비 모델만 사용
