# admin — 관리자 대시보드(localhost 전용, 로그인 없음, 부록 C.2)

Next.js 정적 export(`basePath: /admin`). 내부 API가 `admin/out/`을 같은 출처로 서빙하므로 CORS를 열지 않는다.

- 빌드: `npm run build -w admin` → 실행: `uv run --env-file .env python -m probiofit_backend.api` → http://127.0.0.1:8000/admin/
- 지식베이스(D2): 균주 검색(`GET /strains?q=`) → 현재 값·초안 검수 상태·이력 → 편집은 `section=strains` 초안으로 저장(같은 작성자의 수정 가능 초안이 있으면 이어서 수정).
- 검수·배포(D3): 승인 요청(`draft→in_review`, 작성자)·검수(`reviewed`/`changes_requested`, 작성자가 아닌 사람) → 검수 완료 초안을 골라 PR 링크 생성(GitHub compare `quick_pull`, 브랜치 `kb/drafts-<id>`, 변경 묶음 `kb/changes/drafts-<id>.json`) → 발행 이력(끝난 초안 감사 이력 + 머지된 `[KB 초안]` PR 목록 링크). 저장소·기준 브랜치는 env `NEXT_PUBLIC_REPO_URL`·`NEXT_PUBLIC_PR_BASE`(기본 `main`). 변경 묶음을 kb.json에 반영하는 일은 발행 잡(E1)이 한다.
- 운영 현황(D5, 첫 화면): `GET /ops/status`로 웹·iOS·Android의 공개 버전·빌드 기록·스토어 심사 상태와 원천별 마지막 성공 수집 시각(`ingest_run` completed)을 보여 준다. 공개 버전은 배포한 커밋에 다는 annotated 태그(`git tag -a`) `deploy/<web|ios|android>/v<KB 버전>` 중 가장 최근에 단 것(버전은 앱 버전이 아니라 빌드에 든 kb_version. lightweight·형식이 다른·커밋이 아닌 대상을 가리키는 `deploy/` 태그는 경고하고 무시), 빌드 기록은 마지막 `build-channels` 산출물 `dist/channels/<채널>/build-manifest.json`(env `PROBIOFIT_CHANNELS_DIR`), 스토어 심사 상태는 화면에서 수동 기록(`POST /ops/store/{ios|android}`, `store_review` append-only, 최근 행이 현재 상태). 배포 동작은 없다.
- 채널·기능 플래그(D7): `GET /status-file`로 발행본 `web/public/status.json`과 채널별 마지막 빌드의 제품 매칭 플래그(읽기 전용, 다음 빌드에 반영)를 보여 준다. 편집은 끄기 전용 세 항목(`halted`·`product_match_disabled`·`notice`) 폼 또는 JSON 직접 편집 → `POST /status-file/check`(status_validate 스키마 검사, 상태 파일에 없는 키는 "켜기 시도 차단"으로 422) → 통과하면 바뀐 항목과 커밋할 내용으로 PR 링크(브랜치 `status/<UTC 시각>`, 제목 `[상태 파일] …`, 승인은 REVIEWERS.yml publish_config). API는 파일을 쓰지 않는다. false로 되돌리기는 빌드 상태 복귀라 허용(E4 결정).
- E2E(D9): `backend/tests/test_admin_e2e.py`가 임시 DB·실제 API를 띄우고 `admin/scripts/e2e-flow.mjs`(headless Chrome)로 지식베이스 초안 저장 → 승인 요청 → 다른 행위자 검수 완료 → PR 링크 생성을 돈 뒤, 화면이 만든 변경 묶음이 발행 잡 입력 검사(`check_changes`)와 기준 KB 적용 후 발행 검증을 통과하는지 본다. `PROBIOFIT_TEST_ADMIN_URL`이 없으면 skip, CI(env `CI`)에서 node·`admin/out`이 없으면 실패.
- 화면 추가: `src/lib/resources.ts`에 리소스(목록 경로·열·동작 필드) 하나를 더한다. 표(`DataTable`)와 폼(`EditForm`)은 공통이다(§11.2 축소 ①).
- 저장은 초안·검수 상태까지. 승인은 git PR 리뷰, 발행은 승인된 PR 머지로만 된다.
