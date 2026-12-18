// G3 완료 확인: 골든 시나리오 화면 일치(PRD F-2 AC-2.6, 부록 C.1 P0 안전 분기와 결과).
// 빌드 산출물(web/out)에 골든 KB(engine/golden/kb.json)를 붙여 서빙하고(번들의 sha256 상수만
// 바꿔 끼움, 재빌드 없음), 시나리오 입력을 실제 화면으로 넣어 결과 DOM이 기대값과 같은지 본다:
//   ok → 도메인 섹션 순서·카드 순서·균주·등급, 빈 결과 → 사유 문구·KB 버전,
//   hard_stop·AG → 카드 0개와 KB 경고 문구, 미선택 AG → 확인 불가. ok 카드는 근거 상세도 본다(G4, evidence-checks.mjs).
// 결과 단계마다 경고 위치·문구(면책·SW-1 배너·SW 경고·PREG_NOTICE, G5 warning-checks.mjs)를 보고,
// 골든에 없는 SW-2·3·5·배너+SW·여러 카드 PREG_NOTICE는 화면 전용 시나리오(EXTRA_SCENARIOS)로
// 경고만 본다(임신 필터가 없어 같은 골든 KB를 쓴다). 변형 KB는 경고 출처 제목도 경고마다 다르다.

import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, firefox, webkit } from "playwright";
import { serveStatic, waitFor } from "./chrome.mjs";
import {
  BAD_LINKS,
  expectedEvidence,
  READ_EVIDENCE,
  variantKb,
} from "./evidence-checks.mjs";
import { click, fillChoices, HEALTH, INFO, step } from "./flow.mjs";
import { expectedView, READ_VIEW } from "./golden-view.mjs";
import {
  EXTRA_SCENARIOS,
  expectedWarnings,
  READ_WARNINGS,
  variantWarnings,
} from "./warning-checks.mjs";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const golden = resolve(web, "../engine/golden");
const kbBytes = readFileSync(join(golden, "kb.json"));
const kb = JSON.parse(kbBytes.toString("utf8"));
const kbVersion = kb.kb_version;
const builtSha = /KB_SHA256 = "([0-9a-f]{64})"/.exec(
  readFileSync(join(web, "src/generated/kb-meta.ts"), "utf8"),
)[1];
const scenarios = JSON.parse(
  readFileSync(join(golden, "scenarios.json"), "utf8"),
);
const expectedOf = (id) =>
  JSON.parse(readFileSync(join(golden, "expected", `${id}.json`), "utf8"));

const failures = [];
const personaResults = new Map();
// 골든 KB 그대로, 그리고 근거 상세 분기를 채운 변형 KB(화면 기대값은 같음)
const serveKb = (bytes) =>
  serveStatic(join(web, "out"), {
    files: { "/kb.json": bytes },
    replace: [[builtSha, createHash("sha256").update(bytes).digest("hex")]],
  });
