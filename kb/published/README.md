# kb/published — 발행본 kb.json 위치(AR-S2 ①, E5)

- 발행 잡(`probiofit_backend.publish_job --out kb/published/kb.json`)의 출력을 PR로 이 위치에 커밋한다. 리뷰 승인·머지가 승인 기록이다(§4.2, gh 승인 확인은 E3).
- 세 채널 빌드는 머지된 이 파일로만 한다: `node web/scripts/build-channels.mjs --expect-sha256 <publish_job이 출력한 sha256>`. KB가 커밋돼 있고 작업 트리가 깨끗해야 하며, 결과는 `dist/channels/{web,ios,android}`(같은 번들 + `build-manifest.json`).
- 발행 절차(KB v1, 12-17): `seed_s1` → `seed_approvals` → `seed_warnings` → `kb_export --kb-version <기준> --out <base>` →
  `FEATURE_PRODUCT_MATCH=false publish_job --base <base> --changes <변경 묶음 또는 []> --kb-version <발행 버전> --out kb/published/kb.json`.
- 0.1.0(2026-12-17, 첫 발행): 균주 48(종 19·개별인정 29), 인정 51, 경고 13, 제품 매칭 OFF. I-0040 권한 미확인이라 개별인정 원문은 필터가 빼고
  인정번호·식품안전나라 링크만 남는다. 카드 후보 D1 21·D2 1·D3 0·D4 2.
