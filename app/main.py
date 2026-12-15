"""FastAPI 앱 진입점.

- Lifespan에서 core/runtime.py로 DB·E5·Reranker를 한 번 조립한다.
- api/의 라우터를 등록한다.
- 요청마다 Request ID를 붙인다.
- Hugging Face 감성 집계 조회 API를 제공한다.

담당: API·UI
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api import monthly_review_spikes, places, search
from data.sql.db import get_engine
from app.db.sentiment_repository import get_place_sentiment
from app.services.hf_sentiment_service import aggregate_place
from app.services.search_service import preload_default_pipeline
from app.schemas.sentiment import PlaceSentimentSummary
from fastapi.staticfiles import StaticFiles


@asynccontextmanager
async def lifespan(_app: FastAPI):
    preload_default_pipeline()
    yield


app = FastAPI(title="신촌 한 끼 API", lifespan=lifespan)

app.include_router(search.router)
app.include_router(places.router)
app.include_router(monthly_review_spikes.router)

@app.get("/health")
def health(response: Response):
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1")).scalar_one()
    except (SQLAlchemyError, RuntimeError, ValueError):
        response.status_code = 503
        return {"status": "not_ready", "checks": {"database": False}}
    return {"status": "ready", "checks": {"database": True}}

app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")