# 복원·긴급 중지 런북 (E6)

근거: PRD F-6 롤백, 부록 C.3, NFR-9. 승인 기록은 git PR 리뷰이며 `REVIEWERS.yml`이 규칙이다(E3). 로그인·유료 기능 없음.

## 어느 쪽을 쓰나

| 상황 | 절차 | 반영 시간 |
|---|---|---|
| 지금 사용자에게 결과를 막아야 함(앱 포함) | A. 긴급 중지 | 수 분(새 세션부터) |
| 제품 매칭만 끄기 | B. 제품 끄기(상태 파일) → 이후 C 정리 | 수 분 |
| 잘못 발행된 KB·설정을 되돌리기 | C. 복원(재빌드·재배포) | 1시간 이내 목표 |

## A. 긴급 중지

1. 브랜치를 만들고 `web/public/status.json`에서 `"halted": true`, `"notice"`에 안내(1~200자, 건강정보 금지)를 쓴다. 켜는 키는 스키마에 없다.
2. 검증: `uv run python -m probiofit_backend.status_validate web/public/status.json` → `OK`.
3. PR → `REVIEWERS.yml` 규칙의 승인 → main 머지. 승인 없이 올리지 않는다.
4. 정적 호스팅 재배포(Vercel, OQ-17): 머지된 커밋에서 `npm run build -w web` → `node web/scripts/prepare-hosting.mjs` → `vercel deploy .vercel-stage --project probiofit --yes --prod` → `node web/scripts/check-hosting.mjs https://probiofit.vercel.app`. main 머지는 프로덕션을 바꾸지 않는다(루트 `vercel.json`의 `git.deploymentEnabled.main: false`, 빈 Git 배포가 사이트를 404로 덮던 문제), 이 수동 배포를 해야 반영된다. 배포하면 엣지 캐시가 비워지고(실측: 직후 `Age: 0`·`X-Vercel-Cache: MISS`), 브라우저·앱 캐시는 `max-age=60`이라 늦어도 1분 뒤 새 세션에 닿는다.
5. 확인: 배포된 `/status.json`이 `halted: true`. 새 세션에서 입력이 막히고 안내가 보인다. 이미 열린 세션은 즉시 멈추지 않는다(C.3).
6. 해제: 같은 절차로 `halted: false`, `notice: null`. 원인 확인 전에는 해제하지 않는다.

## B. 제품 매칭 끄기

1. 먼저 `product_match_disabled: true`로 A와 같은 절차(검증·PR·머지·재배포). 수 분 안에 새 세션부터 꺼진다.
2. 정리: env `FEATURE_PRODUCT_MATCH`를 설정하지 않고 `publish_job`으로 OFF KB를 새로 발행(kb_version 증가) → 발행 PR·승인·머지 → C-4의 빌드·재배포.
3. 새 발행본이 배포된 뒤 `product_match_disabled`를 `false`로 되돌릴지 정한다(되돌려도 빌드가 OFF라 켜지지 않는다).

## C. 복원(이전 발행본으로)

1. 되돌릴 발행 커밋을 찾는다: `git log --first-parent main -- kb/published/kb.json`.
2. 브랜치에서 `git revert <발행 커밋>`(KB·설정만 되돌림). 되돌린 KB의 sha256: `sha256sum kb/published/kb.json`.
3. 되돌린 KB의 `kb_validate`·`copy_lint`는 빌드가 다시 돌린다. PR → 승인 → 머지(복원도 승인 대상).
4. 머지된 커밋에서 깨끗한 트리로. env `FEATURE_PRODUCT_MATCH`는 복원 KB의 `feature_product_match`와 같게(OFF면 unset, 다르면 prepare-kb가 실패). `--since`는 지금 배포 중인(되돌릴) 발행의 빌드 커밋이며, 그 뒤에 커밋이 최소 하나 있어야 한다:
   `node web/scripts/build-channels.mjs --expect-sha256 <2의 sha256> --since <직전 발행 커밋>`
   → 세 채널 같은 `bundle_sha256`, manifest `kb_version`이 복원 버전인지 확인.
5. 세 채널 재배포(웹은 호스팅, 앱은 스토어 심사 필요. 앱은 심사 전까지 A·B로 먼저 막는다).
6. 사후: 대시보드에 채널별 적용 버전 확인, 원인과 시각을 PR 설명에 기록.

앱 코드·권한·엔진 변경은 복원 대상이 아니라 새 빌드·배포 절차다(C.3).

## 수동 단계(리허설에서 재지 않음)

PR 승인·머지, 호스팅 반영, 스토어 심사. 실제 사고에서는 이 시간이 더해진다.

- 호스팅 반영(12-14 실측): 같은 산출물을 프로덕션에 다시 배포하는 데 7초, 직후 `/status.json`이 `Age: 0`(엣지 캐시 비움). 빌드(`npm run build -w web`) 시간은 별도이며, 바뀐 파일이 많으면 업로드가 더 걸린다.
- PR 승인·머지: 미측정. 12-15부터 에이전트 검토(OQ-38): PR을 열면 에이전트가 최종 커밋을 검토하고 첫 줄 `/agent-review APPROVE` + 리포트를 `gh pr review <번호> --comment --body-file <리포트>`로 단 뒤 머지한다. 검토 뒤 커밋을 더하면 다시 검토한다.
- 스토어 심사: 미측정(H7·H8 보류).

## 복원 시 확인할 것

되돌린 KB의 `kb_version`이 내려간다. E1은 발행 때 버전을 올리므로 되돌림은 revert(이전 바이트 복귀)로 하고, 이미 배포된 앱이 옛 `kb_version`·`schema_version`을 받아들이는지(호환성)는 리허설이 확인하지 않는다. 실제 복원 전에 세 채널 빌드가 통과하는지(`build-channels` 검증)로 갈음하고, 정책은 사용자 결정 사항이다.

## 리허설

`node web/scripts/rehearse-rollback.mjs --record docs/rehearsals/E6-<날짜>.md` — 기계 단계(상태 파일 검증·켜기 거절, 기준→문제→복원 재빌드 해시 동일, OFF 번들)를 돌려 기록한다. 기록은 `docs/rehearsals/`. 빌드가 `web/out` 등을 덮어쓰므로 발행 빌드 직후에는 돌리지 않는다.
