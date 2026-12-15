# 신촌 한 끼 API 명세 초안

서대문캠퍼스 주변에서 식당을 찾는 사용자가 자연어로 검색하면, 첫 버전은 1위 매장 한 곳을 추천 근거와 함께 보여주고 그 매장의 리뷰 분석 대시보드로 이어진다. 검색 API가 추천 매장 ID와 추천 이유, 근거 리뷰를 반환하면 화면이 그 ID로 대시보드를 조회한다. 대시보드에는 매장별로 미리 분석한 결과(AI 한 줄, 최근 달라진 점, 워드클라우드, 감성 분석, 신뢰도 신호)가 들어가고, 질문에 따라 달라지는 카드(질문 키워드 언급 수, 이렇게 주문하세요)는 별도 API로 받는다. 이 문서는 Linear 이슈 YIJ-37(전처리), YIJ-38(검색), YIJ-39(감성 분석), YIJ-40(리뷰 신뢰도), YIJ-41(리뷰 분석 나머지 영역)에서 정한 내용을 기준으로 한 팀 검토용 명세다. 아직 만들지 않은 필드는 각 절에 **(미구현)**으로 표시했다. 테이블 구조는 [ERD 초안](erd.md)을 따른다.

| 메서드 | 경로 | 용도 | 구현 |
| --- | --- | --- | --- |
| `POST` | `/api/v1/search` | 검색어를 받아 1위 추천 매장의 ID, 추천 이유, 근거 리뷰를 반환 | 구현 |
| `GET` | `/api/v1/places/{place_id}/dashboard` | 미리 분석한 매장 리포트와 화면에 펼쳐 볼 리뷰 최대 20건을 반환 | 일부 구현 |
| `POST` | `/api/v1/places/{place_id}/query-insights` | 질문을 받아 그 매장에서 질문 키워드를 언급한 리뷰 수와 "이렇게 주문하세요"를 반환 | 언급 수만 구현 |
| `GET` | `/api/analytics/monthly-review-spikes/{place_id}` | 매장의 월별 리뷰 수와 리뷰가 몰린 달을 반환 (임시, 대시보드 `trust`로 옮길 수 있음) | 구현 |
| `GET` | `/health` | DB, 임베딩 테이블, 임베딩 모델이 요청을 처리할 준비가 됐는지 확인 | DB만 구현 |

요청 본문이 있는 경우 `Content-Type: application/json`을 사용한다. 모든 API 응답은 JSON이며 `X-Request-ID` 응답 헤더로 로그와 연결한다 **(미구현)**. `place_id`와 `review_key`는 DB(`naver.restaurants.place_id`, `naver.reviews.review_key`)와 같은 문자열이고, 가격은 원 단위 정수다. 거리는 검색 조건과 화면에서 제외한다(YIJ-37). 화면은 `frontend/`에 있고, 서버를 켜면 `/`에서 열린다. 주소에 `?place=<place_id>&q=<질문>`을 붙이면 검색을 건너뛰고 그 매장을 바로 연다. 아래 식당명과 값은 명세 설명용 예시다.

## 검색 `POST /api/v1/search`

### 요청

`query`는 필수 문자열이다. 앞뒤 공백을 제거한 뒤 5~200자를 허용한다.

```json
{
  "query": "2만 원 이하 조용한 초밥집, 데이트용"
}
```

### 응답 `200 OK`

| 필드 | 타입 | 의미 |
| --- | --- | --- |
| `results` | `object[]` | 추천 매장 목록. 첫 버전에서는 최대 1건이며, 결과가 없으면 `[]` |
| `results[].place_id` | `string` | 추천 매장 ID. 화면이 매장 대시보드를 조회할 때 사용 |
| `results[].reason` | `string` | "내 질문에 맞을까?" 카드 본문. 이 매장이 질문에 맞는 점을 두세 문장으로 설명한다. 검색 후보와 근거 리뷰를 받은 LLM이 작성한다 |
| `results[].evidence` | `object[]` | `reason`을 뒷받침하는 리뷰 인용. 1건 이상 |
| `results[].evidence[].review_key` | `string` | 근거 리뷰 ID |
| `results[].evidence[].quote` | `string` | 리뷰 원문에서 근거가 된 구절. 원문에 글자 그대로 있는 부분만 담는다 |
| `results[].evidence[].visit_date` | `string` 또는 `null` | `YYYY-MM-DD` 형식의 방문 날짜. 인용 옆 날짜 배지에 사용 |

추천 결과가 있는 경우

