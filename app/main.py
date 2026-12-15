"""FastAPI 앱 진입점.

- Lifespan에서 core/runtime.py로 DB·E5·Reranker를 한 번 조립한다.
- api/의 라우터를 등록한다.
- 요청마다 Request ID를 붙인다.
- Hugging Face 감성 집계 조회 API를 제공한다.

담당: API·UI
"""
"""FastAPI 앱 진입점."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from app.api import monthly_review_spikes, places, search
from app.core.preflight import check_readiness


# 서버 시작 시 헬스체크 및 검색 파이프라인 초기화
@asynccontextmanager
async def lifespan(_app: FastAPI):
    checks = await run_in_threadpool(check_readiness)

    for name, ready in checks.items():
        print(f"[Health Check] {name}: {ready}")

    yield


app = FastAPI(title="신촌 한 끼 API", lifespan=lifespan)


# 라우터 등록
app.include_router(search.router)
app.include_router(places.router)
app.include_router(monthly_review_spikes.router)


# 헬스체크 API
@app.get("/health")
def health(response: Response):
    checks = check_readiness()

    if not all(checks.values()):
        response.status_code = 503
        return {
            "status": "not_ready",
            "checks": checks,
        }

    return {
        "status": "ready",
        "checks": checks,
    }


# 프론트엔드 연결
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")