const variant = variantWarnings(variantKb(kb));
const extra = variantWarnings(kb);
variant.display = [
  { id: "sex", text: "변경한 질문", order: 0 },
  { id: "sex.male", text: "변경한 선택지", order: 0 },
  { id: "empty.no_qualified", text: "변경한 빈 결과" },
  { id: "card.detail", text: "변경한 카드", expanded: true },
];
const runs = [
  ["golden", kb, await serveKb(kbBytes), scenarios],
  [
    "variant",
    variant,
    await serveKb(Buffer.from(JSON.stringify(variant))),
    scenarios,
  ],
  [
    "extra",
    extra,
    await serveKb(Buffer.from(JSON.stringify(extra))),
    EXTRA_SCENARIOS,
  ],
];
async function checkBrowser(engine) {
  const browser = await engine.launch();
  try {
    const tab = await browser.newPage();
    const t = (expr) => tab.evaluate(expr);
    for (const [run, runKb, server, list] of runs)
      for (const sc of list) {
        const { id: sid, input } = sc;
        const id = `${engine.name()}/${run}/${sid}`;
        const extra = "rules" in sc;
        const e = extra ? null : expectedOf(sid);
        const want = extra ? null : expectedView(e, kbVersion);
        await tab.goto(server.origin);
        await waitFor(
          tab,
          `${step("start")}?.querySelector("button:not([disabled])")`,
          `${id}: 시작하기 활성화(골든 KB 로드)`,
        );
        await t(click('[data-step="start"] button'));
        await waitFor(tab, step("input"), `${id}: 정보 입력`);

        let got;
        if (input.age_gate !== "adult") {
          // 성인 확인은 나이 칸이 맡는다: 19세 미만을 넣으면 안내만, 다음으로 못 간다
          // (엔진 기대값은 age_blocked, 카드 0개).
          await tab.locator('input[name="age"]').fill("18");
          const ok =
            want.result === "age_blocked" &&
            (await t(
              `document.querySelector('[data-adult-only]')?.textContent === "성인만 사용할 수 있습니다"`,
            )) &&
            (await t(
              `document.querySelector('[data-step="input"] button[type="submit"]').disabled`,
            ));
          if (!ok) failures.push(`${id}: 19세 미만인데 다음으로 갈 수 있음`);
          continue;
        } else {
          if (run === "variant") {
            const first = await t(
              `document.querySelector('[data-step="input"] form').firstElementChild.innerText.trim()`,
            );
            if (
              !(await t(
                `document.querySelector("[data-gaps]").textContent.includes("변경한 질문")`,
              ))
            )
              failures.push(`${id}: 필수 안내 불일치`);
            if (!/^변경한 질문\s+변경한 선택지/.test(first))
              failures.push(`${id}: 질문·선택지 순서 또는 문구 불일치`);
          }
          await tab.locator('input[name="age"]').fill(String(input.age));
          await fillChoices(tab, input, INFO);
          await t(click('[data-step="input"] button[type="submit"]'));
          await waitFor(tab, step("health"), `${id}: 건강 상태 단계`);
          await fillChoices(tab, input, HEALTH);
          await t(click('[data-step="health"] button[type="submit"]'));
          await waitFor(tab, step("result"), `${id}: 결과 단계`);
          got = await t(READ_VIEW);
          if (run === "variant" && want?.reason === "no_qualified")
            want.texts[0] = "변경한 빈 결과";
          if (
            run === "variant" &&
            got.result === "ok" &&
            !(await t(
              `document.querySelector("details.evidence[open] summary")?.textContent === "변경한 카드"`,
            ))
          )
            failures.push(`${id}: 카드 표시 불일치`);
          const wantW = expectedWarnings(runKb, e, sc);
          const w = await t(READ_WARNINGS(sc.minCards ?? 0));
          if (JSON.stringify(w) !== JSON.stringify(wantW))
            failures.push(
              `${id}: 경고 불일치\n  기대 ${JSON.stringify(wantW)}\n  화면 ${JSON.stringify(w)}`,
            );
          if (extra) continue;
          if (e.status === "ok" && !e.empty) {
            const wantEv = expectedEvidence(runKb, e.cards);
            const ev = await t(READ_EVIDENCE);
            if (JSON.stringify(ev) !== JSON.stringify(wantEv))
              failures.push(
                `${id}: 근거 상세 불일치\n  기대 ${JSON.stringify(wantEv)}\n  화면 ${JSON.stringify(ev)}`,
              );
            const bad = await t(BAD_LINKS);
            if (bad.length) failures.push(`${id}: 외부 링크 속성 누락 ${bad}`);
          }
        }
        if (JSON.stringify(got) !== JSON.stringify(want))
          failures.push(
            `${id}: 화면 불일치\n  기대 ${JSON.stringify(want)}\n  화면 ${JSON.stringify(got)}`,
          );
        if (run === "golden" && /^p[123]-/.test(sid)) {
          const nonempty =
            got.result === "ok" &&
            got.sections.some(({ cards }) => cards.length > 0);
          const browsers = personaResults.get(sid) ?? [];
          browsers.push(nonempty);
          personaResults.set(sid, browsers);
        }
      }
  } catch (e) {
    failures.push(`${engine.name()}: ${e.message}`);
  } finally {
    await browser.close();
  }
}

try {
  for (const engine of [chromium, firefox, webkit]) await checkBrowser(engine);
} finally {
  for (const [, , server] of runs) server.close();
}

if (failures.length) {
  for (const m of failures) console.error(`FAIL ${m}`);
  process.exit(1);
}
console.log(
  `e2e-golden: Chromium·Firefox·WebKit 통과 (엔진별 ${scenarios.length}개 시나리오 × KB 2종 + 경고 전용 ${EXTRA_SCENARIOS.length}개)`,
);
const nonemptyPersonas = [...personaResults.values()].filter(
  (browsers) => browsers.length === 3 && browsers.every(Boolean),
).length;
console.log(
  `페르소나 골든 비어 있지 않은 결과(3개 엔진): ${nonemptyPersonas}/3`,
);