```json
{
  "results": [
    {
      "place_id": "100001",
      "reason": "조용해서 둘이 이야기하기 좋았다는 리뷰가 여러 건 있어요. 대표 메뉴인 모둠초밥이 17,000원이라 2만 원 안에서 먹을 수 있어요.",
      "evidence": [
        {
          "review_key": "example-review-04",
          "quote": "조용해서 둘이 이야기하기 좋았어요",
          "visit_date": "2026-11-29"
        },
        {
          "review_key": "example-review-11",
          "quote": "데이트하러 왔는데 분위기 차분하고 좋네요",
          "visit_date": "2026-10-03"
        }
      ]
    }
  ]
}
```

화면은 검색 응답의 `reason`과 `evidence`를 들고 있다가 대시보드와 함께 "내 질문에 맞을까?" 카드로 그린다. 이 카드는 질문마다 값이 달라서 대시보드 API에 넣지 않는다. 검색을 거치지 않고 대시보드로 바로 들어오면 카드를 숨긴다.

`reason`은 질문에 나온 조건 가운데 리뷰나 메뉴에 근거가 있는 것만 다룬다. 질문에 가격이 없으면 가격을 말하지 않고, 근거가 없는 조건은 지어내지 않는다.

추천 결과가 없는 경우

```json
{
  "results": []
}
```

결과가 없는 경우는 두 가지다. SQL 필터(메뉴·가격)를 통과한 매장이 없을 때와, 검색된 리뷰가 질문을 뒷받침하지 못해 LLM이 추천을 보류할 때다. 두 경우 모두 조건을 완화해 다시 찾지 않고 `[]`를 반환한다.

### 검색 내부 흐름

화면에 노출하지 않는 모듈 간 입출력이다. 각 단계의 상세는 담당 이슈를 따른다.

1. **질문 해석 (YIJ-37, 입력 전처리)**: 질문 원문을 아래 객체로 바꾼다. 사전으로 별칭을 표준 메뉴로, 메뉴군을 실제 메뉴로, 방문 목적을 관련 표현으로 확장한다. 가격은 정규식으로 추출하고, 추출하지 못하면 `null`이다. [질문 해석기](../app/rag/query/mvp.py)

   ```json
   {
     "raw_query": "2만 원 이하 조용한 초밥집, 데이트용",
     "filters": {
       "menus": ["초밥", "연어초밥", "광어초밥", "모둠초밥"],
       "price_max": 20000,
       "price_min": null
     },
     "purpose": {
       "데이트": ["데이트", "연인과 함께"]
     },
     "semantic_query": "2만 원 이하 조용한 초밥집, 데이트용"
   }
   ```

   `filters.menus`가 빈 목록이면 메뉴 조건이 없고, `filters.price_max`·`filters.price_min`이 `null`이면 가격 조건이 없다. `purpose`는 `{방문 목적: [같은 뜻 표현...]}` 딕셔너리이고, 목적이 없으면 `{}`다. `semantic_query`는 현재 질문 원문과 같다. 위 메뉴·표현 값은 설명용 예시다.

2. **1차 필터링 (SQL)**: `filters`로 `naver.menus`를 조회해 메뉴·가격 조건에 맞는 매장 후보를 만든다.
3. **의미 검색 (YIJ-38, 검색)**: 후보 매장의 리뷰 임베딩(`text-embedding-3-small`, 리뷰 단위)을 대상으로 질문 원문으로 5건, `purpose` 표현으로 3건을 찾고, 한 매장에서 최대 2건까지 쓴다. [검색 파이프라인](../app/rag/search_pipeline.py)
4. **추천 생성 (YIJ-38)**: 검색된 매장과 리뷰(최대 8건), 후보 매장의 메뉴·가격을 LLM에 넘겨 질문에 가장 맞는 매장 하나를 고른다. LLM은 질문에 맞는 점을 두세 문장으로 쓰고, 근거가 된 리뷰 구절을 원문 그대로 옮긴다. 검색 모듈은 화면 형식을 맞추지 않고 아래 내부 결과만 돌려준다.

   ```json
   {
     "place_id": "100001",
     "reason": "조용해서 둘이 이야기하기 좋았다는 리뷰가 여러 건 있어요. 대표 메뉴인 모둠초밥이 17,000원이라 2만 원 안에서 먹을 수 있어요.",
     "evidence": [
       { "review_key": "example-review-04", "quote": "조용해서 둘이 이야기하기 좋았어요" },
       { "review_key": "example-review-11", "quote": "데이트하러 왔는데 분위기 차분하고 좋네요" }
     ]
   }
   ```

   추천을 보류하면 `null`을 돌려준다. 가격을 말하려면 LLM 입력에 메뉴·가격이 들어 있어야 하며, 리뷰만 보고 가격을 추정하지 않는다.

