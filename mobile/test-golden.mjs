// J5 세 채널 골든 비교(NFR-12, 부록 C.3). E5 채널 산출물(웹)과 앱 래퍼에 복사된 Android·iOS public에
// 골든 KB를 붙여(번들 sha256 상수만 바꿔 끼움, 재빌드 없음) 골든 시나리오 전부를 화면으로 넣고,
// 끝 화면(결과·경고·제품 섹션 0)을 엔진 골든 기대값과 비교한다. 실기기 결과는 --device로 받아 같은 표에 넣는다.
// 사용법(저장소 루트): npm --prefix mobile run test:golden -- [--record docs/rehearsals/J5-YYYY-MM-DD.md]
//   [--device ios=결과.json] [--device android=결과.json]   실기기 결과 파일 모양은 mobile/README.md J5
//   node mobile/test-golden.mjs --print-reader   실기기 콘솔에 붙여 넣을 읽기 식만 출력
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, firefox, webkit } from "playwright";
import { verifyChannels } from "../web/scripts/channels.mjs";
import { fillChoices, HEALTH, INFO } from "../web/scripts/flow.mjs";
import {
  ADULT_ONLY_VIEW,
  expectedView,
  READ_SCREEN,
} from "../web/scripts/golden-view.mjs";
import { expectedWarnings } from "../web/scripts/warning-checks.mjs";
import { openApp } from "./app-page.mjs";
import { diff, renderTable } from "./golden-table.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "..");
const args = process.argv.slice(2);
if (args.includes("--print-reader")) {
  console.log(`JSON.stringify(${READ_SCREEN})`);
  process.exit(0);
}
const opt = (name) => args.flatMap((a, i) => (a === name ? [args[i + 1]] : []));
// npm --prefix는 cwd를 mobile로 바꾸므로 경로 인자는 호출한 폴더(INIT_CWD) 기준
const fromCaller = (p) => resolve(process.env.INIT_CWD ?? process.cwd(), p);
const json = (p) => JSON.parse(readFileSync(p, "utf8"));

const golden = join(root, "engine/golden");
const kbBytes = readFileSync(join(golden, "kb.json"));
const kb = JSON.parse(kbBytes.toString("utf8"));
const kbSha = createHash("sha256").update(kbBytes).digest("hex");
const scenarios = json(join(golden, "scenarios.json"));
/** 시나리오 → 끝 화면 기대값(READ_SCREEN 모양). 성인 아님(미선택·미만)은 나이 18 입력 시 알림·다음 꺼짐, 경고는 결과 단계만. */
const wants = new Map(
  scenarios.map(({ id, input }) => {
    const e = json(join(golden, "expected", `${id}.json`));
    const adult = input.age_gate === "adult";
    const view = adult ? expectedView(e, kb.kb_version) : ADULT_ONLY_VIEW;
    const warnings = adult ? expectedWarnings(kb, e) : null;
    return [id, { view, warnings, products: 0 }];
  }),
);

const channels = join(root, "dist/channels");
const manifest = json(join(channels, "web/build-manifest.json"));
const bad = verifyChannels(
  ["web", "android", "ios"].map((c) => join(channels, c)),
  manifest.kb_sha256,
  manifest.bundle_sha256,
);
if (bad.length) throw new Error(`채널 검증 실패: ${bad.join(" / ")}`);
if (manifest.feature_product_match)
  throw new Error(
    "제품 OFF 빌드가 아님(build-channels --dev 기본으로 다시 빌드)",
  );

const LOCAL = [
  ["웹·Chromium", join(channels, "web"), chromium, false],
  ["웹·Firefox", join(channels, "web"), firefox, false],
  ["웹·WebKit", join(channels, "web"), webkit, false],
  [
    "Android 번들·Chromium",
    join(here, "android/app/src/main/assets/public"),
    chromium,
    true,
  ],
  ["iOS 번들·WebKit", join(here, "ios/App/App/public"), webkit, true],
];

/** 시나리오 하나를 끝 화면까지 진행하고 READ_SCREEN 결과를 돌려준다. */
async function runScenario(page, origin, input, labels) {
  await page.goto(origin);
  await page.locator('[data-step="start"] button').click();
  if (input.age_gate !== "adult") {
    // 성인 확인은 나이 칸이 맡는다: 19세 미만이면 알림만 보이고 다음으로 못 간다.
    await page.locator('input[name="age"]').fill("18");
    await page.locator("[data-adult-only]").waitFor();
  } else {
    await page.locator('input[name="age"]').fill(String(input.age));
    await fillChoices(page, input, INFO);
    if (labels) labels.push(...(await page.evaluate(READ_PICKS("input"))));
    await page.locator('[data-step="input"] button[type="submit"]').click();
    await page.locator('[data-step="health"]').waitFor();
    await fillChoices(page, input, HEALTH);
    if (labels) labels.push(...(await page.evaluate(READ_PICKS("health"))));
    await page.locator('[data-step="health"] button[type="submit"]').click();
    await page.locator('[data-step="result"]').waitFor();
  }
  return page.evaluate(READ_SCREEN);
}
/** 입력 화면에서 고른 항목을 [질문, 선택지] 이름으로 읽는다(실기기 입력 순서표). */
const READ_PICKS = (
  stepName,
) => `[...document.querySelectorAll('[data-step="${stepName}"] input:checked')].map((i) =>
  ((i.closest("fieldset")?.querySelector("legend")?.textContent ?? i.name).trim() + ": " +
   (i.closest("label")?.textContent ?? i.value).trim()))`;

