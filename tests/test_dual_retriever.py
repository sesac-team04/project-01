"우냐냐"
"""app.rag.dual_retriever 단위 테스트."""

from __future__ import annotations

import numpy as np

from app.rag.dual_retriever import (
    DualPgVectorRetriever,
    DualRetrievalInput,
    RetrievedEvidence,
    RetrievalFilters,
    build_dual_vector_sql,
    merge_dual_hits,
)


def test_dual_input_flattens_dict_and_list_purpose() -> None:
    dict_input = DualRetrievalInput(
        raw_query="신촌역 근처 2만 원 이하 조용한 초밥집, 데이트용",
        filters=RetrievalFilters(menus=["연어초밥", "광어초밥"], price_max=20000),
        purpose={"데이트": ["분위기", "조용", "데이트"]},
        semantic_query="",
    )
    assert dict_input.build_primary_query() == dict_input.raw_query
    assert dict_input.build_purpose_query() == "데이트 분위기 조용"

    list_input = DualRetrievalInput(
        raw_query="신촌 초밥",
        purpose=["데이트", "조용", "연인과 함께"],
        semantic_query="조용하고 데이트하기 좋은 초밥집",
    )
    assert list_input.build_primary_query() == "조용하고 데이트하기 좋은 초밥집"
    assert list_input.build_purpose_query() == "데이트 조용 연인과 함께"


def test_build_dual_vector_sql_couples_menus_and_price() -> None:
    sql, params = build_dual_vector_sql(
        [0.1, 0.2],
        RetrievalFilters(menus=["연어초밥", "광어초밥"], price_min=10000, price_max=20000),
        mode="sentence",
        limit=10,
        menu_match_mode="exact",
    )
    assert "FROM naver.review_sentence_embeddings AS e" in sql
    assert "EXISTS (SELECT 1 FROM naver.menus AS m WHERE m.place_id = s.place_id" in sql
    assert "m.menu_name = ANY(%s)" in sql
    assert "m.price >= %s" in sql
    assert "m.price <= %s" in sql
    assert params == [[0.1, 0.2], ["연어초밥", "광어초밥"], 10000, 20000, [0.1, 0.2], 10]


def test_build_dual_vector_sql_review_mode_price_only() -> None:
    sql, params = build_dual_vector_sql(
        [0.5, 0.5],
        RetrievalFilters(menus=[], price_max=15000),
        mode="review",
        limit=5,
    )
    assert "FROM naver.review_embeddings AS e" in sql
    assert "m.menu_name" not in sql
    assert "m.price <= %s" in sql
    assert params == [[0.5, 0.5], 15000, [0.5, 0.5], 5]


def test_merge_dual_hits_dedupes_and_caps_per_restaurant() -> None:
    primary = [
        RetrievedEvidence(
            restaurant_id="p1", id="r1:1", text="a", review_id="r1", similarity=0.9, matched_by=["primary"]
        ),
        RetrievedEvidence(
            restaurant_id="p1", id="r1:2", text="b", review_id="r1", similarity=0.88, matched_by=["primary"]
        ),
        RetrievedEvidence(
            restaurant_id="p1", id="r2:1", text="c", review_id="r2", similarity=0.85, matched_by=["primary"]
        ),
        RetrievedEvidence(
            restaurant_id="p2", id="r3:1", text="d", review_id="r3", similarity=0.82, matched_by=["primary"]
        ),
    ]
    purpose = [
        RetrievedEvidence(
            restaurant_id="p2", id="r3:1", text="d", review_id="r3", similarity=0.91, matched_by=["purpose"]
        ),
        RetrievedEvidence(
            restaurant_id="p3", id="r4:1", text="e", review_id="r4", similarity=0.80, matched_by=["purpose"]
        ),
    ]

    p_hits, u_hits, merged = merge_dual_hits(
        primary, purpose, primary_top_k=5, purpose_top_k=3, max_total=8, max_per_restaurant=2
    )
    # p1은 최대 2건까지만 허용
    assert [h.id for h in p_hits] == ["r1:1", "r1:2", "r3:1"]
    assert [h.id for h in u_hits] == ["r3:1", "r4:1"]
    # r3:1은 중복 제거되고 matched_by가 병합, 유사도는 max(0.82, 0.91)
    assert [h.id for h in merged] == ["r1:1", "r1:2", "r3:1", "r4:1"]
    r3 = next(h for h in merged if h.id == "r3:1")
    assert r3.matched_by == ["primary", "purpose"]
    assert r3.similarity == 0.91


class _FakeEmbedder:
    def embed_texts(self, texts):
        return np.array([[0.1, 0.2] for _ in texts], dtype=np.float32)


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params):
        self.executed.append((sql, params))

    def fetchall(self):
        return self._rows


class _FakeConn:
    def __init__(self, rows):
        self.cursor_obj = _FakeCursor(rows)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return self.cursor_obj


def test_dual_retriever_executes_both_queries(monkeypatch) -> None:
    monkeypatch.setattr("app.rag.dual_retriever.register_vector", lambda conn: None)
    rows = [("place_1", "rev_1:1", "조용하고 데이트하기 좋아요", "rev_1", "스시집", 1, 0.87)]
    conns = [_FakeConn(rows), _FakeConn(rows)]
    idx = {"i": 0}

    def factory():
        c = conns[idx["i"]]
        idx["i"] += 1
        return c

    retriever = DualPgVectorRetriever(connection_factory=factory, embedder=_FakeEmbedder())
    res = retriever.retrieve(
        {
            "raw_query": "신촌역 근처 2만 원 이하 조용한 초밥집, 데이트용",
            "filters": {"menus": ["연어초밥"], "price_max": 20000, "price_min": None},
            "purpose": {"데이트": ["조용", "분위기"]},
            "semantic_query": "신촌역 근처 2만 원 이하 조용한 초밥집, 데이트용",
        },
        mode="sentence",
    )
    assert idx["i"] == 2
    assert len(res.merged_hits) == 1
    hit = res.merged_hits[0]
    assert hit.restaurant_id == "place_1"
    assert hit.id == "rev_1:1"
    assert hit.text == "조용하고 데이트하기 좋아요"
    assert hit.review_id == "rev_1"
    assert hit.matched_by == ["primary", "purpose"]
