// G2 완료 확인: 정보 입력 → 현재 건강 상태 E2E(PRD F-1 AC-1.2·1.4·1.5·1.6·1.7).
// 빌드 산출물(web/out)을 실제 Chrome으로 열어 확인한다:
//   필수 항목(관심 영역 1개 이상 포함)이 비면 다음·결과 보기 꺼짐·안내, 남성이면 임신·수유
//   "해당 없음" 고정·비활성, "없음"은 다른 항목과 배타, 모든 입력에 label, 입력 지우기는
//   그 화면 항목만 초기화, 입력·제출 뒤에도 URL·storage·cookie 0.

import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { launchChrome, serveStatic, waitFor } from "./chrome.mjs";

const out = join(resolve(dirname(fileURLToPath(import.meta.url)), ".."), "out");
const step = (name) => `document.querySelector('[data-step="${name}"]')`;
const click = (sel) => `document.querySelector(${JSON.stringify(sel)}).click()`;
const box = (name, value) => `input[name="${name}"][value="${value}"]`;
const submitOf = (name) =>
  `document.querySelector('[data-step="${name}"] button[type="submit"]')`;
const gaps = `(document.querySelector("[data-gaps]")?.textContent ?? "")`;
const AGE = "47"; // 흔적 검사용 값
const failures = [];
const check = (ok, msg) => {
  if (!ok) failures.push(msg);
};

