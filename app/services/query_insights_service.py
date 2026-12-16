"""질문 받는 매장 카드 (query-insights).
- 질문 키워드 언급 수: 준하님 질문 해석기의 purpose 첫 키로 이 매장 리뷰를 센다. LLM 없음.
담당: API·UI
"""

from functools import lru_cache
from sqlalchemy import text

from app.rag.query.mvp import MvpQueryInterpreter
from app.rag.search_pipeline import load_distinct_menu_names
from app.schemas.dashboard import Mention
from data.sql.db import get_engine

MENTION_QUERY = text("""
                     SELECT COUNT(*)
                     FROM naver.reviews
                     WHERE place_id = :place_id
                       AND review_text ILIKE ANY(:patterns)
                     """)

@lru_cache(maxsize=1)
def get_interpreter() -> MvpQueryInterpreter:
    """메뉴 이름을 DB에서 한 번만 읽어 질문 해석기를 만든다."""
    return MvpQueryInterpreter(load_distinct_menu_names(get_engine()))

def build_mention(place_id: str, query: str) -> Mention | None:
    purpose = get_interpreter().interpret_query(query)["purpose"]
    if not purpose:
        return None
    keyword, expressions = next(iter(purpose.items()))
    patterns = [f"%{expr}%" for expr in expressions]
    with get_engine().connect() as connection:
        count = connection.execute(
            MENTION_QUERY, {"place_id": place_id, "patterns": patterns}).scalar_one()
    return Mention(keyword=keyword, review_count=count)