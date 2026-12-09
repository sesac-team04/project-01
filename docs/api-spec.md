# 신촌 한 끼 API 명세 초안

서대문캠퍼스 주변에서 식당을 찾는 사용자가 자연어로 검색하면, 첫 버전은 1위 매장 한 곳의 리뷰 분석 대시보드를 보여준다. 검색 응답에는 이번 질문에 맞는 조건별 판단과 근거가 들어가고, 대시보드 응답에는 매장별로 미리 분석한 정보와 유사한 내용을 걸러 고른 리뷰가 들어간다. 아래 응답 형식은 최종 화면 구성을 기준으로 한 팀 검토용 제안이다.

| 메서드 | 경로 | 용도 |
| --- | --- | --- |
| `POST` | `/api/v1/search` | 1위 매장, 질문 조건별 판단과 리뷰 근거, 주문·방문 팁을 반환 |
| `GET` | `/api/v1/places/{place_id}/dashboard` | 미리 분석한 매장 리포트와 화면에 펼쳐 볼 리뷰 최대 20건을 반환 |
| `GET` | `/health` | DB와 검색 모델이 요청을 처리할 준비가 됐는지 확인 |

요청 본문이 있는 경우 `Content-Type: application/json`을 사용한다. 모든 API 응답은 JSON이며 `X-Request-ID` 응답 헤더로 로그와 연결한다. `place_id`와 `review_key`는 문자열, 가격은 원 단위 정수, 거리는 서대문캠퍼스 기준 미터 단위 정수다. 아래 식당명과 값은 명세 설명용 예시다.

## 검색 `POST /api/v1/search`

### 요청

`query`는 필수 문자열이다. 앞뒤 공백을 제거한 뒤 1~200자를 허용한다.

```json
{
  "query": "혼밥하기 편하고 조용한 식당, 750m 이내"
}
```

### 추천 성공 `200 OK`

| 필드 | 타입 | 의미 |
| --- | --- | --- |
| `query` | 문자열 | 앞뒤 공백을 제거한 사용자의 질문 |
| `results` | 검색 결과 배열 | 첫 버전에서 최대 1건. 후보를 늘릴 때는 추천 순서대로 반환 |
| `no_result_reason` | 문자열 또는 `null` | 결과가 비었을 때의 사유 코드. 추천 성공 시 `null` |
| `message` | 문자열 또는 `null` | 결과가 비었을 때 화면에 표시할 안내. 추천 성공 시 `null` |

| 결과 한 건의 필드 | 타입 | 의미 |
| --- | --- | --- |
| `place` | 객체 | `place_id`, `name`, `category`, `address`, `distance_m`. 업종·주소·거리를 확인할 수 없으면 해당 값은 `null` |
| `focus` | 객체 또는 `null` | 질문의 핵심 표현 `label`과 매장 리뷰에서 해당 표현을 언급한 `review_count`. 집계할 수 없는 경우 건수는 `null` |
| `conditions` | 배열 | 조건별 `type`, `label`, `verdict`, `explanation`, `evidence`. `type`은 `distance`, `price`, `menu`, `other` 중 하나이고, `verdict`는 `yes`, `partly`, `no`, `unknown` 중 하나. 근거 항목은 `review_key`, `quote`, `stance`를 담고 `stance`는 `supports` 또는 `against` |
| `order_suggestions` | 배열 | 질문과 관련된 주문 제안. 각 항목은 `menu_name`, `price_krw`(정수 또는 `null`), `reason`, `evidence_review_keys` |
| `visit_tip` | 객체 또는 `null` | 질문과 관련된 방문 팁 `text`와 `evidence_review_keys` |
| `evidence_reviews` | 배열 | 이 질문에 대한 판단과 팁에서 참조한 리뷰 발췌 |
| `matched_menu` | 객체 또는 `null` | 보조 항목. 질문에서 지정한 메뉴의 `name`과 확인된 `price_krw`를 담고, 가격 미확인 시 `price_krw`는 `null` |

`focus.review_count`는 반환한 근거 리뷰 개수와 별도로 집계한다. 주문 제안이 없으면 `order_suggestions`는 `[]`, 방문 팁이 없으면 `visit_tip`은 `null`이다. 주문·방문 제안의 리뷰 키는 이 검색 결과의 `evidence_reviews`에 연결한다.

