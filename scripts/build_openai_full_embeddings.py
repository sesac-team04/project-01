"""전체 매장(naver.reviews) OpenAI 1536차원 임베딩 멱등·청크 적재 스크립트.

특징:
- 공용 DB 스키마를 변경(ALTER/DROP)하지 않고 기존 1536차원 테이블에만 적재
- 동일 text_hash는 OpenAI API를 1번만 호출해 비용·시간 절감
- 청크 단위로 DB 커밋해 중단 시에도 손실 없이 이어달리기(Resume) 가능
- --dry-run (API 호출 없이 대상 건수·예상 비용 확인), --limit N (소량 검증) 지원
- --mode sentence | review | both 선택 가능 (기본값: sentence)
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Iterable

import numpy as np
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from sqlalchemy import text

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.rag.embeddings import OpenAIEmbedder, l2_normalize
from app.rag.sentences import (
    ReviewSentence,
    clean_review_text,
    compute_text_hash,
    split_review_sentences,
)
from data.sql.db import get_engine

MAX_SINGLE_TEXT_CHARS = 5000
MAX_BATCH_CHARS = 100_000
PRICE_PER_1M_TOKENS_USD = 0.02


def _truncate_text(value: str, max_chars: int = MAX_SINGLE_TEXT_CHARS) -> str:
    cleaned = value.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars]


def _verify_tables_exist(engine, modes: set[str]) -> None:
    """공용 DB 스키마를 수정하지 않고 필요한 1536차원 테이블 존재 여부만 확인합니다."""
    required = []
    if "review" in modes:
        required.append("review_embeddings")
    if "sentence" in modes:
        required.extend(["review_sentences", "review_sentence_embeddings"])

    with engine.connect() as conn:
        for table in required:
            exists = conn.execute(
                text(
                    """
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema = 'naver' AND table_name = :tbl
                    """
                ),
                {"tbl": table},
            ).scalar()
            if not exists:
                raise RuntimeError(
                    f"필수 테이블 naver.{table} 이(가) 존재하지 않습니다. "
                    "data/sql/04~06 DDL을 먼저 적용하세요."
                )


def _fetch_all_reviews(engine, *, limit: int | None = None) -> list[dict[str, str]]:
    sql = """
        SELECT review_key, place_id, review_text
        FROM naver.reviews
        WHERE review_text IS NOT NULL
          AND btrim(review_text) <> ''
        ORDER BY place_id, review_key
    """
    params: dict[str, int] = {}
    if limit is not None:
        sql += " LIMIT :limit"
        params["limit"] = limit

    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
    return [dict(r) for r in rows]


def _embed_batch_with_retry(
    embedder: OpenAIEmbedder,
    texts: list[str],
    *,
    max_retries: int = 5,
) -> np.ndarray:
    client = embedder._get_client()
    safe_texts = [_truncate_text(t) for t in texts]

    for attempt in range(1, max_retries + 1):
        try:
            response = client.embeddings.create(
                model=embedder.model_name,
                input=safe_texts,
            )
            ordered = sorted(response.data, key=lambda item: item.index)
            arr = np.asarray([item.embedding for item in ordered], dtype=np.float32)
            if arr.shape[1] != embedder.dims:
                raise ValueError(
                    f"임베딩 차원 불일치: expected={embedder.dims}, actual={arr.shape[1]}"
                )
            return l2_normalize(arr)
        except Exception as exc:
            if attempt >= max_retries:
                raise
            wait_sec = min(2.0**attempt, 30.0)
            print(
                f"  [WARN] OpenAI API 오류({type(exc).__name__}), "
                f"{wait_sec:.1f}초 후 재시도 ({attempt}/{max_retries})...",
                flush=True,
            )
            time.sleep(wait_sec)
    raise RuntimeError("unreachable")


def _iter_safe_batches(
    hashes: list[str],
    hash_to_text: dict[str, str],
    *,
    max_items: int,
    max_chars: int = MAX_BATCH_CHARS,
) -> Iterable[tuple[list[str], list[str]]]:
    batch_hashes: list[str] = []
    batch_texts: list[str] = []
    char_acc = 0

    for h in hashes:
        t = _truncate_text(hash_to_text[h])
        if batch_hashes and (len(batch_hashes) >= max_items or char_acc + len(t) > max_chars):
            yield batch_hashes, batch_texts
            batch_hashes = []
            batch_texts = []
            char_acc = 0
        batch_hashes.append(h)
        batch_texts.append(t)
        char_acc += len(t)

    if batch_hashes:
        yield batch_hashes, batch_texts


def _to_float32_array(vec) -> np.ndarray:
    if isinstance(vec, np.ndarray):
        return vec.astype(np.float32, copy=False)
    if hasattr(vec, "to_numpy"):
        return vec.to_numpy().astype(np.float32, copy=False)
    if hasattr(vec, "to_list"):
        return np.asarray(vec.to_list(), dtype=np.float32)
    return np.asarray(vec, dtype=np.float32)


def _load_existing_hash_vectors(
    raw_conn,
    table_name: str,
    model_name: str,
) -> dict[str, np.ndarray]:
    """이미 DB에 저장된 text_hash -> embedding 캐시를 불러와 API 중복 호출을 막습니다."""
    cache: dict[str, np.ndarray] = {}
    with raw_conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT DISTINCT ON (text_hash) text_hash, embedding
            FROM naver.{table_name}
            WHERE model_name = %s
            """,
            (model_name,),
        )
        for text_hash, vec in cur:
            cache[text_hash] = _to_float32_array(vec)
    return cache


