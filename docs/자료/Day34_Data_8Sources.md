# AI Agent 팀 프로젝트 · 데이터 수집 플랫폼 안내

> Day34 / 2026.12.03 수강생 참고자료  
> 목적: 1차 팀 프로젝트의 주제에 맞는 데이터 후보를 빠르게 확보하는 것. 상세한 수집 자동화·ETL·Crawling·Labeling 실습은 2학기에서 다룹니다.

## 1. 어디부터 찾아야 할까?

| 필요한 데이터 | 우선 탐색할 곳 | 사용 목적 |
|---|---|---|
| 한국어 문서·이미지·음성 | AI Hub, Hugging Face | AI 모델 학습/평가, RAG 후보 |
| CSV·정형·시계열 | 공공데이터포털, KOSIS, UCI, Kaggle | SQL Tool, 분석, 예측 |
| 금융·기업 공시 | OpenDART, ECOS, KOSIS | 금융 분석·재무제표·공시 RAG |
| 논문·공식 지식 문서 | Europe PMC, Zenodo, 공식 기관 홈페이지 | RAG Corpus, 출처·Metadata |
| 산업 검사 이미지 | MVTec AD, COCO, AI Hub | Vision 모델 평가·추론 Tool |
| 의료 연구 데이터 | PhysioNet, AI Hub | 이용이 허용된 교육용 연구·모델 평가 |
| 실제 업무 이력 확보가 어려움 | 직접 제작한 Synthetic Data | 접수 상태, 정비 이력, 재고, 보고서 목록 등 SQL Tool |

RAG Corpus, 업무 조회용 데이터, 모델 학습 데이터, 평가용 데이터는 서로 역할이 다릅니다. 자체 모델 학습을 하지 않는 Agent도 RAG Corpus와 실제 업무 Tool 데이터, 검증용 사례는 필요할 수 있습니다.

## 2. 범용 AI·ML Dataset 플랫폼

