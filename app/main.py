"""FastAPI 앱 진입점.

- Lifespan에서 core/runtime.py로 DB·E5·Reranker를 한 번 조립한다.
- api/의 라우터를 등록한다.
- 요청마다 Request ID를 붙인다.

담당: API·UI
참고 강의: Day17 app/main.py, Day31 Lifespan
"""
