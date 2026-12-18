// 화면 흐름 공용 도우미(e2e-golden·e2e-products). 입력은 엔진 UserInput 모양 그대로 받는다.
import { waitFor } from "./chrome.mjs";

export const step = (name) => `document.querySelector('[data-step="${name}"]')`;
export const click = (sel) =>
  `document.querySelector(${JSON.stringify(sel)}).click()`;
export const box = (name, value) => `input[name="${name}"][value="${value}"]`;

/** 정보 입력 화면(나이·성별·임신/수유·관심 영역)을 채운다(제출은 하지 않음). */
export async function fillInput(tab, input) {
  const t = (expr) => tab.evaluate(expr);
  await t(`document.querySelector('input[name="age"]').focus()`);
  await tab.send("Input.insertText", { text: String(input.age) });
  await fillChoices(tab, input, INFO);
}

/** 화면 단계별 선택 항목. 남성이면 임신·수유는 "해당 없음"으로 고정돼 클릭이 무시된다. */
export const INFO = ["sex", "pregnancy", "domains"];
export const HEALTH = ["diet", "diagnoses", "medications", "safety"];

export async function fillChoices(tab, input, keys = [...INFO, ...HEALTH]) {
  const all = {
    sex: [["sex", [input.sex]]],
    pregnancy: [["pregnancy", [input.pregnancy]]],
    domains: [["domains", input.domains]],
    diet: [["diet", input.diet]],
    diagnoses: [
      ["diagnoses", input.diagnoses.length ? input.diagnoses : ["none"]],
    ],
    medications: [
      ["medications", input.medications.length ? input.medications : ["none"]],
    ],
    safety: Object.entries(input.safety).map(([k, v]) => [
      `safety_${k}`,
      [v ? "yes" : "no"],
    ]),
  };
  const picks = keys.flatMap((k) => all[k]);
  for (const [name, values] of picks)
    for (const v of values) {
      // 이미 고른 라디오(남성 → 임신·수유 "해당 없음")는 다시 누르지 않는다.
      const sel = box(name, v);
      await tab.evaluate(
        `(() => { const i = document.querySelector(${JSON.stringify(sel)}); if (!(i.type === "radio" && i.checked)) i.click(); })()`,
      );
    }
}

/** 정보 입력 → 현재 건강 상태로 넘긴 뒤 그 화면을 채운다(제출은 하지 않음). */
export async function toHealth(tab, input, label) {
  await tab.evaluate(click('[data-step="input"] button[type="submit"]'));
  await waitFor(tab, step("health"), `${label}: 건강 상태 단계`);
  await fillChoices(tab, input, HEALTH);
}

/** 처음부터 정보 입력·건강 상태를 거쳐 결과 단계까지 간다. */
export async function runToResult(tab, origin, input, label) {
  const t = (expr) => tab.evaluate(expr);
  await tab.send("Page.navigate", { url: `${origin}/` });
  await waitFor(
    tab,
    `${step("start")}?.querySelector("button:not([disabled])")`,
    `${label}: 시작하기 활성화`,
  );
  await t(click('[data-step="start"] button'));
  await waitFor(tab, step("input"), `${label}: 입력 단계`);
  await fillInput(tab, input);
  await toHealth(tab, input, label);
  await t(click('[data-step="health"] button[type="submit"]'));
  await waitFor(tab, step("result"), `${label}: 결과 단계`);
}