```json
{
  "query": "혼밥하기 편하고 조용한 식당, 750m 이내",
  "results": [
    {
      "place": {
        "place_id": "100001",
        "name": "예시 식당",
        "category": "한식",
        "address": "서울 서대문구 예시로 12",
        "distance_m": 420
      },
      "focus": { "label": "조용함", "review_count": 6 },
      "conditions": [
        {
          "type": "other",
          "label": "혼자 식사하기 편한 곳",
          "verdict": "yes",
          "explanation": "혼자 방문하기 편했다는 리뷰가 있어요.",
          "evidence": [
            { "review_key": "example-review-01", "quote": "혼자 가기 편하고", "stance": "supports" }
          ]
        },
        {
          "type": "other",
          "label": "조용한 분위기",
          "verdict": "yes",
          "explanation": "매장이 조용했다는 리뷰가 있어요.",
          "evidence": [
            { "review_key": "example-review-01", "quote": "조용했어요", "stance": "supports" }
          ]
        },
        {
          "type": "distance",
          "label": "750m 이내",
          "verdict": "yes",
          "explanation": "서대문캠퍼스 기준 420m예요.",
          "evidence": []
        }
      ],
      "order_suggestions": [],
      "visit_tip": null,
      "evidence_reviews": [
        {
          "review_key": "example-review-01",
          "excerpt": "혼자 가기 편하고 조용했어요.",
          "visit_date": "2026-11-25",
          "highlight": { "start": 0, "end": 15 }
        }
      ],
      "matched_menu": null
    }
  ],
  "no_result_reason": null,
  "message": null
}
```

가격·거리처럼 명시된 수치 조건은 순위를 매기기 전에 적용한다. 메뉴가 지정된 가격 조건은 해당 메뉴의 확인된 가격으로 판단한다. `미만`은 경계값을 제외하고 `이내`와 `이하`는 포함한다. 시설이나 방문 경험을 명시적으로 요청했다면 관련 리뷰가 실제로 그 조건을 뒷받침하는지 확인한다. 검색 결과의 `evidence_reviews` 배열은 정형 데이터만으로 판단할 수 있는 질문에서 비어 있을 수 있다.

### 추천 결과 없음 `200 OK`

| `no_result_reason` | 의미 |
| --- | --- |
| `no_match` | 확인 가능한 데이터에서 조건에 맞는 매장을 찾지 못함 |
| `insufficient_evidence` | 후보는 있으나 명시한 조건의 충족을 확인할 근거가 부족함 |
| `unsupported_conditions` | 현재 지원 범위에서 질문의 조건을 적용할 수 없음. 예를 들어 별도 출발점에서의 이동 거리 요청 |

```json
{
  "query": "룸이 있는 곳",
  "results": [],
  "no_result_reason": "insufficient_evidence",
  "message": "룸이 있는지 확인할 수 있는 리뷰를 찾지 못했어요."
}
```

### 리뷰 근거 형식

검색과 대시보드는 공통 `ReviewEvidence` 형식을 사용한다. `review_key`는 동일 리뷰를 연결하는 식별자이고 `excerpt`는 화면에 표시할 원문 발췌다. `visit_date`는 `YYYY-MM-DD` 문자열 또는 `null`이다. `highlight`는 `excerpt`를 Unicode 코드 포인트 단위로 센 0부터 시작하는 구간으로, `start`를 포함하고 `end`를 제외한다. 하이라이트할 구간이 없으면 `highlight`는 `null`이다.

## 매장 대시보드 `GET /api/v1/places/{place_id}/dashboard`

경로의 `place_id`에는 검색 결과의 `place.place_id`를 전달한다. 매장 정보와 미리 집계한 리뷰 분석을 조회한다. 화면에서는 검색 응답의 질문별 근거 리뷰와 이 응답의 매장 분석을 함께 보여준다. 매장이 있으면 분석 데이터가 일부 비어 있어도 `200 OK`로 응답한다. 등록된 매장을 찾을 수 없는 경우에는 `404`와 `place_not_found`를 반환한다.

