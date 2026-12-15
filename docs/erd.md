# 신촌 한 끼 ERD

공용 DB `naver` 스키마에 실제로 있는 테이블을 정리한 문서다. 2026-12-15에 DB를 직접 조회해 확인했다. 각 테이블이 어느 화면에 쓰이는지는 [API 명세](api-spec.md)를 따른다.

## 전체 구조

```mermaid
erDiagram
    restaurants ||--o{ menus : "판매"
    restaurants ||--o{ reviews : "받음"
    reviews ||--o| review_embeddings : "임베딩"
    reviews ||--o| review_sentiments : "감성·키워드"

    restaurants {
        text place_id PK
        text place_name
        text kakao_place_id
        text road_address
        text lot_address
        text category_name
        int distance_m
        text kakao_match_method
        int menu_count
        int collected_review_count
        jsonb one_liner
        int photo_review_count
        numeric photo_review_rate
    }
    menus {
        bigserial menu_id PK
        text place_id FK
        text menu_name
        text price_raw
        int price
    }
    reviews {
        text review_key PK
        text place_id FK
        text place_name
        text visit_date_raw
        date visit_date
        text review_text
        bool has_photo
        timestamptz collected_at
    }
    review_embeddings {
        text review_key PK, FK
        text place_id FK
        text cleaned_text
        text model_name
        int dims
        text text_hash
        vector embedding
        timestamptz created_at
        timestamptz updated_at
    }
    review_sentiments {
        text review_key PK, FK
        text place_id FK
        text review_text_hash
        text sentiment_label
        float negative_probability
        float positive_probability
        float neutral_probability
        text_array keywords
        text status
        text error_message
        timestamptz created_at
        timestamptz updated_at
    }
```

`review_embeddings`와 `review_sentiments`는 `place_id`를 중복으로 갖고 `restaurants`도 참조한다. 매장별로 바로 거르기 위해서다. 그림에는 `reviews`와의 관계만 그렸다.

## 테이블 목록

| 테이블 | 행 수 | 만든 SQL | 담당 | 쓰는 곳 |
| --- | ---: | --- | --- | --- |
| `restaurants` | 786 | 01, 사진 컬럼은 08 | 공통 | 매장 기본 정보, 검색 후보, AI 한 줄, 신뢰도 사진 비율 |
| `menus` | 17,130 | 01, 가격은 03 | 공통 | 검색 가격 필터 |
| `reviews` | 195,156 | 01, 방문일은 03 | 공통 | 모든 분석의 원본, 월별 리뷰 수, 근거 리뷰 |
| `review_embeddings` | 185,626 | 06 | 검색 (YIJ-38) | 리뷰 단위 의미 검색 (pgvector HNSW) |
| `review_sentiments` | 187,528 | 07 | 감성 분석 (YIJ-39) | 감성 비율, 칭찬·불만 키워드, 워드클라우드 |

SQL 파일은 [data/sql](../data/sql/)에 있다.

## 컬럼 메모

- **`restaurants.collected_review_count`**: 수집한 리뷰 수다. 매장당 최신 500건까지만 모았기 때문에 최댓값이 500이다.
- **`restaurants.photo_review_count`, `photo_review_rate`**: `reviews.has_photo`로 계산한 매장별 사진 리뷰 수와 비율(0~100, %)이다. [08_add_restaurant_photo_columns.sql](../data/sql/08_add_restaurant_photo_columns.sql)로 추가하고 채운다. 리뷰가 없는 매장 10곳은 `NULL`이다. 이전에 쓰던 `naver.photo_review_rates` 테이블을 대신하며, 그 테이블은 삭제했다.
- **`restaurants.one_liner`**: AI 한 줄 요약(JSONB, API `one_liner` 형식)이다. [generate_restaurant_one_liners.py](../scripts/generate_restaurant_one_liners.py)가 만든 [CSV](../data/csv/restaurant_one_liners.csv)를 넣는다. 이 컬럼을 추가한 SQL 파일은 없다.
- **`review_sentiments.keywords`**: 리뷰에서 뽑은 키워드 배열(`text[]`)이다. 워드클라우드와 칭찬·불만 키워드가 이 컬럼을 펼쳐 센다. 07 SQL에는 없고 나중에 DB에서 추가됐다.
- **`review_sentiments.status`**: `completed`이면 감성 라벨과 세 확률이 모두 있고, `failed`이면 `error_message`에 이유가 남는다. `sentiment_label`은 `Positive`, `Neutral`, `Negative` 중 하나다.
- **`review_embeddings.embedding`**: `text-embedding-3-small` 1536차원 벡터다. 코사인 거리 HNSW 인덱스가 걸려 있다.

## 따로 저장하지 않는 값

아래 값은 테이블을 만들지 않고 요청마다 위 테이블에서 계산한다.

- 월별 리뷰 수, 날짜 몰림·급증 신호: `reviews`
- 워드클라우드, 감성 비율, 칭찬·불만 상위 키워드: `review_sentiments`
- 검색 추천 이유, 질문 키워드 언급 수: 검색 결과와 `reviews`

## 남아 있는 정리거리

- [04_create_review_sentences.sql](../data/sql/04_create_review_sentences.sql), [05_create_sentence_embeddings.sql](../data/sql/05_create_sentence_embeddings.sql)의 문장 단위 테이블(`review_sentences`, `review_sentence_embeddings`)은 공용 DB에 없다. 리뷰 단위 임베딩(06)을 쓰기로 했다. 그런데 `app/rag/dual_retriever.py`에는 아직 이 두 테이블을 읽는 코드가 있다.
- 초안 단계에서 제안했던 `review_keywords`, `place_keywords`, `place_monthly_stats`, `place_monthly_keywords`, `place_trust`, `place_insights`는 만들지 않았다. 키워드는 `review_sentiments.keywords`가, AI 한 줄은 `restaurants.one_liner`가 대신한다.
