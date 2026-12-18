// G1 완료 확인: 성인 확인 E2E(PRD F-1 AC-1.1·AC-1.2, 부록 C.1 시작·세션 초기화).
// 별도 연령 확인 화면 없이 정보 입력의 나이 칸이 성인 여부를 가린다. 빌드 산출물(web/out)을
// 실제 Chrome으로 열어 확인한다: 나이 칸 옆 "성인만 사용할 수 있습니다" 표시, 19세 미만이면
// 같은 문구의 알림과 다음 버튼 꺼짐(우회 제출도 건강 상태로 못 감), 19세 이상이면 다음 단계,
// "처음으로"는 세션 초기화, 입력값이 URL·storage·cookie에 없음.

import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { launchChrome, serveStatic, waitFor } from "./chrome.mjs";

const out = join(resolve(dirname(fileURLToPath(import.meta.url)), ".."), "out");
const ADULT_ONLY = "성인만 사용할 수 있습니다";

const step = (name) => `document.querySelector('[data-step="${name}"]')`;
const click = (sel) => `document.querySelector(${JSON.stringify(sel)}).click()`;
const failures = [];
const check = (ok, msg) => {
  if (!ok) failures.push(msg);
};

const server = await serveStatic(out);
const tab = await launchChrome();
try {
  const t = (expr) => tab.evaluate(expr);
  const start = async () => {
    await waitFor(
      tab,
      `${step("start")}?.querySelector("button:not([disabled])")`,
      "시작하기 활성화(KB 검증 완료)",
    );
    await t(click('[data-step="start"] button'));
    await waitFor(tab, step("input"), "정보 입력 화면");
  };
  const typeAge = async (v) => {
    await t(`(() => { const i = document.querySelector('input[name="age"]');
      i.focus(); i.select(); })()`);
    await tab.send("Input.insertText", { text: v });
  };
  const submit = `document.querySelector('[data-step="input"] button[type="submit"]')`;
  const alertText = `document.querySelector('[data-adult-only]')?.textContent ?? null`;
  const pick = async () => {
    await t(click('input[name="sex"][value="female"]'));
    await t(click('input[name="pregnancy"][value="none"]'));
    await t(click('input[name="domains"][value="D1"]'));
  };

  await tab.send("Page.navigate", { url: `${server.origin}/` });
  await start();

  // 1. 연령 확인 화면 없음, 나이 칸 옆 안내 문구
  check(
    (await t(`document.querySelectorAll('input[name="age_gate"]').length`)) ===
      0,
    "연령 확인 선택지가 남아 있음",
  );
  check(
    (await t(`document.getElementById("age-adult-only")?.textContent`)) ===
      ADULT_ONLY,
    "나이 칸 옆 성인 안내 없음",
  );
  check((await t(alertText)) === null, "처음부터 19세 미만 알림이 보임");

  // 2. 19세 미만: 알림, 다른 항목을 다 골라도 다음 버튼 꺼짐, 우회 제출도 머묾(fail-closed)
  await pick();
  await typeAge("18");
  check((await t(alertText)) === ADULT_ONLY, "18세 입력에 성인 알림이 없음");
  check(await t(`${submit}.disabled`), "18세인데 다음 버튼이 켜져 있음");
  await t(`document.querySelector('[data-step="input"] form').requestSubmit()`);
  check(
    (await t(`${step("health")} === null`)) &&
      (await t(`${step("input")} !== null`)),
    "19세 미만 제출이 정보 입력 화면을 벗어남",
  );

  // 3. 19세 → 알림 사라지고 다음 단계
  await typeAge("19");
  check((await t(alertText)) === null, "19세인데 성인 알림이 남아 있음");
  check(!(await t(`${submit}.disabled`)), "19세인데 다음 버튼이 꺼져 있음");
  await t(`${submit}.click()`);
  await waitFor(tab, step("health"), "현재 건강 상태 단계");

  // 4. 입력값이 URL·storage·cookie에 없음(AC-1.2, NFR-1)
  const leaks = await t(`JSON.stringify({
    path: location.pathname, search: location.search, hash: location.hash,
    local: localStorage.length, session: sessionStorage.length, cookie: document.cookie })`);
  const l = JSON.parse(leaks);
  check(
    l.path === "/" &&
      l.search === "" &&
      l.hash === "" &&
      l.local === 0 &&
      l.session === 0 &&
      l.cookie === "",
    `입력값 흔적: ${leaks}`,
  );

  // 5. 처음으로 → 세션 초기화(나이·선택이 남지 않음)
  await t(click('[data-step="health"] button[data-action="reset"]'));
  await start();
  check(
    (await t(`document.querySelector('input[name="age"]').value`)) === "" &&
      !(await t(
        `[...document.querySelectorAll('[data-step="input"] input')].some((i) => i.checked)`,
      )),
    "처음으로 뒤에도 입력이 남아 있음",
  );
} catch (e) {
  failures.push(e.message);
} finally {
  await tab.close();
  server.close();
}

if (failures.length) {
  for (const m of failures) console.error(`FAIL ${m}`);
  process.exit(1);
}
console.log("e2e-ag: ok");
