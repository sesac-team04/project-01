"""리뷰·식당 요약을 E5로 임베딩해 pgvector에 저장한다.

- 모델 이름, 차원, 원문 해시를 함께 저장한다.
- 전체 실행 전 1~3건으로 먼저 확인한다.

담당: 검색·RAG
참고 강의: Day25 scripts/index_overviews.py
"""
