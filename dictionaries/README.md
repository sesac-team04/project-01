# dictionaries

질문 전처리와 감성 분석에 쓰는 JSON 사전입니다.

- [메뉴 별칭](menu_aliases.json)은 배포 메뉴의 등록명에 같은 메뉴를 가리키는 다른 표기를 연결합니다. 예를 들어 `돈가스`와 `돈까스`는 같은 조건으로 검색할 수 있습니다.
- [메뉴군](menu_groups.json)은 사용자가 상위 메뉴를 말했을 때 검색할 하위 메뉴를 지정합니다. `초밥`은 `연어초밥`을 포함합니다. `연어초밥` 요청에는 같은 그룹의 `광어초밥`을 추가하지 않습니다.
- [검색 확장어](query_expansion.json)는 방문 목적과 분위기에 관련된 표현을 추가합니다. `direct_purpose_terms`의 표현은 질문에 나타날 때만 사용합니다. 시설 요청은 전처리의 시설 판정 규칙을 따르며 리뷰 근거가 필요합니다.

`app.rag.query.load_query_dictionaries()`로 불러온 값을 `preprocess_query()`, `build_search_query()`, `search_csv_with_report()`에 전달할 수 있습니다. 메뉴군을 쓰는 호출에는 현재 매장에서 제공하는 등록 메뉴 목록을 함께 전달합니다.

사전을 불러올 때 메뉴 목록을 넘기면 `참치 김밥`과 `참치김밥`처럼 띄어쓰기만 다르고 실제 목록에 모두 있는 한글 이름도 연결합니다. 재료, 메뉴 크기, 세트 구성이 다르면 별도로 유지합니다. `어묵탕/오뎅탕`처럼 띄어쓰기 이외의 표기 차이는 JSON에서 검수한 항목을 사용합니다.

```python
from app.rag.query import load_query_dictionaries, preprocess_query

query = preprocess_query(
    "기념일에 조용한 분위기의 식당",
    **load_query_dictionaries(),
)
```

매장 CSV를 갱신하면 별칭의 등록명과 메뉴군의 하위 메뉴가 새 파일에 남아 있는지 점검합니다. 메뉴군은 현재 검수한 범위로 구성되어 있습니다. 실제 검색에 기본으로 적용하기 전에 후보 누락과 상위 리뷰 품질을 확인합니다. [검증 기록](../docs/query-preprocessing-validation.md)