def _ingest_reviews(
    engine,
    embedder: OpenAIEmbedder,
    raw_reviews: list[dict[str, str]],
    *,
    batch_size: int,
    commit_chunk: int,
    dry_run: bool,
) -> None:
    print("\n--- [MODE: REVIEW] naver.review_embeddings 준비 ---", flush=True)
    items: list[dict[str, str]] = []
    for r in raw_reviews:
        cleaned = clean_review_text(r["review_text"])
        if not cleaned:
            continue
        items.append(
            {
                "review_key": r["review_key"],
                "place_id": r["place_id"],
                "cleaned_text": cleaned,
                "text_hash": compute_text_hash(cleaned),
            }
        )

    with engine.connect() as conn:
        existing_keys = {
            (row[0], row[1], row[2])
            for row in conn.execute(
                text("SELECT review_key, text_hash, model_name FROM naver.review_embeddings")
            ).all()
        }

    pending = [
        it
        for it in items
        if (it["review_key"], it["text_hash"], embedder.model_name) not in existing_keys
    ]
    unique_texts = {it["text_hash"]: it["cleaned_text"] for it in pending}
    est_chars = sum(len(v) for v in unique_texts.values())
    est_tokens = int(est_chars * 0.85)
    est_usd = est_tokens / 1_000_000 * PRICE_PER_1M_TOKENS_USD

    print(
        f"  유효 리뷰: {len(items):,}건 | 미적재: {len(pending):,}건 | "
        f"고유 텍스트: {len(unique_texts):,}건 (~{est_tokens:,} tokens, 약 ${est_usd:.4f})",
        flush=True,
    )
    if dry_run or not pending:
        return

    raw_conn = engine.raw_connection()
    try:
        register_vector(raw_conn.driver_connection)
        hash_vec_cache = _load_existing_hash_vectors(
            raw_conn, "review_embeddings", embedder.model_name
        )
        print(f"  DB 기존 해시 캐시 재사용 가능: {len(hash_vec_cache):,}건", flush=True)

        t0 = time.perf_counter()
        inserted = 0
        api_calls = 0

        for start in range(0, len(pending), commit_chunk):
            chunk = pending[start : start + commit_chunk]
            missing_hashes = list(
                dict.fromkeys(
                    it["text_hash"]
                    for it in chunk
                    if it["text_hash"] not in hash_vec_cache
                )
            )
            for b_hashes, b_texts in _iter_safe_batches(
                missing_hashes, unique_texts, max_items=batch_size
            ):
                vecs = _embed_batch_with_retry(embedder, b_texts)
                api_calls += 1
                for h, vec in zip(b_hashes, vecs, strict=True):
                    hash_vec_cache[h] = vec

            with raw_conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO naver.review_embeddings
                        (review_key, place_id, cleaned_text, model_name, dims, text_hash, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (review_key) DO UPDATE SET
                        cleaned_text = EXCLUDED.cleaned_text,
                        model_name = EXCLUDED.model_name,
                        dims = EXCLUDED.dims,
                        text_hash = EXCLUDED.text_hash,
                        embedding = EXCLUDED.embedding,
                        updated_at = now()
                    """,
                    [
                        (
                            it["review_key"],
                            it["place_id"],
                            it["cleaned_text"],
                            embedder.model_name,
                            embedder.dims,
                            it["text_hash"],
                            hash_vec_cache[it["text_hash"]],
                        )
                        for it in chunk
                    ],
                )
            raw_conn.commit()
            inserted += len(chunk)
            elapsed = time.perf_counter() - t0
            rate = inserted / elapsed if elapsed > 0 else 0.0
            eta = (len(pending) - inserted) / rate if rate > 0 else 0.0
            print(
                f"  [REVIEW] {inserted:,}/{len(pending):,} ({inserted/len(pending)*100:.1f}%) | "
                f"api_calls={api_calls} | {elapsed:.1f}s 경과 | ETA {eta:.0f}s",
                flush=True,
            )
    finally:
        raw_conn.close()


def _ingest_sentences(
    engine,
    embedder: OpenAIEmbedder,
    raw_reviews: list[dict[str, str]],
    *,
    batch_size: int,
    commit_chunk: int,
    dry_run: bool,
) -> None:
    print("\n--- [MODE: SENTENCE] naver.review_sentences + review_sentence_embeddings 준비 ---", flush=True)
    sentences: list[ReviewSentence] = []
    for r in raw_reviews:
        sentences.extend(
            split_review_sentences(
                r["review_text"],
                review_key=r["review_key"],
                place_id=r["place_id"],
            )
        )

    with engine.connect() as conn:
        existing_sent_keys = {
            (row[0], row[1])
            for row in conn.execute(
                text("SELECT review_key, sentence_idx FROM naver.review_sentences")
            ).all()
        }
        existing_emb_keys = {
            (row[0], row[1], row[2], row[3])
            for row in conn.execute(
                text(
                    """
                    SELECT review_key, sentence_idx, text_hash, model_name
                    FROM naver.review_sentence_embeddings
                    """
                )
            ).all()
        }

    pending_sentences = [
        s for s in sentences if (s.review_key, s.sentence_idx) not in existing_sent_keys
    ]
    pending_embs = [
        s
        for s in sentences
        if (s.review_key, s.sentence_idx, s.text_hash, embedder.model_name)
        not in existing_emb_keys
    ]
    unique_texts = {s.text_hash: s.sentence_text for s in pending_embs}
    est_chars = sum(len(v) for v in unique_texts.values())
    est_tokens = int(est_chars * 0.85)
    est_usd = est_tokens / 1_000_000 * PRICE_PER_1M_TOKENS_USD

    print(
        f"  전체 문장: {len(sentences):,}건 | 미적재 문장: {len(pending_sentences):,}건 | "
        f"미적재 임베딩: {len(pending_embs):,}건 | "
        f"고유 문장: {len(unique_texts):,}건 (~{est_tokens:,} tokens, 약 ${est_usd:.4f})",
        flush=True,
    )
    if dry_run or (not pending_sentences and not pending_embs):
        return

    raw_conn = engine.raw_connection()
    try:
        register_vector(raw_conn.driver_connection)

        # 1) review_sentences 먼저 청크 적재 (FK 만족)
        if pending_sentences:
            t_s = time.perf_counter()
            s_inserted = 0
            for start in range(0, len(pending_sentences), commit_chunk * 2):
                chunk = pending_sentences[start : start + commit_chunk * 2]
                with raw_conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO naver.review_sentences
                            (review_key, sentence_idx, place_id, sentence_text, char_start, char_end, text_hash)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (review_key, sentence_idx) DO UPDATE SET
                            sentence_text = EXCLUDED.sentence_text,
                            char_start = EXCLUDED.char_start,
                            char_end = EXCLUDED.char_end,
                            text_hash = EXCLUDED.text_hash
                        """,
                        [
                            (
                                s.review_key,
                                s.sentence_idx,
                                s.place_id,
                                s.sentence_text,
                                s.char_start,
                                s.char_end,
                                s.text_hash,
                            )
                            for s in chunk
                        ],
                    )
                raw_conn.commit()
                s_inserted += len(chunk)
            print(
                f"  [SENTENCES TABLE] {s_inserted:,}건 적재 완료 ({time.perf_counter() - t_s:.1f}s)",
                flush=True,
            )

        # 2) review_sentence_embeddings 청크 적재
        if pending_embs:
            hash_vec_cache = _load_existing_hash_vectors(
                raw_conn, "review_sentence_embeddings", embedder.model_name
            )
            print(f"  DB 기존 해시 캐시 재사용 가능: {len(hash_vec_cache):,}건", flush=True)

            t0 = time.perf_counter()
            inserted = 0
            api_calls = 0

            for start in range(0, len(pending_embs), commit_chunk):
                chunk = pending_embs[start : start + commit_chunk]
                missing_hashes = list(
                    dict.fromkeys(
                        s.text_hash for s in chunk if s.text_hash not in hash_vec_cache
                    )
                )
                for b_hashes, b_texts in _iter_safe_batches(
                    missing_hashes, unique_texts, max_items=batch_size
                ):
                    vecs = _embed_batch_with_retry(embedder, b_texts)
                    api_calls += 1
                    for h, vec in zip(b_hashes, vecs, strict=True):
                        hash_vec_cache[h] = vec.tolist()

                with raw_conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO naver.review_sentence_embeddings
                            (review_key, sentence_idx, place_id, model_name, dims, text_hash, embedding)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (review_key, sentence_idx) DO UPDATE SET
                            model_name = EXCLUDED.model_name,
                            dims = EXCLUDED.dims,
                            text_hash = EXCLUDED.text_hash,
                            embedding = EXCLUDED.embedding,
                            updated_at = now()
                        """,
                        [
                            (
                                s.review_key,
                                s.sentence_idx,
                                s.place_id,
                                embedder.model_name,
                                embedder.dims,
                                s.text_hash,
                                hash_vec_cache[s.text_hash],
                            )
                            for s in chunk
                        ],
                    )
                raw_conn.commit()
                inserted += len(chunk)
                elapsed = time.perf_counter() - t0
                rate = inserted / elapsed if elapsed > 0 else 0.0
                eta = (len(pending_embs) - inserted) / rate if rate > 0 else 0.0
                print(
                    f"  [SENT_EMB] {inserted:,}/{len(pending_embs):,} "
                    f"({inserted/len(pending_embs)*100:.1f}%) | "
                    f"api_calls={api_calls} | {elapsed:.1f}s 경과 | ETA {eta:.0f}s",
                    flush=True,
                )
    finally:
        raw_conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="전체 매장 OpenAI 1536차원 임베딩 멱등·청크 적재 스크립트"
    )
    parser.add_argument(
        "--mode",
        choices=("sentence", "review", "both"),
        default="sentence",
        help="적재 대상: sentence(문장 단위), review(리뷰 전체), both(둘 다)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="앞에서 N건의 리뷰만 처리 (소량 검증용, 미지정 시 전체)",
    )
    parser.add_argument("--batch-size", type=int, default=256, help="OpenAI API 1회 호출 최대 문장 수")
    parser.add_argument("--commit-chunk", type=int, default=2000, help="DB 커밋 단위 행 수")
    parser.add_argument("--dry-run", action="store_true", help="API 호출·DB 쓰기 없이 건수/예상 비용만 출력")
    args = parser.parse_args()

    load_dotenv(_PROJECT_ROOT / ".env")
    engine = get_engine()
    embedder = OpenAIEmbedder(batch_size=args.batch_size)

    modes = {"sentence", "review"} if args.mode == "both" else {args.mode}
    _verify_tables_exist(engine, modes)

    print(
        f"=== FULL EMBEDDING LOADER (model={embedder.model_name}, dims={embedder.dims}, "
        f"mode={args.mode}, limit={args.limit}, dry_run={args.dry_run}) ===",
        flush=True,
    )
    t_all = time.perf_counter()
    raw_reviews = _fetch_all_reviews(engine, limit=args.limit)
    print(f"DB에서 유효 텍스트 리뷰 {len(raw_reviews):,}건 로드 완료", flush=True)

    if "review" in modes:
        _ingest_reviews(
            engine,
            embedder,
            raw_reviews,
            batch_size=args.batch_size,
            commit_chunk=args.commit_chunk,
            dry_run=args.dry_run,
        )
    if "sentence" in modes:
        _ingest_sentences(
            engine,
            embedder,
            raw_reviews,
            batch_size=args.batch_size,
            commit_chunk=args.commit_chunk,
            dry_run=args.dry_run,
        )

    with engine.connect() as conn:
        rev_cnt = conn.execute(text("SELECT count(*) FROM naver.review_embeddings")).scalar()
        sent_cnt = conn.execute(text("SELECT count(*) FROM naver.review_sentences")).scalar()
        sent_emb_cnt = conn.execute(
            text("SELECT count(*) FROM naver.review_sentence_embeddings")
        ).scalar()

    print("\n=== FINAL DB STATUS ===", flush=True)
    print(f"  naver.review_embeddings:          {rev_cnt:,} rows", flush=True)
    print(f"  naver.review_sentences:           {sent_cnt:,} rows", flush=True)
    print(f"  naver.review_sentence_embeddings: {sent_emb_cnt:,} rows", flush=True)
    print(f"  total elapsed: {time.perf_counter() - t_all:.2f}s", flush=True)


if __name__ == "__main__":
    main()
