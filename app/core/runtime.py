"""서버 시작 때 한 번 만드는 공용 객체 묶음.

- DB 엔진, E5 임베딩 모델, Cross-Encoder Reranker를 로드해 보관한다.
- 요청마다 모델을 다시 로드하지 않게 한다.

담당: 검색·RAG
참고 강의: Day31 app/core/runtime.py
"""