5. **공개 응답 조립 (검색 서비스, API·UI)**: 검색 모듈의 내부 결과를 받아 공개 응답을 만든다. [검색 서비스](../app/services/search_service.py)
   - 근거 리뷰 ID가 실제 검색 결과에 있는지, `quote`가 그 리뷰 원문에 글자 그대로 있는지(공백 무시)는 추천 생성 단계(`app/rag/recommender.py`)에서 확인하고, 맞지 않는 근거는 버린다. 근거가 하나도 남지 않으면 결과 없음으로 처리한다.
   - `review_key`로 `naver.reviews`를 조회해 `visit_date`를 붙인다.

   검색 모듈과 검색 서비스 사이의 내부 결과 형식은 `app/schemas/`에 Pydantic 모델로 정의해 두 담당이 같은 형식을 쓴다.

## 매장 대시보드 `GET /api/v1/places/{place_id}/dashboard`

경로의 `place_id`에는 검색 응답의 `results[]`에 담긴 `place_id`를 전달한다. 매장 정보와 미리 집계한 리뷰 분석을 조회한다. 매장이 있으면 분석 데이터가 일부 비어 있어도 `200 OK`로 응답한다. 등록된 매장을 찾을 수 없는 경우에는 `404`를 반환한다.

**현재 구현된 필드**: `place`(`place_id`, `name`, `category`), `one_liner`, `review_count`, `photo_ratio`, `reviews`, `word_cloud`, `sentiment`. 나머지 필드(`place.address`, `review_count_label`, `recent_change`, `trust`, `evidence_reviews`)는 **(미구현)**이며 지금 응답에는 키 자체가 없다. [대시보드 서비스](../app/services/dashboard_service.py) · [응답 모델](../app/schemas/dashboard.py)

### 화면별 응답 필드

필드 이름의 `[]`는 배열 원소 한 건을 가리킨다. `null` 허용 여부와 날짜·비율의 형식은 각 설명에 적었다.

