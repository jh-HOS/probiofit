# ProBio Fit

요구사항 기준은 `docs/probiofit-prd.md` 하나. 세션 순서·읽을 절은 `docs/SESSION_PLAN.md`. PRD는 세션 행의 "PRD 읽기" 절만 읽는다(§11.3 T2). 요구사항을 이 파일에 복제하지 않는다.

## 폴더

- `engine/` TS 순수 추천 엔진(§5.3), 웹·앱 공용
- `web/` Next.js `output: 'export'` 정적 웹(A5~)
- `admin/` 관리자 대시보드, localhost 전용·로그인 없음(부록 C.2·C.5)
- `mobile/` iOS·Android WebView 래퍼(H1~)
- `backend/` FastAPI 큐레이션 API·수집(§4, localhost 전용)
- `eval/` 오프라인 LLM 분류·평가 실험(§5.5)
- `kb/` 공개 kb.json 스키마(`schema/`, 부록 A)와 예제(`examples/valid`·`invalid`)

## 명령 (CI와 동일)

- 설치: `npm ci` / `uv sync --locked`
- TS: `npm run lint` · `npm run typecheck` · `npm test` (자동 수정 `npm run lint:fix`)
- Python: `uv run ruff check .` · `uv run ruff format --check .` · `uv run pytest`
- J1 브라우저 검증: 최초 1회 `npx --no-install playwright install chromium firefox webkit` 후 엔진은 `npm run test:browser -w engine`, 웹 골든은 `npm run build -w web` 후 `node web/scripts/e2e-golden.mjs`
- 관리자 대시보드: `npm run build -w admin`(산출물 `admin/out/`, 내부 API가 `/admin`에서 서빙)
- 대시보드 E2E(D9): `npm run build -w admin` 후 `uv run --env-file .env pytest backend/tests/test_admin_e2e.py`(임시 DB·실제 API·headless Chrome, 초안 → 검수 → PR 안내, DB 없으면 skip)
- 웹 정적 빌드: `npm run build -w web`(산출물 `web/out/`, KB는 env `PROBIOFIT_KB`, 기본 예제 KB). `npm test`가 빌드 후 `web/scripts/check-export.mjs`로 선로딩 검사
- 세 채널 빌드(E5): `node web/scripts/build-channels.mjs --expect-sha256 <publish_job sha256> --since <직전 발행 커밋>`(발행 모드는 빌드 전 kb_validate·copy_lint·approval_check, 입력 `kb/published/kb.json`, 커밋·깨끗한 트리·env `PROBIOFIT_STATUS_URL`(앱이 읽을 호스팅 status.json) 필수, `--dev`는 예제 KB·검사 생략, 산출물 `dist/channels/{web,ios,android}` + manifest, 번들 lint 예외 `kb/lint/web-allowlist.json`)
- 모바일 번들·앱 보안·이동·상태(H1-b·H2·H3·H4): E5 채널 산출물이 있을 때 `npm --prefix mobile run test:bundle` · `test:security`(meta CSP·외부 링크·탐색 차단) · `test:nav`(오프라인 전체 흐름·하단 탭·뒤로 가기) · `test:status`(호스팅 상태 파일·조회 실패 엄격 처리·기기 저장소 입력값 0), 모두 동기화 후 Chromium·WebKit, 네이티브 실행은 `mobile/README.md`
- 스토어 제출 패키지 점검(H8): `npm --prefix mobile run test:store [-- --release]`(동기화 불필요, 권한·앱 ID·버전 일치는 실패, 개발용 ID·기본 아이콘·서명 미설정은 `--release`일 때만 실패, 양식 근거 `docs/store-submission.md`)
- 세 채널 골든 비교(J5): E5 채널 산출물이 있을 때 `npm --prefix mobile run test:golden -- --record docs/rehearsals/J5-<날짜>.md`(골든 KB를 웹·Android·iOS 번들에 붙여 14개 시나리오를 엔진 기대값과 비교·일치표, 실기기 결과는 `--device ios=|android=<파일>`, 읽기 식은 `node mobile/test-golden.mjs --print-reader`, 절차는 `mobile/README.md` J5)
- 호스팅 배포(OQ-17, Vercel): `node web/scripts/prepare-hosting.mjs [웹 산출물 폴더]`(기본 `web/out`, `.vercel-stage/`에 복사 + 보안 헤더 `vercel.json`) → `vercel deploy .vercel-stage --project probiofit --yes --prod` → `node web/scripts/check-hosting.mjs https://probiofit.vercel.app`
- 복원·긴급 중지 리허설(E6): `node web/scripts/rehearse-rollback.mjs --record docs/rehearsals/E6-<날짜>.md`(런북 `docs/runbook-restore-halt.md`, 기계 단계만, 빌드 ID는 KB 해시로 고정해 같은 KB = 같은 번들)
- DB 마이그레이션: `uv run alembic -c backend/alembic.ini upgrade head`(env `DATABASE_URL`, `.env.example` 참고). 왕복 테스트는 env `PROBIOFIT_TEST_ADMIN_URL`이 있을 때만 실행(CI는 postgres:18 서비스)
- 내부 API: `uv run --env-file .env python -m probiofit_backend.api`(127.0.0.1:8000 전용, 루프백 외 바인딩·Host 거부)
- C003 수집: `uv run --env-file .env python -m probiofit_backend.c003 full|incremental`(결과는 `ingest_run`, partial이면 `--start <next_start>`로 재개)
- C003 균주 ID 비율(PBF-D01 게이트): `uv run --env-file .env python -m probiofit_backend.token_rate`(결과 `backend/contracts/pbf-d01-gates.json`)
- kb_L1_rate(같은 표본, L2·L3 커버리지는 내부 분석): `uv run --env-file .env python -m probiofit_backend.kb_rate`(같은 파일 `gates.kb_L1_rate`, KB 균주 0이면 산출 불가)
- I-0040 수집: `uv run --env-file .env python -m probiofit_backend.i0040`(전체만, 증분 키 없음)
- I0030 제품 상세(S11, 내부 전용·공개 KB 제외): `uv run --env-file .env python -m probiofit_backend.i0030 [--start N]`(식품안전나라 I0030 활용신청 필요, 전체 받아 유산균 키워드 행만 적재·멱등, C003 원재료와 합친 최신본은 뷰 `product_detail`, 포털 스크래핑 금지)
- I-0040 도메인 분포(PBF-D02 게이트): `uv run --env-file .env python -m probiofit_backend.domain_gate [--decision 문구]`(결과 `backend/contracts/pbf-d02-gates.json`)
- S1 고시형 19종 시드: `uv run --env-file .env python -m probiofit_backend.seed_s1`(입력 `backend/seeds/s1/`, approval 도메인 D1 + 종 수준 strain 행 `sp-…`·approval_strain 연결, 멱등)
- S2 WGO PMID 읽기 목록: `uv run --env-file .env python -m probiofit_backend.seed_s2`(입력 `backend/seeds/s2/wgo_reading_list.csv`, PMID만·WGO 텍스트 금지, 멱등)
- 약 카테고리 → 성분 팀 매핑(B10): `uv run --env-file .env python -m probiofit_backend.seed_med_map`(입력 `backend/seeds/team/med_category_map.csv`, 7개 카테고리·WHO ATC 코드, source team, CSV 기준 동기화(빠진 team 행 삭제, DUR 행 보존)·멱등, KB 미배포)
- PubMed 메타데이터(S5): `uv run --env-file .env python -m probiofit_backend.pubmed_job search "<검색식>" [--incremental]` 또는 `pmids --from-wgo|--file 경로`(env `NCBI_EMAIL` 필수, 초록 미저장, 100회 초과는 미 동부 야간·주말만)
- 개별인정 균주 시드: `uv run --env-file .env python -m probiofit_backend.seed_strains`(입력 `backend/seeds/strains/individual_strains.csv`, 인정번호마다 수집된 I-0040 원료명과 대조, 새 행 candidate·기존 kb_status 보존, 멱등)
- 개별인정 approval 시드: `uv run --env-file .env python -m probiofit_backend.seed_approvals`(균주 시드 뒤, 인정번호마다 I-0040 최신 행으로 approval `ind-<번호>`·도메인·approval_strain 연결, 도메인 없는 균주 보고, 멱등)
- 경고 문구 시드(F-5): `uv run --env-file .env python -m probiofit_backend.seed_warnings`(입력 `backend/seeds/warnings/warnings.csv`, 규칙 13개 upsert·멱등, 규칙 누락·SW-2/3/4 고정 문구 불일치는 실패)
- 기준 KB 내보내기(v1): `uv run --env-file .env python -m probiofit_backend.kb_export --kb-version X.Y.Z --published-at <ISO> --out <kb.json>`(seed_s1·seed_approvals·seed_warnings 뒤, approval_strain에 연결된 verified 균주·인정·경고, 제품 구간 없음, kb_validate 실패면 종료 1, 카드가 될 수 없는 균주는 WARN). 발행은 이 파일을 publish_job `--base`로(기준보다 높은 kb_version)
- C003 → product 적재: `uv run --env-file .env python -m probiofit_backend.product_load`(신고번호별 최신·유산균 틀만, chng_dt=LAST_UPDT_DTM, manual 보존, 멱등). 이어서 l1_link → l2_link → trgm_candidates
- L1 연결 후보(C003 제품 × KB 균주 정확 토큰 일치 → pending): `uv run --env-file .env python -m probiofit_backend.l1_link`(멱등, 기존 연결 보존)
- L2 종 일치(C003 원재료 학명 × KB 학명 정확 일치 → pending, L1 우선, L3는 만들지 않음): `uv run --env-file .env python -m probiofit_backend.l2_link`(멱등, 기존 연결 보존)
- pg_trgm 후보(C003 원재료 항목 × KB 학명 유사도 → L2 pending, 자동 확정 금지): `uv run --env-file .env python -m probiofit_backend.trgm_candidates [--threshold 0.3]`(멱등, 기존 연결·rejected 보존)
- 연결 검증(원재료 원문 대조): `uv run --env-file .env python -m probiofit_backend.link_verify [--apply]`(pending L1·L2·trgm을 규칙(`link_rules.py`)으로 승인·거절, 애매하면 pending으로 `review.csv`, reviewer `agent:link_verify/<규칙>`, 승인 시 publishable true, 리포트 `docs/handoff/link-verify/`, 수작업·검토된 행 보존·멱등)
- 개별인정 균주 쇼핑 링크: `uv run --env-file .env python -m probiofit_backend.shop_links [--wait]`(네이버 쇼핑 검색 API + 쿠팡 파트너스 API만, 두 사이트 크롤링은 차단돼 쓰지 않음. 키 하나만 있으면 그쪽만. 제목의 균주 코드로 판정·제조사+제목으로 중복 제거 → `docs/handoff/shop-product-links.csv`, 응답 캐시 `.omc/shop-cache/`로 재실행 시 이어짐, 쿠팡 시간당 한도 `--coupang-per-hour`). 반수동: `uv run python -m probiofit_backend.shop_manual urls`(원료별 검색 URL `docs/handoff/shop-search-urls.csv` + 입력 양식 `shop-manual-entries.csv`) → 사람이 양식 작성 → `shop_links`가 함께 합침(키 없어도 동작), 양식 점검은 `shop_manual check`
- KB 검증: `uv run python -m probiofit_backend.kb_validate <kb.json>`(스키마·참조·필수 경고·gzip 150KB)
- KB 크기 예산(E7): `uv run python -m probiofit_backend.kb_budget <kb.json>...`(OFF·ON(제품 30개 합성) gzip ≤ 150KB, 80레코드 선형 외삽 ≤ 120KB, CI 별도 단계. 발행본 게이트 연결은 미정)
- 금칙어·위치 lint(E2): `uv run python -m probiofit_backend.copy_lint <kb.json>`(규칙·코퍼스·해시 예외는 `kb/lint/`, 웹은 같은 규칙을 `web/scripts/copy-lint.mjs`로, 발행 잡이 필터 뒤에 자동 실행)
- 발행 필터(B12): `uv run --env-file .env python -m probiofit_backend.publish_filter <kb.json> [--out 경로]`(source_registry로 필드별 redistribute_allowed·fallback_mode 적용 → 위반·kb_validate 실패면 종료 1)
- 발행 승인 확인(E3): `uv run python -m probiofit_backend.approval_check --since <직전 발행 커밋> [--commit SHA]`(gh 필요, since부터 main first-parent 커밋마다 PR 최종 커밋 승인, 규칙 `REVIEWERS.yml`, 명단 비면 차단. 지금은 `agent_review: true`(OQ-38): 에이전트가 PR 최종 커밋을 검토해 첫 줄 `/agent-review APPROVE` + 리포트를 `gh pr review <번호> --comment --body-file <리포트>`로 달면 승인)
- 발행 잡(E1): `uv run --env-file .env python -m probiofit_backend.publish_job --base <발행본 kb.json> --changes kb/changes/drafts-*.json --kb-version X.Y.Z --published-at <ISO 시각> --out <kb.json>`(env `FEATURE_PRODUCT_MATCH`, 정규 직렬화 → stdout에 sha256, 거절이면 종료 1)

## 규칙

- 버전은 lockfile(`package-lock.json`, `uv.lock`)로 고정. 의존성 추가는 `--save-exact`, `uv add`
- 비밀값은 `.env`(커밋 금지, NFR-10). 유료 GitHub 기능·유료 점검 금지(NFR-11, 부록 C.5)
- 파일은 300줄 이하(T7). 테스트 출력은 실패만 본다(T3)
- MVP 밖 항목(로그인, 유료 점검, 추가 검증)은 사용자 확인 후 진행