| 필드 | 타입 | 의미 |
| --- | --- | --- |
| `place` | 객체 | 검색과 같은 매장 기본 정보 |
| `one_liner` | 객체 또는 `null` | 미리 작성한 매장 요약 `text`와 `evidence_review_keys` |
| `review_count` | 0 이상의 정수 | 해당 매장에 대해 수집한 리뷰 수 |
| `photo_ratio` | 실수 또는 `null` | 수집 리뷰 중 사진 첨부 리뷰 비율. 값이 있으면 0~1 |
| `recent_change` | 객체 | 최근 달라진 점. `status`는 `detected`, `none`, `insufficient_data` 중 하나. `headline`, `detail`, `comparison`, `evidence_review_keys`를 반환 |
| `word_cloud` | 배열 | `word`, `mention_count`, `positive_count`, `negative_count`, `positive_review_key`, `negative_review_key`. 근거 키는 없으면 `null` |
| `sentiment` | 객체 또는 `null` | 본문이 있는 리뷰의 `positive_count`, `neutral_count`, `negative_count`와 `praise`, `complaints`. 두 목록의 각 항목은 주제 `label`과 `count` |
| `trust` | 객체 | 신뢰도 신호의 상태와 검토 근거. `status`는 `normal`, `caution`, `insufficient_data` 중 하나 |
| `evidence_reviews` | 배열 | 매장 요약·변화·키워드·신뢰도에서 인용한 리뷰 발췌 |
| `reviews` | 배열 | 이 매장의 본문 리뷰에서 유사한 내용을 걸러 고른 최대 20건. 각 항목은 `review_key`, `text`, `visit_date` |

