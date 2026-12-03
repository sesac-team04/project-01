# project-01 프로젝트 협업 및 개발 규칙

이 저장소는 SeSAC 4기 `sesac-team04` 4인 협업 프로젝트입니다. 모든 작업 시 아래 규칙을 최우선으로 준수하며, 상세 절차는 [COLLABORATION.md](COLLABORATION.md)를 따릅니다.

## 1. 보안 및 환경변수 보호
- `.env` 파일 및 실제 비밀키(`OPENAI_API_KEY`, DB 비밀번호 등)는 절대 Git에 커밋하거나 코드·문서·응답에 노출하지 않습니다.
- `git add .` 사용을 지양하고 커밋할 파일 경로를 명시적으로 지정하며, 커밋 전 `git status`로 `.env` 미포함을 확인합니다.
- 환경변수 추가·변경 시 키 값을 비운 상태로 [.env.example](.env.example)에 함께 반영합니다.

## 2. OpenAI 모델 및 비용 제어 정책
- 코드에 모델명을 하드코딩하지 않고 환경변수(`LLM_MODEL`, `OPENAI_MODEL`, `OPENAI_EMBEDDING_MODEL`)에서 읽어옵니다.
- 기본 허용 모델은 `gpt-4o-mini`와 `text-embedding-3-small`이며, `gpt-4o`·`o1`·`o3` 등 고비용 모델은 팀 합의 없이 사용하지 않습니다.
- 반복 호출 로직이나 테스트 작성 시 `MAX_TOOL_CALLS`(기본 4), `MAX_MODEL_CALLS`(기본 14) 상한을 준수하고, 소량 샘플(1건 - 3건)로 먼저 검증합니다.

## 3. Git 브랜치, 커밋 및 PR 규칙
- `main` 브랜치는 보호 규칙이 적용되어 있으므로 직접 커밋·푸시하지 않습니다.
- 통합 브랜치는 `dev`이며, 모든 기능 개발·수정은 `dev`에서 `feat/<이슈ID>-<설명>`(또는 `fix/`, `docs/`, `chore/`) 브랜치를 생성해 작업합니다.
- 커밋 메시지는 **한국어로 상세하게** 작성하며, 제목과 본문 구조를 따릅니다.
  - 제목: `<type>: [YIJ-<번호>] <작업 내용 요약>` (예: `feat: [YIJ-12] pgvector 기반 하이브리드 검색 API 구현`)
  - 본문: 변경 이유(Why), 주요 변경 내용(What), 검증/영향 범위(Test/Impact)를 항목별로 구체적으로 기재합니다.
- 여러 파일을 수정한 경우 한 번에 묶어 커밋하지 않고 **독립적인 파일(문서·설정·단독 모듈)별로 개별 스테이징·커밋**하는 것을 원칙으로 합니다.
  - 예외(원자성 보호): 서로 import·호출로 강하게 결합되어 한 파일만 커밋하면 실행·테스트가 깨지는 코드 파일은 최소 동작 단위(구현 + 관련 테스트)로 묶어 커밋합니다.
  - `git push`는 파일별(또는 최소 동작 단위별) 커밋을 마친 뒤 논리적 작업 단위 끝에서 실행합니다.
- PR 생성 시 Base 브랜치는 `dev`로 지정하고, [.github/pull_request_template.md](.github/pull_request_template.md)에 맞춰 `Closes YIJ-<번호>`를 반드시 기입합니다.

## 4. Linear 이슈 관리 연동
- 이슈 트래커는 Linear(`Yijiyoon` 팀 / 키 `YIJ`, 프로젝트 `sesac-team04`)로 일원화하며 GitHub Issues는 사용하지 않습니다.
- 작업 시작 전 Linear 이슈를 확인·생성하고, 브랜치와 PR에 이슈 ID(`YIJ-<번호>`)를 포함해 상태(`Todo` -> `In Progress` -> `In Review` -> `Done`)가 자동 전환되도록 합니다.
- 사용 가능한 기본 라벨: `Feature`, `Improvement`, `Bug`, `docs`, `chore`, `backend`, `rag-agent`, `data-ml`, `frontend`.

## 5. 파일 형식 및 스타일 일관성
- [.editorconfig](.editorconfig) 및 [.gitattributes](.gitattributes) 규칙을 준수합니다. (UTF-8, 기본 `LF`, Python 4스페이스, YAML·JSON·Markdown 2스페이스, `.bat`/`.cmd`는 `CRLF`)
