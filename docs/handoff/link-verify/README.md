# C003 제품-균주 연결 검증과 KB 발행 점검 (2026-12-17)

명령: `uv run --env-file .env python -m probiofit_backend.link_verify [--apply]` (규칙 `link_rules.py`).
이 폴더의 `summary.json`·`groups.csv`·`review.csv`는 12-17 `--apply` 실행 결과다. 그때 pending이던
연결 36,978건 전부가 대상이다. 다시 실행하면 남은 pending만 보고 이 파일들을 덮어쓴다.

- `groups.csv`: 출처 × 균주 × 판정 × 규칙 × 근거 문자열 묶음, 건수, 예시 신고번호 3개
- `review.csv`: 사람이 판정할 27건(pending 유지)
- 연결마다 판정 규칙은 DB `product_strain_link.reviewer`에 `agent:link_verify/<규칙>`으로 남는다.
  `reviewed_at`도 함께 기록한다.
- code-reviewer 지적(괄호 안 표지, 299v·BORI 같은 표지, trgm 원문 사라짐, 대문자 SUBSP)을 반영한 뒤
  이번 실행분을 pending으로 되돌리고 다시 판정했다. 위 파일은 재판정 결과다.

## 판정 규칙

원재료 원문(`raw_material_text`)에서 근거 문자열이 든 원재료 항목을 다시 읽는다. 항목은 괄호 밖
쉼표 사이 구간이다. 괄호가 닫히지 않아 200자를 넘으면 쉼표 사이로 줄인다.

| 출처 | 승인 | 거절 | 사람 확인 |
|---|---|---|---|
| L1 `C003_token` | 정확 토큰이 다시 잡히고 항목의 개별인정 번호가 이 균주 번호이거나 번호가 없음 | 토큰이 원문에서 사라짐 | 다른 인정번호, 발효물·사균 문맥 |
| L2 `C003_species` | 종 일치가 다시 잡힘. 고시형은 균주가 정해지지 않은 원료라 "같은 종, 균주 미확인"이 맞다 | 그 종이 다른 인정 원료 항목에만 있음, 같은 종 다른 균주의 L1이 있는 제품 | 이 균주 인정번호 항목(수작업 L1 후보) |
| `trgm_candidate` | 속·종소명·아종이 이 균주와 같고 균주 표지가 없음(함량·"생균으로"는 표지가 아님) | 다른 속·종·아종, 아종 미기재(KB 균주가 아종일 때), 다른 균주 표지, 다른 인정 원료, 발효물·사균·배양액, 같은 종 L1이 있는 제품 | 오타("PLANTRUM", "Bifidobacterrium"), 해석 불가 |

승인하면 `publishable = true`로 둔다. 표시 조건은 approved이면서 publishable인 L1·L2이다
(`products.link_displayable`). 이 조건을 켜는 코드가 지금까지 없었다. 거절은 `rejected`로 남긴다.
그래서 l1_link·l2_link·trgm_candidates를 다시 돌려도 같은 쌍이 새로 생기지 않는다.

## 집계

| 출처 | 대상 | 승인 | 거절 | 사람 확인 |
|---|---:|---:|---:|---:|
| L1 C003_token | 289 | 289 (모두 이 균주 인정번호와 일치) | 0 | 0 |
| L2 C003_species | 30,132 | 30,132 | 0 | 0 |
| trgm_candidate | 6,557 | 295 | 6,235 | 27 |
| 합계 | 36,978 | 30,716 | 6,235 | 27 |

trgm 거절 규칙별 건수: 다른 종 3,398(casei↔paracasei, animalis·longum·breve↔bifidum 등),
같은 종 L1 제품 1,155, 아종 미기재 1,133(Lactococcus lactis → CAB701 subsp. lactis,
L. paracasei → ABF21013 subsp. paracasei), 다른 인정 원료 226, 비생균 202, 다른 아종 105
(delbrueckii subsp. bulgaricus 등), 다른 균주 표지 15(괄호 안·숫자 없는 표지 포함), 다른 속 1.

승인 연결이 하나라도 있는 제품은 4,055건이다. L1이 있는 제품은 242건이다. L2가 많은 이유는
설계 그대로다. 고시형 plantarum 제품 약 2,370건이 plantarum KB 균주 10개에 각각 L2로 붙는다.
카드마다 `L2_NOTICE`가 붙고 균주 근거로 보이지 않는다(AC-6.3). 원문 표본을 대조해 보면 L2 근거
항목은 거의 모두 "○○ plantarum(고시형)"이다.

## 발행을 막는 항목