| 플랫폼 (공식 링크) | 주요 데이터·용도 | 이용 전 확인 |
|---|---|---|
| [AI Hub](https://www.aihub.or.kr/) | 한국어, Vision, 음성, 제조, 헬스케어, 금융 등 국내 AI 데이터 | 데이터별 다운로드 신청·승인 및 이용정책, 압축 용량 |
| [Kaggle Datasets](https://www.kaggle.com/datasets) | CSV, 이미지, NLP, 시계열; Notebook 참고 | [Dataset 이용 안내](https://www.kaggle.com/docs/datasets), 개별 License·원 출처, 계정·다운로드 조건 |
| [Hugging Face Datasets](https://huggingface.co/datasets) | 텍스트, LLM, 멀티모달, Benchmark | [Dataset Card](https://huggingface.co/docs/hub/en/datasets-cards), License·Language·Split·Gated access |
| [UCI Machine Learning Repository](https://archive.ics.uci.edu/) | 분류·회귀·군집화 등 ML 연구용 Dataset | Feature/Target 정의, 단위, 결측, License 및 인용 |
| [Google Dataset Search](https://datasetsearch.research.google.com/) | 여러 기관의 Dataset 검색 | 검색엔진이므로 원본 제공처에서 이용 권한·실제 파일 확인 |
| [Registry of Open Data on AWS](https://registry.opendata.aws/) | 대용량 공개 데이터, 위성영상·기후·연구 데이터 등 | 저장소별 접근 방식, License, 다운로드·처리 자원 및 비용 |

## 3. 국내 공공·업무·금융 데이터

| 플랫폼 (공식 링크) | 주요 데이터·용도 | 이용 전 확인 |
|---|---|---|
| [공공데이터포털](https://www.data.go.kr/) | 공공기관 CSV·Excel 등 파일 및 Open API | 이용허락범위, 갱신일, 제공기관, API Key·호출 한도 |
| [서울 열린데이터광장](https://data.seoul.go.kr/) | 서울 교통·환경·상권·인구 등 | 지역 범위·기준일, 파일/API 조건 |
| [KOSIS 국가통계포털](https://kosis.kr/) | 인구·경제·사회·산업 통계 | 통계표 코드, 기준시점, 단위, 잠정/확정 여부 |
| [OpenDART](https://opendart.fss.or.kr/) | 기업 공시 원문 및 재무정보 | [API 소개](https://opendart.fss.or.kr/intro/main.do), API Key, 기업 고유번호, 회계기간·연결/별도·금액 단위 |
| [한국은행 ECOS Open API](https://ecos.bok.or.kr/api/) | 경제·금융 통계 및 시계열 | 인증키, 통계코드, 주기, 단위, 제공조건 |
| [국가법령정보 공동활용](https://open.law.go.kr/LSO/main.do) | 법령·행정규칙·관련 정보 API | 활용 신청 및 승인, 시행일·개정 이력; 법률 판단은 별도 전문 검토 |

## 4. 연구·문서·Vision·의료 데이터

| 플랫폼 (공식 링크) | 주요 데이터·용도 | 이용 전 확인 |
|---|---|---|
| [Europe PMC](https://europepmc.org/) | 연구 논문 Metadata, 재사용이 허용된 Open Access 원문 | [개발자 안내](https://dev.europepmc.org/developers), 개별 논문 License. 열람 가능 ≠ 원문 일괄 수집·재배포 가능 |
| [Zenodo](https://zenodo.org/) | 연구 Dataset, 코드, 논문 및 보충자료 | DOI·버전·파일별 License·연구 맥락 |
| [COCO](https://cocodataset.org/) | 객체 검출·분할·Captioning Benchmark | 이미지별 이용조건 및 Annotation 이용조건, 분할·라벨 형식 |
| [MVTec AD](https://www.mvtec.com/research-teaching/datasets/mvtec-ad) | 산업 이미지 이상탐지 Benchmark | CC BY-NC-SA 4.0, 비상업적 이용 및 출처·동일조건; 별도 상업적 사용 금지 |
| [PhysioNet](https://physionet.org/about/database/) | 생체신호·의료 연구 데이터 | Open/Restricted/Credentialed 등의 접근 정책, 이용약정·자격·승인. 민감 데이터 및 외부 LLM 전송 금지 여부 확인 |

공식 기관 홈페이지의 보고서·정책·매뉴얼도 유용합니다. 검색 결과의 제목과 URL만으로 사용 허락을 추정하지 말고 각 문서의 저작권·이용조건을 확인합니다.

## 5. 프로젝트 주제별 탐색 사례

| 주제 | 검색어 예시 | 초기 MVP용 데이터 조합 |
|---|---|---|
| 보고서/업무지원 Agent | `공공기관 사업보고서 PDF`, `업무 매뉴얼` | 이용 가능한 문서 + 가상 보고서 등록/상태 DB + 평가 질문 |
| 고객 상담 Agent | `공개 FAQ`, `교환 정책` | 허용 FAQ + 직접 작성한 가상 접수 이력 |
| 금융 분석 Agent | `재무제표`, `금리 월별 통계` | OpenDART/ECOS의 선택한 기간·기업 자료 + 관련 공시 문서 |
| 설비 유지보수 Agent | `predictive maintenance dataset`, `equipment manual` | [AI4I 2020 (UCI)](https://archive.ics.uci.edu/dataset/601/ai4i%2B2020%2Bpredictive%2Bmaintenance%2Bdataset) + 허용 매뉴얼 + 가상 정비 이력 |
| 제조 Vision Agent | `industrial anomaly detection dataset` | MVTec AD 등 이용 가능한 이미지·Annotation + 가상 검사 이력 + 지침 |
| 논문 검색 Agent | 관심 분야 키워드 + `open access` | 재사용 허용 논문 + DOI·제목·발행일 + 평가 질문 |
| 공공정책 Agent | `지원사업 공고`, `시행일`, `공공데이터` | 공식 안내문 + 구조화된 사업 목록 + 최신성 확인 사례 |
| 의료 영상/신호 분석 보조 Agent | `medical imaging dataset`, `ECG dataset` | 승인·이용조건이 확보된 연구용 자료 또는 가상 데이터. 실제 진단·치료 판단은 범위에서 제외 |

AI4I 2020은 산업 상황을 모사한 10,000건의 **합성 데이터**(CC BY 4.0)입니다. 실제 공장 측정값이나 검증된 미래 고장 시계열로 간주하지 않습니다. 온도 단위(K), Target 및 고장 유형 Label을 확인하고 분류 또는 수치 분석 등 데이터에 맞는 과제를 선택합니다. [공식 Dataset 및 변수 설명](https://archive-beta.ics.uci.edu/dataset/601/ai4i%2B2020%2Bpredictive%2Bmaintenance%2Bdataset)

## 6. 착수 전 데이터 확인 Checklist

- [ ] 대상 사용자·업무·필요한 입력/출력을 정의했다.
- [ ] 데이터 후보의 실제 원본 URL, License, 제공기관을 확인했다.
- [ ] 다운로드 또는 API 조회가 가능한지 확인하고 소량 샘플을 열어봤다.
- [ ] 필수 필드·ID·Label·단위·기준일과 누락·중복을 확인했다.
- [ ] 개인정보·민감정보·저작권·외부 API 전송 조건을 확인했다.
- [ ] 데이터가 부족하거나 승인되지 않을 때 사용할 대체 후보가 있다.
- [ ] 평가 질문/정답·근거·기대 Tool을 정의할 수 있다.
- [ ] 원본과 정제본을 구분하고 버전·수집일·정제 규칙을 기록할 계획이다.

### 팀별 데이터 후보 기록 양식

| 데이터명 / 원본 URL | 목적(RAG/SQL/학습/평가) | 권한·License | 형식·샘플 확인 | 담당·대체 후보 |
|---|---|---|---|---|
| | | | | |
| | | | | |

## 7. 유의사항

- 10일 프로젝트에서는 다운로드나 승인이 불확실한 대용량 데이터보다 사용할 수 있는 작은 샘플을 먼저 확보합니다.
- 공개 여부와 이용 허락은 별개입니다. 사이트 약관, API 제한, 저작권 및 개인정보 처리 조건을 지킵니다. 접근 제한이나 인증을 우회하지 않습니다.
- 실제 고객·환자·회사 기밀 데이터 대신 승인된 자료 또는 명확히 표시한 가상 데이터를 사용합니다. Synthetic Data는 실제 업무 성능이나 임상 성능의 증거가 아닙니다.
- API Key, `.env`, 민감 원문, 대용량 모델/데이터를 무단으로 Git에 올리거나 외부 AI Tool에 전달하지 않습니다.
- 독립 평가용 질문·정답을 개발용 설정 조정에 반복 사용하지 않습니다. 평가 문서의 근거를 RAG Corpus에서 검색하는 것은 정상적인 동작입니다.

**확인 기준일: 2026-12-01.** 위 링크는 공식 플랫폼 및 안내 페이지 중심으로 정리했습니다. 개별 Dataset의 접근 권한, 회원가입, 비용, API Key 승인, 실제 다운로드 및 이용 가능성은 팀별로 다시 확인해야 합니다. 모든 파일을 내려받거나 API를 호출하여 테스트한 것은 아닙니다.
