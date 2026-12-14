"""SQLAlchemy Engine과 짧은 읽기 전용 트랜잭션.

- 지금은 data/sql/db.py의 get_engine()이 같은 일을 한다.

TODO(YIJ-44): get_engine 리팩토링
- data/ 폴더는 크롤링 코드와 CSV만 남긴다. DB 연결 코드는 app/db/로 옮긴다.
- data/sql/db.py의 get_engine()(+ read_sql, load_* 헬퍼)을 이 파일로 옮긴다.
- 사용처 import를 `from app.db.connection import get_engine`으로 바꾼다.
  - app/main.py, app/api/places.py
  - scripts/build_openai_sample_embeddings.py, scripts/compare_dual_retrievers.py,
    scripts/run_e2e_recommendation.py
- data/sql/*.sql 스키마 파일 위치(data/ 유지 vs migrations/)도 같이 정한다.

담당: API·UI
참고 강의: Day31 app/db/connection.py
"""