1. **균주 레코드가 KB에 없다.** strain 29건이 모두 `candidate`이고 publication·evidence_link·
   grade·approval_strain이 0건이다. 그래서 연결을 KB에 넣으면 `kb_validate`가
   `unknown strain_id`로 실패한다(실측). 균주별 근거 문헌·등급(M01~M03)과 2인 평가가 먼저다.
2. **S5(PubMed) `fallback_mode = exclude`.** 근거 문헌이 생겨도 발행 필터가 논문을 빼서
   evidence_links 참조가 끊긴다(B12 기록, L-S5 미결).
3. **크기 예산 초과.** 실제 승인분 제품 구간(제품 4,055 + 연결 약 30,700)만으로 gzip 약 195KB다.
   발행 필터를 거친 KB 전체는 191.5KB(예산 150KB), `kb_budget` ON 측정은 210.6KB다.
   비압축 JSON은 약 6.4MB다.
4. **"C003 10,625건 전부"는 연결로 채울 수 없다.** 6,570건은 승인 연결이 없다. 그중 4,953건은
   원재료에 라틴 학명이 없다("유산균혼합분말", "프로바이오틱스(고시형)", "비피더스균"). 나머지는
   KB 밖 종(rhamnosus·acidophilus·animalis lactis·casei 등)이나 KB 밖 개별인정 원료
   (HY7714, 드시모네 등)다. 지금 스키마는 제품이 균주 카드 아래에만 보여서, 연결 없는 제품은
   KB에 들어가도 화면에 나오지 않는다.
5. **제품 라벨 정확성 수동 감사(§ KPI, 링크 20건 오류 0)가 아직이다.** PRD 부록의 L2 운영도
   "자동 판정, 사람이 표본 검수"다. 이번 판정은 자동이므로 사람이 표본 20건을 감사해야 한다.
6. **사람 확인 27건**(`review.csv`): 오타 26건, 해석 불가 1건. pending이라 KB에는 빠질 뿐
   발행을 막지는 않는다.
7. **플래그·권한 결정.** `FEATURE_PRODUCT_MATCH` ON 여부(D-5: L1 부족이면 OFF)를 정해야 한다.
   L1 제품은 242건으로 C003 유산균 제품의 2.3%다. C003(S3)·I-0040(S4) 재배포 권한도
   `unverified`라서 fallback 모드로만 나간다(OQ-04).
8. 첫 발행본 `kb/published/kb.json`이 없다. 발행 잡에 넣을 기준 KB를 정해야 한다.

## 제안: 예산과 PRD 변경

전부 사용자 결정 사항이다. 이번 PR에서는 PRD·예산 코드를 바꾸지 않았다.

**A. 제품 데이터를 별도 파일로 분리(권장).** 핵심 KB(균주·근거·경고)는 NFR-5 150KB를 그대로 둔다.
제품 구간은 `kb-products.json`으로 분리해 제품 섹션을 열 때만 받는다. 연결은 균주별 신고번호
목록으로 묶는다. 같은 데이터로 잰 크기는 다음과 같다.

| 형태 | 제품 구간 gzip |
|---|---:|
| 지금 형태(제품명·업체명 + 연결 행) | 195KB |
| 연결 행에서 근거 문자열 제거 | 184KB |
| 균주별 신고번호 묶음(이름 유지) | 148KB |
| ids_links_only(신고번호·연결만) | 118KB |

예산은 제품 파일 gzip ≤ 200KB로 별도 지정하고, 핵심 KB 해시와 같은 방식으로 manifest에 넣는다.
바꿀 곳은 PRD NFR-5·§7.1·부록 A(kb 스키마), E5 build-channels(해시 2개), E7 kb_budget,
엔진 로더와 오프라인 앱 번들이다.

**B. 예산만 올린다(NFR-5 150 → 250KB).** 바꿀 곳이 가장 적다. 다만 첫 화면이 제품 섹션 없이도
200KB 이상을 받는다. 오프라인 앱 번들도 커진다.

**C. 범위 문구를 고친다.** 결정은 "10,625건 전부"였지만 화면에 나올 수 있는 것은 KB 균주와
연결된 4,055건뿐이다. PRD F-6 범위를 "C003 유산균 제품 중 KB 균주와 L1·L2로 연결되는 제품 전부"로
적는 것을 제안한다. 종 수준 제품 목록(균주 없이 종 카드 아래)을 원하면 스키마·UI 변경이 커진다.
이 경우 MVP 밖 항목으로 따로 결정해야 한다.

## 다시 실행

l1_link → l2_link → trgm_candidates로 새 pending이 생기면 `link_verify --apply`를 다시 실행한다.
수작업·검토된 행은 건드리지 않는다.
