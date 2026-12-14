"""FastAPI 앱 진입점.

- Lifespan에서 core/runtime.py로 DB·E5·Reranker를 한 번 조립한다.
- api/의 라우터를 등록한다.
- 요청마다 Request ID를 붙인다.
- Hugging Face 감성 집계 조회 API를 제공한다.

담당: API·UI
"""


from fastapi import FastAPI, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from data.sql.db import get_engine
from app.api.dashboard import router as dashboard_router
from app.api.monthly_review_spikes import router as monthly_review_spikes_router
from app.api.search import router as search_router


app = FastAPI()
app.include_router(search_router)
app.include_router(dashboard_router)
app.include_router(monthly_review_spikes_router)

# 헬스체크

@app.get("/health") # 현재 DB만
def health(response: Response):
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1")).scalar_one()
    except (SQLAlchemyError, RuntimeError, ValueError):
        response.status_code = 503
        return {"status": "not_ready", "checks": {"database": False}}
    return {"status": "ready", "checks": {"database": True}}
