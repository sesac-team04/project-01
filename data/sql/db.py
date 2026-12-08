"""팀 PostgreSQL(teamdb)의 naver 스키마를 pandas DataFrame으로 불러온다.

준비
- 패키지: pandas, sqlalchemy, psycopg[binary], python-dotenv (requirements.txt에 포함)
- 프로젝트 루트 .env에 접속 주소를 넣는다. 비밀번호는 Linear 가이드 문서 참고.
    DATABASE_URL=postgresql+psycopg://team04:<비밀번호>@192.168.100.68:5432/teamdb

사용 예
    from data.sql.db import load_restaurants, load_menus, load_reviews, read_sql

    restaurants = load_restaurants()
    menus = load_menus(place_ids=["33525384"])
    reviews = load_reviews(place_ids=["33525384"], text_only=True, limit=100)
    df = read_sql("SELECT count(*) AS n FROM naver.reviews WHERE has_photo")

연결 확인: 프로젝트 루트에서 `python -m data.sql.db`
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import Engine

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "naver"
CONNECT_TIMEOUT_SECONDS = 5


@lru_cache(maxsize=1)
def get_engine(url: str | None = None) -> Engine:
    """DATABASE_URL로 SQLAlchemy 엔진을 만든다. 한 번 만든 엔진은 재사용한다."""
    load_dotenv(PROJECT_ROOT / ".env")
    url = url or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL이 없습니다. 프로젝트 루트 .env에 "
            "DATABASE_URL=postgresql+psycopg://team04:<비밀번호>@<호스트>:5432/teamdb 를 넣어 주세요."
        )
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


def read_sql(sql: str, params: dict[str, Any] | None = None) -> pd.DataFrame:
    """SQL을 실행해 결과를 DataFrame으로 돌려준다. 값은 :이름 형식의 파라미터로 넘긴다."""
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


def _select(
    table: str,
    columns: str = "*",
    place_ids: Iterable[str] | None = None,
    where: list[str] | None = None,
    order_by: str | None = None,
    limit: int | None = None,
) -> pd.DataFrame:
    conditions = list(where or [])
    params: dict[str, Any] = {}
    statement_params = []
    if place_ids is not None:
        params["place_ids"] = [str(place_id) for place_id in place_ids]
        conditions.append("place_id IN :place_ids")
        statement_params.append(bindparam("place_ids", expanding=True))

    sql = f"SELECT {columns} FROM {SCHEMA}.{table}"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    if order_by:
        sql += f" ORDER BY {order_by}"
    if limit is not None:
        sql += " LIMIT :limit"
        params["limit"] = int(limit)

    statement = text(sql).bindparams(*statement_params)
    with get_engine().connect() as conn:
        return pd.read_sql(statement, conn, params=params)


def load_restaurants() -> pd.DataFrame:
    """식당 786곳 전체."""
    return _select("restaurants", order_by="place_id")


def load_menus(place_ids: Iterable[str] | None = None) -> pd.DataFrame:
    """메뉴. place_ids를 주면 그 식당들만 가져온다.

    price는 price_raw에서 계산한 숫자 가격이다 (범위는 최저가, 할인은 할인가, 가격 변동은 NULL).
    """
    return _select("menus", place_ids=place_ids, order_by="place_id, menu_id")


def load_reviews(
    place_ids: Iterable[str] | None = None,
    text_only: bool = False,
    limit: int | None = None,
) -> pd.DataFrame:
    """리뷰. 전체는 약 19만 건이라 필요하면 place_ids나 limit으로 줄여서 쓴다.

    text_only=True면 본문이 빈 리뷰(사진만 올린 리뷰 등)를 제외한다.
    """
    where = ["review_text <> ''"] if text_only else None
    return _select(
        "reviews",
        place_ids=place_ids,
        where=where,
        order_by="place_id, visit_date DESC NULLS LAST",
        limit=limit,
    )


def table_counts() -> pd.DataFrame:
    """테이블별 행 수. 연결 확인용."""
    return read_sql(
        f"""
        SELECT 'restaurants' AS table_name, count(*) AS rows FROM {SCHEMA}.restaurants
        UNION ALL SELECT 'menus', count(*) FROM {SCHEMA}.menus
        UNION ALL SELECT 'reviews', count(*) FROM {SCHEMA}.reviews
        """
    )


if __name__ == "__main__":
    print(table_counts().to_string(index=False))
    sample_id = load_restaurants()["place_id"].iloc[0]
    print(f"\n식당 {sample_id}의 메뉴 {len(load_menus([sample_id]))}개, "
          f"리뷰 {len(load_reviews([sample_id]))}건")
