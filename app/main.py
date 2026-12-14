"""FastAPI 앱 진입점.

- Lifespan에서 core/runtime.py로 DB·E5·Reranker를 한 번 조립한다.
- api/의 라우터를 등록한다.
- 요청마다 Request ID를 붙인다.

담당: API·UI
"""

from fastapi import FastAPI, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api import places, search
from data.sql.db import get_engine

app = FastAPI(title="신촌 한 끼 API")

app.include_router(search.router)
app.include_router(places.router)

@app.get("/health")
def health(response: Response):
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1")).scalar_one()
    except (SQLAlchemyError, RuntimeError, ValueError):
        response.status_code = 503
        return {"status": "not_ready", "checks": {"database": False}}
    return {"status": "ready", "checks": {"database": True}}