| 화면에서 보여주는 것 | 필요한 필드 | 각 설명 |
| --- | --- | --- |
| 매장 기본 정보 | `place.place_id` | `string`. 검색 결과와 대시보드가 같은 매장을 가리키는지 확인하는 ID |
| 매장 기본 정보 | `place.name` | `string`. 화면 상단에 표시할 매장명 |
| 매장 기본 정보 | `place.category` | `string` 또는 `null`. 매장 업종 |
| 매장 기본 정보 | `place.address` | `string` 또는 `null`. 매장 도로명 주소 **(미구현)** |
| AI 한 줄 | `one_liner.text` | `string`. 미리 작성한 매장 소개 한 문장. 저장된 요약이 없으면 `one_liner`는 `null` |
| AI 한 줄 | `one_liner.evidence_review_keys` | `string[]`. 한 줄 요약을 뒷받침하는 리뷰 ID 목록 |
| 리뷰 요약 숫자 | `review_count` | 0 이상의 `integer` 또는 `null`. 수집한 리뷰 수 (`naver.restaurants.collected_review_count`, 최대 500) |
| 리뷰 요약 숫자 | `photo_ratio` | `0`~`1` 범위의 `number` 또는 `null`. 사진이 있는 리뷰 비율 (`naver.restaurants.photo_review_rate` ÷ 100). 화면에서는 신뢰도 카드의 사진 리뷰 값으로 쓴다 |
| 리뷰 요약 숫자 | `review_count_label` | **(미구현)** 선택 `string`. 수집 상한을 표기할 때 `500개 이상`처럼 표시한다. 필드가 없으면 화면에서 `review_count`를 표시한다 |
| 최근 달라진 점 | `recent_change.status` | `string`. 변화 감지(`detected`), 뚜렷한 변화 없음(`none`), 판단할 자료 부족(`insufficient_data`) |
| 최근 달라진 점 | `recent_change.headline`, `recent_change.detail` | 각각 `string` 또는 `null`. 변화 카드의 제목과 설명 |
| 최근 달라진 점 | `recent_change.comparison.topic`, `recent_change.comparison.polarity` | 각각 `string`. 비교하는 주제와 칭찬(`positive`)·불만(`negative`) 구분 |
| 최근 달라진 점 | `recent_change.comparison.older`, `recent_change.comparison.recent` | 각각 `object`. 기간 표시명 `period_label`은 `string`, 전체 리뷰 수 `review_count`와 주제 언급 수 `mention_count`는 `integer` |
| 최근 달라진 점 | `recent_change.evidence_review_keys` | `string[]`. 변화를 뒷받침하는 리뷰 ID 목록 |
| 리뷰에서 많이 말한 것 | `word_cloud[].word` | `string`. 워드클라우드에 표시할 단어 |
| 리뷰에서 많이 말한 것 | `word_cloud[].mention_count` | `integer`. 해당 단어를 언급한 리뷰 수. 글자 크기에 사용 |
| 리뷰에서 많이 말한 것 | `word_cloud[].positive_count`, `word_cloud[].negative_count` | 각각 `integer`. 단어별 칭찬·불만 건수. 글자 색과 단어를 눌렀을 때 표시할 숫자에 사용 |
| 리뷰에서 많이 말한 것 | `word_cloud[].positive_review_key`, `word_cloud[].negative_review_key` | 각각 `string` 또는 `null`. 단어별 대표 칭찬·불만 리뷰 ID |
| 감성 분석 | `sentiment.positive_count`, `sentiment.neutral_count`, `sentiment.negative_count` | 각각 `integer`. 본문이 있는 리뷰를 감성 모델로 분류한 건수 |
| 감성 분석 | `sentiment.model` | `string`. 분류에 쓴 감성 모델 이름 |
| 감성 분석 | `sentiment.praise[].keyword`, `sentiment.praise[].count` | 많이 칭찬한 것. `keyword`는 `string`, `count`는 `integer`로 언급 수. 최대 6건, `count` 내림차순 |
| 감성 분석 | `sentiment.complaints[].keyword`, `sentiment.complaints[].count` | 많이 아쉬워한 것. 형식은 `praise`와 같다 |
| 리뷰 믿어도 될까? | `trust.status` | `string`. 신뢰도 배지 상태. `normal`, `caution`, `insufficient_data` |
| 리뷰 믿어도 될까? | `trust.signals[].type` | `string`. 사진 리뷰 비율(`high_photo_ratio`), 날짜 몰림(`review_date_spike`), 이벤트·협찬(`review_event`) |
| 리뷰 믿어도 될까? | `trust.signals[].warning` | `boolean`. 해당 신호를 주의 항목으로 강조할지 나타냄 |
| 리뷰 믿어도 될까? | `trust.signals[].count`, `trust.signals[].ratio` | 건수 `count`는 `integer` 또는 `null`, 비율 `ratio`는 `0`~`1` 범위의 `number` 또는 `null` |
| 리뷰 믿어도 될까? | `trust.signals[].detail`, `trust.signals[].evidence_review_keys` | `detail`은 신호 설명 `string`, `evidence_review_keys`는 근거 리뷰 ID를 담은 `string[]` |
| 리뷰 믿어도 될까? | `trust.monthly_review_counts[]` | 월별 그래프의 각 원소는 `object`. `month`는 `YYYY-MM` 형식의 `string`, `count`는 `integer`, 몰림 여부 `warning`은 `boolean` |
| 근거 리뷰 팝업 | `evidence_reviews[].review_key` | `string`. 카드에서 인용한 ID와 팝업에 표시할 리뷰를 연결하는 값 |
| 근거 리뷰 팝업 | `evidence_reviews[].excerpt`, `evidence_reviews[].visit_date` | 원문 발췌 `excerpt`는 `string`, 방문 날짜 `visit_date`는 `YYYY-MM-DD` 형식의 `string` 또는 `null` |
| 근거 리뷰 팝업 | `evidence_reviews[].highlight` | `object` 또는 `null`. 발췌에서 강조할 시작 위치 `start`와 끝 위치 `end`는 각각 `integer` |
| 리뷰 N개 보기 | `reviews` | `object[]`. 본문 리뷰에서 유사한 내용을 걸러 고른 목록. 최대 20건 |
| 리뷰 N개 보기 | `reviews[].review_key`, `reviews[].text`, `reviews[].visit_date` | 리뷰 ID와 본문은 `string`, 방문 날짜는 `YYYY-MM-DD` 형식의 `string` 또는 `null` |

### 응답 예시

