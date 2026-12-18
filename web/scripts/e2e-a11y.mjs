// G9 완료 확인: 접근성(PRD NFR-6, WCAG 2.1 AA 목표, axe critical 0).
// 빌드 산출물(web/out)에 골든 KB를 붙여 서빙하고(e2e-golden과 같은 방식) 화면 상태마다 axe-core를 돌린다:
// 시작·정보 입력(빈·누락·19세 미만)·현재 건강 상태·골든 시나리오 결과 전부·안내 화면(소개·처리방침·문의).
// critical 위반이 하나라도 있으면 실패한다. serious 이하는 개수와 규칙만 출력한다(기록용).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { launchChrome, serveStatic, waitFor } from "./chrome.mjs";
import { click, fillChoices, fillInput, HEALTH, step } from "./flow.mjs";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const golden = resolve(web, "../engine/golden");
const axeSource = createRequire(import.meta.url)("axe-core").source;
const kbBytes = readFileSync(join(golden, "kb.json"));
const builtSha = /KB_SHA256 = "([0-9a-f]{64})"/.exec(
  readFileSync(join(web, "src/generated/kb-meta.ts"), "utf8"),
)[1];
const scenarios = JSON.parse(
  readFileSync(join(golden, "scenarios.json"), "utf8"),
);
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

const server = await serveStatic(join(web, "out"), {
  files: { "/kb.json": kbBytes },
  replace: [[builtSha, createHash("sha256").update(kbBytes).digest("hex")]],
});
const tab = await launchChrome();
const critical = [];
const lesser = new Map(); // "impact rule" → 건수
let scans = 0;

/** 지금 화면을 검사한다. 화면 이름은 label. */
async function scan(label) {
  const json = await tab.evaluate(`(async () => {
    if (!window.axe) { ${axeSource}\n }
    const r = await window.axe.run(document, {
      runOnly: { type: "tag", values: ${JSON.stringify(TAGS)} },
      resultTypes: ["violations"],
    });
    return JSON.stringify(r.violations.map((v) => ({
      id: v.id, impact: v.impact, nodes: v.nodes.map((n) => n.target.join(" ")),
    })));
  })()`);
  scans++;
  for (const v of JSON.parse(json)) {
    if (v.impact === "critical")
      critical.push(`${label}: ${v.id} (${v.nodes.slice(0, 3).join(" | ")})`);
    else {
      const k = `${v.impact} ${v.id}`;
      lesser.set(k, (lesser.get(k) ?? 0) + v.nodes.length);
    }
  }
}

try {
  const t = (expr) => tab.evaluate(expr);
  const nav = async (label) => {
    await tab.send("Page.navigate", { url: `${server.origin}/` });
    await waitFor(
      tab,
      `${step("start")}?.querySelector("button:not([disabled])")`,
      `${label}: 시작하기 활성화`,
    );
  };
  await nav("start");
  // 검사기 자체 확인: alt 없는 이미지(critical)를 넣으면 잡혀야 한다. 못 잡으면 axe가 안 도는 것이다.
  await t(
    `document.body.insertAdjacentHTML("beforeend", '<img id="a11y-probe" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">')`,
  );
  await scan("프로브");
  await t(`document.getElementById("a11y-probe").remove()`);
  if (critical.length !== 1 || !critical[0].includes("image-alt"))
    throw new Error(`axe 프로브 실패: ${critical.join(" / ") || "위반 0건"}`);
  critical.length = 0;
  await scan("시작");
  for (const id of ["about", "privacy", "contact"]) {
    await t(click(`[data-info-link="${id}"]`));
    await waitFor(tab, `document.querySelector('[data-info="${id}"]')`, id);
    await scan(`안내/${id}`);
    await t(click('[data-action="info-close"]'));
    await waitFor(tab, `!document.querySelector("[data-info]")`, `${id} 닫기`);
  }
  await t(click('[data-step="start"] button'));
  await waitFor(tab, step("input"), "정보 입력");
  await scan("정보 입력(빈 상태)");
  await t(click('[data-step="input"] button[type="submit"]'));
  await new Promise((r) => setTimeout(r, 300));
  await scan("정보 입력(필수 누락 안내)");
  await t(`document.querySelector('input[name="age"]').focus()`);
  await tab.send("Input.insertText", { text: "18" });
  await waitFor(
    tab,
    `document.querySelector("[data-adult-only]")`,
    "성인 알림",
  );
  await scan("정보 입력(19세 미만 알림)");

  for (const sc of scenarios) {
    await nav(sc.id);
    await t(click('[data-step="start"] button'));
    await waitFor(tab, step("input"), `${sc.id}: 정보 입력`);
    if (sc.input.age_gate !== "adult") continue; // 19세 미만은 결과 화면이 없다(위에서 검사)
    await fillInput(tab, sc.input);
    await t(click('[data-step="input"] button[type="submit"]'));
    await waitFor(tab, step("health"), `${sc.id}: 건강 상태`);
    if (sc.id === scenarios[0].id) await scan("현재 건강 상태(빈 상태)");
    await fillChoices(tab, sc.input, HEALTH);
    await t(click('[data-step="health"] button[type="submit"]'));
    await waitFor(tab, step("result"), `${sc.id}: 결과 단계`);
    await scan(`결과/${sc.id}`);
  }
} finally {
  await tab.close();
  server.close();
}

for (const [k, n] of [...lesser].sort())
  console.log(`  참고(실패 아님) ${k}: ${n}곳`);
if (critical.length) {
  console.error(
    `e2e-a11y: axe critical ${critical.length}건\n${critical.join("\n")}`,
  );
  process.exit(1);
}
console.log(`e2e-a11y: ok (화면 ${scans}개, axe critical 0)`);