const server = await serveStatic(out);
const tab = await launchChrome();
try {
  const t = (expr) => tab.evaluate(expr);
  const toInputStep = async () => {
    await waitFor(
      tab,
      `${step("start")}?.querySelector("button:not([disabled])")`,
      "시작하기 활성화",
    );
    await t(click('[data-step="start"] button'));
    await waitFor(tab, step("input"), "정보 입력 단계");
  };
  const typeAge = async (text) => {
    await t(`document.querySelector('input[name="age"]').focus()`);
    await tab.send("Input.insertText", { text });
  };
  const SAFETY = [
    "immunocompromised",
    "central_line",
    "hospitalized_or_acute",
    "short_bowel",
    "heart_valve",
    "recent_surgery",
  ];
  const fillHealth = async (skip = "") => {
    for (const [n, v] of [
      ["diagnoses", "none"],
      ["medications", "none"],
      ["diet", "lactose_sensitive"],
    ])
      await t(click(box(n, v)));
    for (const k of SAFETY)
      if (k !== skip) await t(click(box(`safety_${k}`, "no")));
  };
  const checked = (n, v) => t(`document.querySelector('${box(n, v)}').checked`);
  const noneChecked = (stepName) =>
    t(`![...document.querySelectorAll('[data-step="${stepName}"] input')]
      .some((i) => i.checked)`);
  const labelled = (stepName) =>
    t(`[...document.querySelectorAll('[data-step="${stepName}"] input')]
      .every((i) => i.closest("label") !== null)`);

  await tab.send("Page.navigate", { url: `${server.origin}/` });
  await toInputStep();
  const next = submitOf("input");

  // 1. 모든 입력에 label(AC-1.6), 처음에는 다음 꺼짐·임신 기본 선택 없음
  check(await labelled("input"), "정보 입력에 label 없는 입력이 있음");
  check(await t(`${next}.disabled`), "빈 입력인데 다음이 켜짐");
  check(await noneChecked("input"), "정보 입력에 기본 선택이 있음");

  // 2. 남성 → 임신·수유 "해당 없음" 고정·비활성, 다른 성별로 바꾸면 비우고 다시 고르게
  const pregDisabled = `[...document.querySelectorAll('input[name="pregnancy"]')].every((i) => i.matches(":disabled"))`;
  await t(click(box("sex", "male")));
  check(
    (await t(pregDisabled)) && (await checked("pregnancy", "none")),
    "남성인데 임신·수유가 고정·비활성되지 않음",
  );
  await t(click(box("sex", "female")));
  check(
    !(await t(
      `[...document.querySelectorAll('input[name="pregnancy"]')].some((i) => i.matches(":disabled") || i.checked)`,
    )),
    "여성으로 바꿨는데 임신·수유가 비활성이거나 선택이 남음",
  );

  // 3. 관심 영역만 비면 꺼짐 + 관심 영역 안내(AC-1.7), 우회 제출도 무시
  await typeAge(AGE);
  await t(click(box("pregnancy", "none")));
  check(await t(`${next}.disabled`), "관심 영역 0개인데 다음이 켜짐");
  const g = await t(gaps);
  check(
    g.includes("관심 영역") && !g.includes("나이") && !g.includes("임신"),
    `관심 영역만 남았을 때 안내가 다름: "${g}"`,
  );
  await t(`document.querySelector('[data-step="input"] form').requestSubmit()`);
  check(
    (await t(`${step("health")} === null`)) &&
      (await t(`${step("input")} !== null`)),
    "관심 영역 0개 제출이 다음 단계로 넘어감",
  );

  // 4. 관심 영역 1개 → 켜짐, 입력 지우기 → 이 화면 전부 초기화(AC-1.4)
  await t(click(box("domains", "D1")));
  check(!(await t(`${next}.disabled`)), "정보를 다 채웠는데 다음이 꺼짐");
  await t(click('[data-step="input"] button[data-action="clear"]'));
  check(
    (await t(`document.querySelector('input[name="age"]').value === ""`)) &&
      (await noneChecked("input")) &&
      (await t(`${next}.disabled`)),
    "입력 지우기 뒤에 값이 남음",
  );

  // 5. 다시 채워 현재 건강 상태로
  await typeAge(AGE);
  for (const [n, v] of [
    ["sex", "female"],
    ["pregnancy", "none"],
    ["domains", "D2"],
  ])
    await t(click(box(n, v)));
  await t(`${next}.click()`);
  await waitFor(tab, step("health"), "현재 건강 상태 단계");
  const result = submitOf("health");

  // 6. 건강 상태: label, 안전 항목 기본값 없음, 이용 불가 안내, 결과 보기 꺼짐
  check(await labelled("health"), "건강 상태에 label 없는 입력이 있음");
  check(await noneChecked("health"), "건강 상태에 기본 선택이 있음");
  check(await t(`${result}.disabled`), "빈 건강 상태인데 결과 보기가 켜짐");
  check(
    await t(
      `document.querySelector(".safety-legend").textContent.includes("해당할 경우 현재 서비스 이용 불가")`,
    ),
    "안전성 체크 이용 불가 안내가 없음",
  );
  // 최근 대수술(SW-5, 주의 안내)은 "이용 불가" 안전성 체크 밖의 독립 질문
  check(
    await t(`(() => {
      const q = document.querySelector('[data-question="recent_surgery"]');
      const safety = document.querySelector('[data-question="safety"]');
      return Boolean(q?.querySelector('input[name="safety_recent_surgery"]')) &&
        !safety.querySelector('input[name="safety_recent_surgery"]');
    })()`),
    "최근 대수술이 안전성 체크 안에 있음",
  );

  // 7. "없음" 배타: 약을 고르면 없음 해제, 없음을 고르면 다른 약 해제
  await fillHealth();
  await t(click(box("medications", "antibiotic")));
  check(
    (await checked("medications", "antibiotic")) &&
      !(await checked("medications", "none")),
    "약을 골라도 없음이 남음",
  );
  await t(click(box("medications", "none")));
  check(
    !(await checked("medications", "antibiotic")) &&
      (await checked("medications", "none")),
    "없음을 골라도 다른 약이 남음",
  );
  check(!(await t(`${result}.disabled`)), "다 채웠는데 결과 보기가 꺼짐");

  // 8. 입력 지우기 → 건강 상태만 초기화
  await t(click('[data-step="health"] button[data-action="clear"]'));
  check(
    (await noneChecked("health")) && (await t(`${result}.disabled`)),
    "건강 상태 입력 지우기 뒤에 값이 남음",
  );

  // 9. 최근 대수술만 비우면 결과 보기 꺼짐·안내는 그 항목만, 이동 버튼은 그 질문으로(fail-closed)
  await fillHealth("recent_surgery");
  check(
    await t(`${result}.disabled`),
    "최근 대수술 미응답인데 결과 보기가 켜짐",
  );
  const gs = await t(gaps);
  check(
    gs.includes("최근 대수술") && !gs.includes("안전성") && !gs.includes("약"),
    `최근 대수술만 남았을 때 안내가 다름: "${gs}"`,
  );
  await t(`[...document.querySelectorAll('[data-step="health"] button.secondary')]
    .find((b) => b.textContent.includes("첫 미입력"))?.click()`);
  check(
    await t(`document.activeElement?.name === "safety_recent_surgery"`),
    "이동 버튼이 최근 대수술 질문으로 가지 않음",
  );
  await t(click(box("safety_recent_surgery", "no")));

  // 10. 제출 → 결과 단계, 고지 문구(AC-1.5)
  check(
    await t(
      `document.body.textContent.includes("입력값은 이 기기 밖으로 전송되지 않습니다")`,
    ),
    "전송 안 함 고지가 없음",
  );
  await t(`${result}.click()`);
  await waitFor(tab, step("result"), "결과 단계");

  // 11. 입력값이 URL·storage·cookie에 없음(AC-1.2, NFR-1)
  const leaks = await t(`JSON.stringify({
    href: location.href.replace(location.origin, ""),
    local: localStorage.length, session: sessionStorage.length, cookie: document.cookie })`);
  const l = JSON.parse(leaks);
  check(
    l.href === "/" && l.local === 0 && l.session === 0 && l.cookie === "",
    `입력값 흔적: ${leaks}`,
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
console.log("e2e-input: ok");