```json
{
  "place": {
    "place_id": "100001",
    "name": "예시 식당",
    "category": "초밥,롤",
    "address": "서울 서대문구 예시로 12"
  },
  "one_liner": {
    "text": "좌석 간격이 넉넉하고 조용했다는 이야기가 있어요.",
    "evidence_review_keys": ["example-review-04"]
  },
  "review_count": 24,
  "review_count_label": "24개",
  "recent_change": {
    "status": "none",
    "headline": "뚜렷하게 달라진 점은 없어요.",
    "detail": null,
    "comparison": null,
    "evidence_review_keys": []
  },
  "word_cloud": [
    {
      "word": "초밥",
      "mention_count": 10,
      "positive_count": 9,
      "negative_count": 1,
      "positive_review_key": "example-review-04",
      "negative_review_key": null
    }
  ],
  "sentiment": {
    "positive_count": 14,
    "neutral_count": 4,
    "negative_count": 2,
    "model": "example-sentiment-model",
    "praise": [
      { "keyword": "초밥", "count": 9 },
      { "keyword": "직원", "count": 5 }
    ],
    "complaints": [
      { "keyword": "웨이팅", "count": 2 }
    ]
  },
  "trust": {
    "status": "caution",
    "signals": [
      {
        "type": "high_photo_ratio",
        "warning": false,
        "count": 6,
        "ratio": 0.25,
        "detail": "사진 리뷰 비율은 보통 수준이에요.",
        "evidence_review_keys": []
      },
      {
        "type": "review_date_spike",
        "warning": true,
        "count": 14,
        "ratio": null,
        "detail": "2026년 11월에 리뷰가 평소보다 많이 몰렸어요.",
        "evidence_review_keys": ["example-review-03"]
      }
    ],
    "monthly_review_counts": [
      { "month": "2026-10", "count": 3, "warning": false },
      { "month": "2026-11", "count": 14, "warning": true }
    ]
  },
  "evidence_reviews": [
    {
      "review_key": "example-review-03",
      "excerpt": "좌석 간격이 넓고 조용했어요. 또 올게요!",
      "visit_date": "2026-11-28",
      "highlight": null
    }
  ],
  "reviews": [
    {
      "review_key": "example-review-04",
      "text": "좌석 간격이 넓고 조용했어요. 또 방문할게요!",
      "visit_date": "2026-11-29"
    },
    {
      "review_key": "example-review-01",
      "text": "혼자 가기 편하고 조용했어요.",
      "visit_date": "2026-11-25"
    }
  ]
}
```

### AI 한 줄 · 최근 달라진 점 · 워드클라우드

세 영역은 YIJ-41에서 만든다. 감성 분석(YIJ-39)·신뢰도(YIJ-40)와 공통 베이스 테이블을 함께 쓴다. [ERD 초안](erd.md)

- `one_liner`는 매장마다 LLM을 한 번 호출해 미리 만들어 `naver.restaurants.one_liner`(jsonb)에 저장한 소개 문장이다. 근거 구절이 리뷰 원문에 있는지 확인한 뒤 저장한다. 저장된 요약이 없으면 `null`이다. [생성 스크립트](../scripts/generate_restaurant_one_liners.py)
- `recent_change`는 월별 키워드 집계(`place_monthly_keywords`)에서 최근 기간과 이전 기간의 키워드별 칭찬·불만 비율을 비교한다. 화면은 두 기간의 `mention_count / review_count`로 기간별 비율을 그린다. 제목과 설명 문장만 LLM이 쓴다. 변화가 없거나 표본이 부족하면 `comparison`은 `null`이다.
- `word_cloud`는 `naver.review_sentiments`의 `keywords` 배열(리뷰별 명사 키워드, kiwipiepy 추출)을 매장 단위로 펼쳐 만든다. 분류가 끝난(`status = 'completed'`) 리뷰만 쓴다. `mention_count`는 그 단어가 들어간 리뷰 수, `positive_count`·`negative_count`는 그중 `Positive`·`Negative`로 분류된 리뷰 수다. `mention_count` 내림차순(같으면 단어순)으로 최대 30개를 반환한다. 대표 리뷰는 해당 감성 확률이 가장 높은 리뷰이고, 없으면 `null`이다. 키워드가 없으면 `[]`다. [키워드 집계](../app/services/dashboard/keywords.py)
- 세 영역에서 인용하는 리뷰 키도 같은 응답의 `evidence_reviews`에 연결한다.

### 감성 분석 (YIJ-39)

- 긍정·중립·부정 건수는 Hugging Face 감성 모델로 리뷰 단위로 분류한 결과다. 각 감성 비율의 분모는 세 건수의 합이다.
- 많이 칭찬한 것·아쉬워한 것은 워드클라우드와 같은 키워드 집계에서 `positive_count`·`negative_count`가 큰 순으로 각각 최대 6개를 고른다. 건수가 0인 키워드는 뺀다. 키워드별 근거 리뷰 ID는 첫 버전에서 내려주지 않는다.
- `sentiment.model`은 현재 `likeyellow/klue-review-star`다.
- 분류 결과가 없으면 `sentiment`는 `null`이고, 키워드가 없으면 `praise`·`complaints`는 `[]`다.

### 리뷰 믿어도 될까? (YIJ-40)

