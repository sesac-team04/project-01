"""/health 사전 점검.

- DB 연결, 임베딩 테이블 존재, 모델 로드 여부를 확인한다.
"""

import os

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.rag.embeddings import get_openai_embedder
from app.services.search_service import preload_default_pipeline
from data.sql.db import get_engine

def check_readiness() -> dict[str, bool]:
    checks = {
        "database": False,
        "embedding_table": False,
        "embedding_model": False,
        "search_pipeline": False,
        "openai_configured": False
    }

    try:
        with get_engine().connect() as connection:

            # 1. DB 연결 확인
            connection.execute(text("SELECT 1")).scalar_one()
            checks["database"] = True

            # 2. 임베딩 테이블 확인
            query = text("""
                         SELECT model_name,
                                dims,
                                vector_dims(embedding) AS actual_dims
                         FROM naver.review_embeddings
                         WHERE embedding IS NOT NULL
                             LIMIT 1
                         """)

            row = connection.execute(query).mappings().one_or_none()
            checks["embedding_table"] = row is not None

            # 3. 임베딩 모델 및 벡터 차원 일치 확인
            if row is not None:
                embedder = get_openai_embedder()

                checks["embedding_model"] = (
                    row["model_name"] == embedder.model_name
                    and row["dims"] == embedder.dims
                    and row["actual_dims"] == embedder.dims
                )

    except (SQLAlchemyError, RuntimeError, ValueError):
        pass

    if checks["database"]:
        checks["search_pipeline"] = preload_default_pipeline()

    checks["openai_configured"] = bool(
        os.getenv("OPENAI_API_KEY", "").strip()
    )

    return checks