```json
{
  "place": {
    "place_id": "100001",
    "name": "예시 식당",
    "category": "한식",
    "address": "서울 서대문구 예시로 12",
    "distance_m": 420
  },
  "one_liner": {
    "text": "좌석 간격이 넉넉하고 조용했다는 이야기가 있어요.",
    "evidence_review_keys": ["example-review-04"]
  },
  "review_count": 24,
  "photo_ratio": 0.25,
  "recent_change": {
    "status": "none",
    "headline": "뚜렷하게 달라진 점은 없어요.",
    "detail": null,
    "comparison": null,
    "evidence_review_keys": []
  },
  "word_cloud": [
    {
      "word": "조용함",
      "mention_count": 6,
      "positive_count": 5,
      "negative_count": 1,
      "positive_review_key": "example-review-04",
      "negative_review_key": null
    }
  ],
  "sentiment": {
    "positive_count": 14,
    "neutral_count": 4,
    "negative_count": 2,
    "praise": [{ "label": "조용한 분위기", "count": 5 }],
    "complaints": [{ "label": "점심시간 대기", "count": 2 }]
  },
  "trust": {
    "status": "caution",
    "signals": [
      {
        "type": "similar_review_text",
        "warning": true,
        "count": 2,
        "ratio": null,
        "detail": "표현이 거의 같은 리뷰가 있어요.",
        "evidence_review_keys": ["example-review-03", "example-review-04"]
      }
    ],
    "monthly_review_counts": [
      { "month": "2026-10", "count": 10, "warning": false },
      { "month": "2026-11", "count": 14, "warning": false }
    ]
  },
  "evidence_reviews": [
    {
      "review_key": "example-review-03",
      "excerpt": "좌석 간격이 넓고 조용했어요. 또 올게요!",
      "visit_date": "2026-11-28",
      "highlight": null
    },
    {
      "review_key": "example-review-04",
      "excerpt": "좌석 간격이 넓고 조용했어요. 또 방문할게요!",
      "visit_date": "2026-11-29",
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

- `recent_change.comparison`은 변화가 감지됐을 때 `topic`, `polarity`(`positive` 또는 `negative`), 비교 기간 `older`와 `recent`를 담는다. 각 기간에는 `period_label`, `review_count`, `mention_count`가 들어간다. 화면은 `mention_count / review_count`로 기간별 비율을 그린다. 변화가 없거나 표본이 부족하면 `comparison`은 `null`이다.
- `sentiment`는 본문을 분류한 결과가 있을 때 제공한다. 각 감성 비율의 분모는 긍정·중립·부정 건수 합이다. 집계값이 없으면 `sentiment`는 `null`, 키워드가 없으면 `word_cloud`는 `[]`다.
- `trust.signals[].type`은 `review_event`, `high_photo_ratio`, `review_date_spike`, `similar_review_text`를 사용한다. 신호는 `warning`, `count`, `ratio`, `detail`, `evidence_review_keys`를 담는다. 해당 신호에 건수나 비율을 적용하기 어려운 경우 필드 값은 `null`이다. `trust.monthly_review_counts`는 월별 `month`(`YYYY-MM`), `count`, 날짜 몰림 여부 `warning`을 담고 오래된 월부터 반환한다.
- 리뷰 인용에 쓰는 키는 같은 API 응답의 `evidence_reviews`에 연결한다. 신뢰도 분석에서 유사 리뷰를 함께 인용할 수 있다.

### 매장 리뷰 더 보기

`reviews`는 해당 매장의 본문 리뷰를 대상으로 한다. 방문일이 최근인 리뷰부터 비교해 동일하거나 유사한 내용은 대표 한 건만 남긴다. 최대 20건을 반환하고, 고를 수 있는 리뷰가 20건보다 적으면 있는 만큼, 없으면 `[]`를 반환한다. `visit_date`는 `YYYY-MM-DD` 문자열 또는 `null`이다. 기존 선택 함수의 기준을 사용한다. [리뷰 선택 함수](../app/analysis/review_diversity.py)

화면에서는 대시보드 하단의 **리뷰 N개 보기**를 눌러 목록을 펼치고 접을 수 있게 하는 구성을 제안한다. 카드에 달린 인용을 누를 때는 해당 리뷰 한 건과 인용 부분을 팝업으로 보여준다. 리뷰 목록을 펼칠 때는 대시보드 응답에 담긴 `reviews`를 사용한다.

## 서버 준비 상태 `GET /health`

DB 연결, 검색용 임베딩 테이블, 임베딩 모델과 재정렬 모델의 준비 상태를 확인한다. 아래 검사가 모두 `true`면 `200 OK`와 `ready`를 반환한다. 서비스에 필요한 검사 하나라도 실패하면 같은 형식으로 `503`과 `not_ready`를 반환하고 실패 항목을 `false`로 표시한다.

```json
{
  "status": "ready",
  "checks": {
    "database": true,
    "embedding_table": true,
    "embedding_model": true,
    "reranker": true
  }
}
```

## 오류 응답

검색과 대시보드의 오류는 같은 JSON 형식을 쓴다. `error.code`는 프런트엔드에서 분기할 코드이고 `error.message`는 화면에 표시할 안내다. 오류를 조사할 때는 `X-Request-ID` 응답 헤더를 사용하고, 예외 세부 정보는 서버 로그에서 확인한다.

| HTTP 상태 | `error.code` | 상황 |
| --- | --- | --- |
| `422` | `invalid_request` | 필수 입력 누락, 잘못된 타입, 빈 질문 또는 길이 초과 |
| `404` | `place_not_found` | 요청한 `place_id`가 존재하지 않음 |
| `503` | `service_unavailable` | DB나 검색에 필요한 모델과 연동 서비스를 사용할 수 없음 |
| `504` | `search_timeout` | 검색 요청이 제한 시간 안에 끝나지 않음 |
| `500` | `internal_error` | 예기치 않은 서버 오류 |

```json
{
  "error": {
    "code": "invalid_request",
    "message": "검색어를 1~200자로 입력해 주세요."
  }
}
```

## 구현할 때 맞출 모듈 경계

FastAPI 라우터는 HTTP 입력을 검증하고 `app/schemas/`의 Pydantic 응답 모델을 연결한다. 검색 서비스는 현재 검색 파이프라인의 `HybridSearchCandidate`와 조건 검사 결과를 받아 공개 응답으로 변환한다. 대시보드 서비스는 `place_id`를 받아 Repository에서 집계 결과를 읽고 응답을 조립한다. 화면은 이 문서의 응답 필드를 사용한다. [검색 라우터](../app/api/search.py) · [내부 검색 모델](../app/rag/documents.py) · [대시보드 서비스](../app/services/dashboard_service.py)

통합할 때는 시연 질문 10개로 검색부터 대시보드까지 확인한다. API 테스트에는 메뉴 가격·거리 경계, 근거 부족, 유효하지 않은 질문, 없는 매장, 리뷰 분석이 비어 있는 매장을 포함한다. [검색 전처리 검증](query-preprocessing-validation.md)

### 입력 전처리와 검색 연동

화면은 자연어 검색어를 `query`로 전달한다. 전처리와 검색 사이의 내부 입력은 질문 원문과 거리·가격·메뉴·기타 요구사항을 기준으로 논의한다. 기타 요구사항의 혼밥과 분위기처럼 각각 근거가 필요한 조건은 개별 항목으로 전달하고, 화면 응답에도 조건마다 판단과 근거를 돌려준다. [검색 전처리](query-preprocessing.md)

거리·가격은 원문 표현과 확인된 수치 범위를 함께 다룬다. 예를 들어 `750m 이내`와 `가까운 곳`을 구분할 수 있어야 한다. 수치 없는 표현을 어떤 기본값으로 해석할지, 각 조건의 필수·선호 구분을 전처리가 전달할지는 팀이 합의한다.

## 팀이 합의할 판단 기준

1. 조건별 판단 결과를 `yes`, `partly`, `no`, `unknown`으로 나누는 기준을 검색 담당과 합의한다.
2. 최근 변화의 비교 기간과 최소 리뷰 수, 신뢰도 배지가 켜지는 기준을 분석 담당과 합의한다.