- `high_photo_ratio`: 사진 리뷰 수 ÷ 전체 리뷰 수. `ratio`에 비율을 담는다.
- `review_date_spike`: 월별 리뷰 수에서 평소(중앙값)보다 크게 몰린 달을 찾는다. 몰린 달은 `monthly_review_counts[].warning`을 `true`로 표시해 그래프에서 색을 바꾸고, `detail`에 몰린 연도와 월을 적는다. 기준은 중앙값 × 3을 넘는 달 중 많은 순 최대 3개로 정해졌고, 지금은 [월별 리뷰 날짜 몰림](#월별-리뷰-날짜-몰림-get-apianalyticsmonthly-review-spikesplace_id-임시) 별도 API로 제공한다.
- `review_event`: 결과값을 검토한 뒤 넣을지 정한다. 넣는 경우 정규식으로 "리뷰 이벤트", "체험단", "협찬", "@계정" 등이 들어간 리뷰를 세고, `evidence_review_keys`에 해당 리뷰를 담는다. 넣지 않으면 `signals`에서 빠진다.
- `trust.signals`는 계산한 신호만 담는다. 화면은 배열에 있는 신호만 그린다.
- `trust.monthly_review_counts`는 오래된 월부터 반환한다.
- 가게 이름·지역명 반복 비율, 구체적인 불만 리뷰, 평판이 나빠진 직후의 리뷰 변화는 YIJ-40의 추가 아이디어다. 도입이 정해지면 `signals[].type`에 새 값을 추가한다.

### 리뷰 근거 형식

`evidence_reviews`의 `review_key`는 같은 리뷰를 연결하는 식별자이고 `excerpt`는 화면에 표시할 원문 발췌다. 카드에서 인용하는 키(`trust.signals[].evidence_review_keys`)는 같은 응답의 `evidence_reviews`에 연결한다. `visit_date`는 `YYYY-MM-DD` 문자열 또는 `null`이다. `highlight`는 `excerpt`를 Unicode 코드 포인트 단위로 센 0부터 시작하는 구간이다. `start`를 포함하고 `end`를 제외한다. 하이라이트할 구간이 없으면 `highlight`는 `null`이다.

### 매장 리뷰 더 보기

`reviews`는 해당 매장의 본문 리뷰를 대상으로 한다. 방문일이 최근인 리뷰부터 비교해 동일하거나 유사한 내용은 대표 한 건만 남긴다. 최대 20건을 반환하고, 고를 수 있는 리뷰가 20건보다 적으면 있는 만큼, 없으면 `[]`를 반환한다. 기존 선택 함수의 기준을 사용한다. [리뷰 선택 함수](../app/analysis/review_diversity.py)

화면에서는 대시보드 하단의 **리뷰 N개 보기**를 눌러 목록을 펼치고 접을 수 있게 하는 구성을 제안한다. 카드에 달린 인용을 누를 때는 해당 리뷰 한 건과 인용 부분을 팝업으로 보여준다.

## 질문별 매장 카드 `POST /api/v1/places/{place_id}/query-insights`

질문에 따라 값이 달라지는 대시보드 카드 두 개를 반환한다(YIJ-41). 매장별로 미리 저장하는 대시보드 API와 분리해, 검색 결과와 대시보드가 먼저 뜨고 이 카드가 뒤이어 채워지게 한다. 별도 API로 두기로 정했다.

**현재 구현된 필드**: `mention`. `order_guide`는 **(미구현)**이며 지금 응답에는 키가 없다. [질문 카드 서비스](../app/services/query_insights_service.py)

### 요청

`query`는 검색에 쓴 질문 원문이다. 검색과 같이 앞뒤 공백을 제거한 뒤 5~200자를 허용한다. 서버는 질문 해석(YIJ-37)을 다시 실행해 `purpose`를 얻는다. 질문 해석은 사전 기반이라 다시 실행해도 비용이 거의 없다.

```json
{
  "query": "혼밥하기 좋은 2만원 이하 초밥집"
}
```

### 응답 `200 OK`

| 화면에서 보여주는 것 | 필요한 필드 | 각 설명 |
| --- | --- | --- |
| 질문 키워드 언급 수 | `mention` | `object` 또는 `null`. 질문에 목적어가 없어 `purpose`가 비어 있으면 `null`이고 화면은 이 숫자를 숨긴다 |
| 질문 키워드 언급 수 | `mention.keyword` | `string`. 질문 해석 `purpose`의 첫 번째 키(방문 목적). 목적이 둘 이상이어도 첫 번째 하나만 쓴다 |
| 질문 키워드 언급 수 | `mention.review_count` | `integer`. 이 매장 리뷰 중 `mention.keyword`의 같은 뜻 표현(`purpose[keyword]`) 중 하나라도 들어간 리뷰 수 |
| 이렇게 주문하세요 | `order_guide` | `object` 또는 `null`. 추천할 메뉴의 근거가 없으면 `null` **(미구현)** |
| 이렇게 주문하세요 | `order_guide.items[].menu`, `order_guide.items[].price` | 추천 메뉴 이름 `string`과 가격 `integer` 또는 `null`. `naver.menus`에 있는 메뉴만 쓴다. 2~3건 |
| 이렇게 주문하세요 | `order_guide.items[].why` | `string`. 질문에 비춰 이 메뉴를 고른 이유 한 문장 |
| 이렇게 주문하세요 | `order_guide.items[].evidence` | `object`. `review_key`, `quote`, `visit_date`. 형식은 검색 응답의 `evidence[]`와 같다 |
| 방문 팁 | `order_guide.tip` | `object` 또는 `null`. 팁 문장 `text`와 근거 `evidence`. 질문에 맞는 팁을 찾지 못하면 `null` |

```json
{
  "mention": {
    "keyword": "혼밥",
    "review_count": 8
  },
  "order_guide": {
    "items": [
      {
        "menu": "모둠초밥",
        "price": 17000,
        "why": "혼자 와서 여러 가지를 맛보기 좋다는 리뷰가 많아요.",
        "evidence": {
          "review_key": "example-review-21",
          "quote": "혼자 와서 모둠초밥 시켰는데 구성이 알차요",
          "visit_date": "2026-09-14"
        }
      }
    ],
    "tip": {
      "text": "점심시간 직후에 가면 웨이팅이 짧아요.",
      "evidence": {
        "review_key": "example-review-30",
        "quote": "1시 반쯤 가니까 바로 앉았어요",
        "visit_date": "2026-08-02"
      }
    }
  }
}
```

- `mention.review_count`는 리뷰 원문을 표현 문자열로 찾아(`ILIKE`) 센 값이라 검색 LLM의 판단과 다를 수 있다. LLM은 쓰지 않는다. 화면 문구는 "`혼밥` 언급 N건"처럼 건수 그대로 쓴다.
- `order_guide`는 질문, 매장 메뉴·가격, 관련 리뷰를 LLM에 넣어 만든다. 서버는 메뉴가 `naver.menus`에 있는지, `quote`가 리뷰 원문에 있는지 확인하고 맞지 않는 항목은 버린다. 항목이 하나도 남지 않으면 `order_guide`는 `null`이다.
- 오류 형식은 다른 API와 같다. 없는 매장은 `404`, 5자 미만이거나 200자를 넘는 질문은 `422`다.

## 월별 리뷰 날짜 몰림 `GET /api/analytics/monthly-review-spikes/{place_id}` (임시)

대시보드 **리뷰 믿어도 될까?**의 월별 그래프용 데이터다(YIJ-40). 지금은 별도 API로 제공하고, 이후 대시보드 `trust.monthly_review_counts`로 옮길 수 있다. [분석 코드](../app/analysis/monthly_review_spikes.py)

### 요청

| 위치 | 이름 | 설명 |
| --- | --- | --- |
| 경로 | `place_id` | 매장 ID |

### 응답 `200 OK`

| 필드 | 설명 |
| --- | --- |
| `restaurants[]` | 매장 하나만 담은 배열이다. 화면은 `restaurants[0]`을 사용한다 |
| `date_range.start_month`, `date_range.end_month` | 첫 리뷰 달과 마지막 리뷰 달, `YYYY-MM` |
| `median`, `threshold` | 월별 리뷰 수의 중앙값과 몰림 기준(중앙값 × 3) |
| `spike_months` | 기준을 넘은 달 중 리뷰가 많은 순 최대 3개 |
| `monthly_data[]` | 오래된 달부터 빈 달 없이 채운 월별 값. 리뷰가 없는 달은 `0` |
| `monthly_data[].review_count` | 막대 높이 |
| `monthly_data[].is_spike` | 몰린 달이면 `true`, 그래프에서 색을 바꾼다 |
| `monthly_data[].display_label` | 몰린 달만 `YYYY.MM` 라벨, 나머지는 `null` |

```json
{
  "aggregation_level": "per_restaurant",
  "restaurants": [
    {
      "place_id": "33525384",
      "restaurant_name": "부탄츄 신촌점",
      "date_range": { "start_month": "2022-08", "end_month": "2026-11" },
      "median": 7.0,
      "threshold": 21.0,
      "spike_months": ["2022-11", "2023-04", "2022-12"],
      "monthly_data": [
        { "month": "2022-10", "review_count": 20, "is_spike": false, "display_label": null },
        { "month": "2022-11", "review_count": 27, "is_spike": true, "display_label": "2022.11" }
      ]
    }
  ]
}
```

없는 매장이면 `404`를 반환한다.

대시보드 명세의 `trust.monthly_review_counts[]`와 필드 이름이 다르다(`count`↔`review_count`, `warning`↔`is_spike`). 대시보드로 옮길 때 이름을 맞춘다.

## 서버 준비 상태 `GET /health`

DB 연결, 검색용 임베딩 테이블, 임베딩 모델의 준비 상태를 확인한다. 현재는 DB 연결(`database`)만 검사하고, `embedding_table`·`embedding_model`은 **(미구현)**이다. 아래 검사가 모두 `true`면 `200 OK`와 `ready`를 반환한다. 하나라도 실패하면 같은 형식으로 `503`과 `not_ready`를 반환하고 실패 항목을 `false`로 표시한다.

```json
{
  "status": "ready",
  "checks": {
    "database": true,
    "embedding_table": true,
    "embedding_model": true
  }
}
```

## 오류 응답

검색과 대시보드의 오류는 같은 JSON 형식을 쓴다. **(미구현)** 현재는 FastAPI 기본 형식이다. `404`는 `{"detail": "매장을 찾지 못했어요."}`, `422`는 `{"detail": [검증 오류 목록]}`를 반환한다. 아래는 목표 형식이다. `error.code`는 프런트엔드에서 분기할 코드이고 `error.message`는 화면에 표시할 안내다. 오류를 조사할 때는 `X-Request-ID` 응답 헤더를 사용하고, 예외 세부 정보는 서버 로그에서 확인한다.

| HTTP 상태 | `error.code` | 상황 |
| --- | --- | --- |
| `422` | `invalid_request` | 필수 입력 누락, 잘못된 타입, 빈 질문 또는 길이 초과 |
| `404` | `place_not_found` | 요청한 `place_id`가 존재하지 않음 |
| `503` | `service_unavailable` | DB, 임베딩 모델, 추천 생성 LLM을 사용할 수 없음 |
| `504` | `search_timeout` | 검색 요청이 제한 시간 안에 끝나지 않음 |
| `500` | `internal_error` | 예기치 않은 서버 오류 |

```json
{
  "error": {
    "code": "invalid_request",
    "message": "검색어를 5~200자로 입력해 주세요."
  }
}
```

## 구현할 때 맞출 모듈 경계

FastAPI 라우터는 HTTP 입력을 검증하고 `app/schemas/`의 Pydantic 응답 모델을 연결한다. 검색 서비스는 질문 해석, SQL 필터, 의미 검색, 추천 생성을 차례로 호출해 공개 응답을 만든다. 대시보드 서비스는 `place_id`를 받아 Repository에서 집계 결과를 읽고 응답을 조립한다. 화면은 이 문서의 응답 필드를 사용한다. [검색 라우터](../app/api/search.py) · [매장 라우터](../app/api/places.py) · [내부 검색 모델](../app/rag/documents.py) · [대시보드 서비스](../app/services/dashboard_service.py) · [질문 카드 서비스](../app/services/query_insights_service.py)

통합할 때는 시연 질문 10개로 검색부터 대시보드까지 확인한다. API 테스트에는 추천 성공, 필터 결과 없음, 추천 보류, 유효하지 않은 질문, 없는 매장, 리뷰 분석이 비어 있는 매장을 포함한다. [검색 전처리](query-preprocessing.md) · [검색 전처리 검증](query-preprocessing-validation.md)

## 이번 명세에서 뺀 항목

이전 초안과 대시보드 목업에 있던 아래 항목은 이번 명세에서 뺐다.

- 매장 거리 (`place.distance_m`): 거리 데이터를 쓰지 않기로 했다(YIJ-37).
- 유사 리뷰 신호 (`similar_review_text`): YIJ-40의 신뢰도 신호에 없다. 다시 넣으려면 분석 담당과 먼저 정한다.

## 팀이 합의할 판단 기준

1. 검색 응답의 근거 리뷰 개수와, LLM이 추천을 보류하는 기준을 검색 담당과 합의한다.
2. 신뢰도 배지가 `caution`이 되는 조건, 이벤트·협찬 신호를 넣을지, 날짜 몰림 API를 대시보드 `trust`로 옮길지를 분석 담당과 합의한다. (날짜 몰림 기준은 중앙값 × 3, 최대 3개로 정해졌다.)
3. 최근 변화의 비교 기간과 최소 리뷰 수를 정한다.
4. ~~질문별 매장 카드를 별도 API로 둘지, 목적어가 둘 이상일 때 하나만 셀지~~ → 별도 API, `purpose` 첫 키 하나만 세기로 정했다.
5. 공통 베이스 테이블(`place_monthly_stats`, `place_monthly_keywords`)을 누가 만들지 감성 분석 담당과 정한다. 리뷰 키워드는 별도 `review_keywords` 테이블 대신 `naver.review_sentiments.keywords` 배열 컬럼에 저장했다.