const stamp = (version, sha) =>
  `KB <!-- -->${version}<!-- --> · <!-- -->${sha.slice(0, 8)}<`;
const failures = [];
const columns = [];
const checklist = [];
for (const [name, dir, engine, mobile] of LOCAL) {
  const built = json(join(dir, "build-manifest.json"));
  const app = await openApp(engine, dir, {
    mobile,
    serve: {
      files: { "/kb.json": kbBytes },
      // 번들 해시 상수와 미리 렌더된 시작 화면의 해시 앞 8자(그대로 두면 하이드레이션 불일치).
      // 시작 화면 버전 표기는 빌드 상수 KB_VERSION이라 그대로 둔다.
      replace: [
        [built.kb_sha256, kbSha],
        [
          stamp(built.kb_version, built.kb_sha256),
          stamp(built.kb_version, kbSha),
        ],
      ],
    },
  });
  const results = new Map();
  try {
    for (const { id, input } of scenarios) {
      const labels = name === "웹·Chromium" ? [] : null;
      let got = null;
      try {
        got = await runScenario(app.page, app.server.origin, input, labels);
      } catch (e) {
        failures.push(`${name} ${id}: ${e.message.split("\n")[0]}`);
      }
      const d = diff(wants.get(id), got);
      if (d.length && got)
        failures.push(
          `${name} ${id}: ${d.join("·")}\n  기대 ${JSON.stringify(wants.get(id))}\n  화면 ${JSON.stringify(got)}`,
        );
      results.set(id, d);
      if (labels) {
        const gate = {
          adult: "성인 확인",
          minor: "미성년 선택",
          null: "연령 미선택(확인 버튼만 봄)",
        };
        const head = [gate[input.age_gate]];
        if (input.age_gate === "adult") head.push(`나이 ${input.age}`);
        checklist.push({ id, steps: [...head, ...labels] });
      }
    }
    if (app.errors.length)
      failures.push(`${name}: 페이지 오류 ${app.errors.join(" / ")}`);
    if (app.external.length)
      failures.push(`${name}: 외부 요청 ${app.external.join(" ")}`);
  } finally {
    await app.close();
  }
  columns.push({ name, results });
  console.log(
    name,
    engine.name(),
    app.browser.version(),
    [...results.values()].every((d) => !d.length) ? "일치" : "불일치",
  );
}

// 실기기 결과 파일: { device, os, kb_version, results: { 시나리오: READ_SCREEN 결과 } }
const devices = [];
const deviceFiles = Object.fromEntries(
  opt("--device").map((v) => v.split(/=(.*)/s)),
);
for (const [key, name] of [
  ["ios", "iOS 실기기"],
  ["android", "Android 실기기"],
]) {
  if (!deviceFiles[key]) {
    columns.push({ name, results: null });
    continue;
  }
  const f = json(fromCaller(deviceFiles[key]));
  if (f.kb_version !== kb.kb_version)
    failures.push(
      `${name}: KB 버전 ${f.kb_version} ≠ 골든 ${kb.kb_version}(같은 버전끼리만 비교)`,
    );
  const results = new Map(
    scenarios.map(({ id }) => [id, diff(wants.get(id), f.results?.[id])]),
  );
  for (const [id, d] of results)
    if (d.length) failures.push(`${name} ${id}: ${d.join("·")}`);
  columns.push({ name, results });
  devices.push({ name, info: `${f.device}, ${f.os}, KB ${f.kb_version}` });
}

const record = opt("--record")[0];
if (record) {
  const commit = execFileSync("git", ["rev-parse", "--short", "HEAD"], {
    cwd: root,
    encoding: "utf8",
  }).trim();
  const md = renderTable({
    scenarios,
    wants,
    columns,
    checklist,
    meta: {
      date: new Date().toISOString(),
      commit,
      kbVersion: kb.kb_version,
      kbSha,
      command:
        `npm --prefix mobile run test:golden -- ${args.join(" ")}`.trim(),
      devices,
    },
  });
  writeFileSync(fromCaller(record), md);
  console.log(`기록: ${record}`);
}
if (failures.length) {
  console.error(
    `test:golden 실패 ${failures.length}건:\n${failures.join("\n")}`,
  );
  process.exit(1);
}
console.log(
  `test:golden: ${scenarios.length}개 시나리오 × 로컬 ${LOCAL.length}열 일치, 실기기 ${devices.length}/2`,
);
