// D4: 실제 API + 화면 출력 전체를 엔진 직접 호출과 대조한다.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { recommend } from "../../engine/src/index.ts";

const read = async (path) =>
  JSON.parse(await readFile(new URL(path, import.meta.url), "utf8"));
export async function checkReview({ origin, tab, t, until, must, draftId }) {
  const base = await read("../../kb/examples/valid/minimal.kb.json");
  // 기본 예제 균주는 미검수 상태이므로 초안에서 검수 상태도 바꿔 추천에 포함시킨다.
  const strainRes = await fetch(`${origin}/drafts/${draftId}`);
  const strainDraft = await strainRes.json();
  const edited = await fetch(`${origin}/drafts/${draftId}/payload`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      actor: "e2e-author",
      payload: { ...strainDraft.payload, kb_status: "verified" },
    }),
  });
  assert.equal(edited.status, 200);
  const scenarios = await read("../../engine/golden/scenarios.json");
  // 인정 기능성 영역을 넓히는 초안(KB v1: 카드 후보는 approval.domains로 정해진다).
  const approval = { ...base.approvals[0], domains: ["D1", "D2"] };
  const res = await fetch(`${origin}/drafts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      section: "approvals",
      entity_key: approval.id,
      action: "upsert",
      payload: approval,
      author: "d4-author",
      note: "D4 결과 변화 검증",
    }),
  });
  assert.equal(res.status, 201, await res.clone().text());
  const extra = await res.json();
  await must('__e2e.click("새로고침")', "초안 새로고침");
  const box = (id) =>
    `[...document.querySelectorAll("[data-review-panel] label")].find(l => l.textContent.trim().startsWith("#${id} "))?.querySelector("input")`;
  await until(box(extra.id), "비교 초안 목록");
  assert.equal(await t('__e2e.button("골든 시나리오 실행").disabled'), true);
  await t(`${box(draftId)}.click()`);
  await must('__e2e.click("변경 비교")', "변경 비교");
  await until('document.querySelector("[data-review-diff]")', "필드 비교");
  const diffText = await t(
    'document.querySelector("[data-review-diff]").textContent',
  );
  assert.ok(diffText.includes(base.strains[0].display_name));
  assert.ok(diffText.includes("E2E 표시명"));
  await t(`${box(extra.id)}.click()`);
  assert.equal(await t('document.querySelector("[data-review-diff]")'), null);
  await must('__e2e.click("골든 시나리오 실행")', "시나리오 실행");
  await until(
    'document.querySelector("[data-review-preview] select")',
    "미리보기 결과",
  );
  const after = structuredClone(base);
  after.strains[0] = { ...strainDraft.payload, kb_status: "verified" };
  after.approvals[0] = approval;
  const options = await t(
    '[...document.querySelector("[data-review-preview] select").options].map(o => o.textContent)',
  );
  assert.equal(options.length, scenarios.length);
  let changed = 0;
  for (const [i, s] of scenarios.entries()) {
    await tab.evaluate(`(() => {
      const select = document.querySelector("[data-review-preview] select");
      select.value = "${i}";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    })()`);
    const expected = {
      before: recommend(base, s.input),
      after: recommend(after, s.input),
    };
    await until(
      `document.querySelector("[data-review-preview] select").value === "${i}"`,
      s.id,
    );
    const actual =
      await t(`({ before: JSON.parse(document.querySelector('[data-result="before"]').textContent),
      after: JSON.parse(document.querySelector('[data-result="after"]').textContent) })`);
    assert.deepEqual(actual, expected, s.id);
    const differs =
      JSON.stringify(expected.before) !== JSON.stringify(expected.after);
    assert.equal(
      options[i],
      `${s.id} — ${differs ? "결과 변경" : "결과 동일"}`,
    );
    if (differs) changed++;
  }
  assert.ok(changed > 0, "초안이 실제 추천 결과를 바꾸어야 함");
  assert.ok(changed < scenarios.length, "동일한 결과도 확인");
  // 중복 대상 초안은 C7의 409를 화면에 표시하고 이전 결과를 지운다.
  const duplicate = await fetch(`${origin}/drafts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      section: "approvals",
      entity_key: approval.id,
      action: "upsert",
      payload: approval,
      author: "d4-other",
    }),
  });
  assert.equal(duplicate.status, 201);
  const conflict = await duplicate.json();
  await must('__e2e.click("새로고침")', "다시 불러오기");
  await until(box(conflict.id), "중복 초안 목록");
  assert.equal(
    await t('document.querySelector("[data-review-preview]")'),
    null,
  );
  await t(`${box(extra.id)}.click()`);
  await t(`${box(conflict.id)}.click()`);
  await must('__e2e.click("골든 시나리오 실행")', "충돌 검사");
  await until(
    'document.querySelector("[data-review-panel] [role=alert]")',
    "충돌 오류",
  );
  assert.match(
    await t(
      'document.querySelector("[data-review-panel] [role=alert]").textContent',
    ),
    /409/,
  );
  assert.equal(
    await t('document.querySelector("[data-review-preview]")'),
    null,
  );
  await t(`${box(conflict.id)}.click()`);
  assert.equal(
    await t('document.querySelector("[data-review-panel] [role=alert]")'),
    null,
  );
  const invalid = await fetch(`${origin}/drafts/${extra.id}/payload`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      actor: "d4-author",
      payload: { ...approval, domains: ["D9"] },
    }),
  });
  assert.equal(invalid.status, 200);
  await must('__e2e.click("골든 시나리오 실행")', "KB 검증 오류 검사");
  await until(
    'document.querySelector("[data-review-diff] [role=alert]")',
    "KB 검증 차단",
  );
  assert.match(
    await t(
      'document.querySelector("[data-review-diff] [role=alert]").textContent',
    ),
    /D9/,
  );
  assert.equal(
    await t('document.querySelector("[data-review-preview]")'),
    null,
  );
  await t(`${box(extra.id)}.click()`);
  assert.equal(await t('document.querySelector("[data-review-diff]")'), null);
}
