// G6: 제품 매칭 ON 빌드의 제품 섹션(PRD F-6). OFF 빌드에 제품 코드·데이터가 없는지는 check-export 7번.
// 골든 KB에 테스트 제품(가상)을 붙인 ON KB로 FEATURE_PRODUCT_MATCH=true 빌드를 out-on/에 만들고,
// 화면의 제품 섹션이 엔진 recommend 결과(node가 engine/src를 직접 실행)와 같은지 본다.
//   D1 결과 아래 "균주별 제품 정보"·라벨·근거 유형·L2_NOTICE·배지(AC-6.1·6.3·6.7), 원재료 문자열 없음(OQ-04),
//   링크는 식품안전나라·수작업 출처만(AC-6.2), 관심 영역·질환 라벨 0(AC-6.5), D2만·HS 차단이면 섹션 없음.
// 끝나면 기본(OFF) 빌드로 out/과 생성 파일을 되돌린다.

import { execSync } from "node:child_process";
import {
  existsSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { recommend } from "../../engine/src/index.ts";
import { lintBundle, loadAllowlist } from "./bundle-lint.mjs";
import { launchChrome, serveStatic } from "./chrome.mjs";
import { runToResult } from "./flow.mjs";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
// AC-6.5: 관심 영역·진단 질환 라벨(D6 표시 기본값, "없음" 선택지는 제외)
const CONDITION_LABELS = JSON.parse(
  readFileSync(join(web, "..", "kb", "display-defaults.json"), "utf8"),
)
  .filter((r) => /^(domains|diagnoses)\.(?!none$)/.test(r.id))
  .map((r) => r.text);
const golden = resolve(web, "../engine/golden");
const scenario = (id) =>
  JSON.parse(readFileSync(join(golden, "scenarios.json"), "utf8")).find(
    (s) => s.id === id,
  ).input;

// PRD 고정 문자열(화면·엔진 상수를 가져오지 않는다)
const L2_NOTICE = "같은 종이지만 연구된 균주와 같은지 확인되지 않았습니다"; // AC-6.3
const BADGE = "신고 원재료에서 균주 번호 확인 안 됨"; // AC-6.7
const LEVEL = { L1: "L1 균주 일치", L2: "L2 종 일치" };
const BASIS = {
  strain_id_token: "균주 ID 일치",
  manual: "수작업 확인",
  species: "종 일치",
};
const FOODSAFETY = "https://www.foodsafetykorea.go.kr/";
const RAW = "원재료 원문(표시 금지)";
const MANUAL_URL = "https://example.com/label-0003";

/** 골든 KB + 가상 제품: L1 토큰, L2(배지), 수작업 L1(배지 없음), D2 전용 균주, trgm L1(숨김). D1 카드는 lrh-gg·lpl-299v·lac-species.
 *  2026-0002는 ids_links_only 발행 모양(제품명·업체명·데이터 기준일 없음, B12). */
function onKb() {
  const kb = JSON.parse(readFileSync(join(golden, "kb.json"), "utf8"));
  const p = (report_no, name, token) => ({
    report_no,
    name,
    company: "테스트식품(가상)",
    raw_material_text: RAW,
    chng_dt: "2026-11-01",
    strain_id_token_present: token,
  });
  const l = (product_id, strain_id, match_level, source, extra = {}) => ({
    product_id,
    strain_id,
    match_level,
    publishable: true,
    source,
    status: "approved",
    ...extra,
  });
  return {
    ...kb,
    feature_product_match: true,
    products: [
      p("2026-0001", "가나 유산균(가상)", true),
      {
        report_no: "2026-0002",
        strain_id_token_present: false,
      },
      p("2026-0003", "마바 유산균(가상)", false),
      p("2026-0004", "사아 유산균(가상)", true),
      p("2026-0005", "자차 유산균(가상)", true),
    ],
    product_strain_links: [
      l("2026-0001", "lrh-gg", "L1", "C003_token", {
        matched_source_string: "ATCC 53103",
      }),
      l("2026-0002", "lrh-gg", "L2", "C003_species"),
      l("2026-0003", "lpl-299v", "L1", "manual", {
        manual_source_url: MANUAL_URL,
      }),
      l("2026-0004", "lpa-d2", "L1", "C003_token"),
      l("2026-0005", "lpl-299v", "L1", "trgm_candidate"),
    ],
  };
}

/** 엔진 결과 → 화면에 보여야 할 제품 섹션(없으면 null). */
function expectedProducts(result) {
  if (result.status !== "ok" || result.products.length === 0) return null;
  return result.products.map((g) => [
    g.strain_id,
    g.display_name,
    g.products.map((p) => [
      p.report_no,
      p.name ?? null,
      p.company ?? null,
      LEVEL[p.match_level],
      BASIS[p.basis],
      p.match_level === "L2" ? L2_NOTICE : null,
      p.badge ? BADGE : null,
      [...(p.manual_source_url ? [p.manual_source_url] : []), FOODSAFETY],
      p.chng_dt ?? null,
    ]),
  ]);
}

const READ = `(() => {
  const sec = document.querySelector("[data-products]");
  const count = document.querySelectorAll("[data-product]").length; // 섹션 밖 포함 전체
  if (!sec) return { products: null, count };
  const domains = [...document.querySelectorAll("[data-domain]")];
  const last = domains[domains.length - 1];
  return {
    count, inSection: sec.querySelectorAll("[data-product]").length,
    title: sec.querySelector("h3").textContent,
    after: !last || !!(last.compareDocumentPosition(sec) & Node.DOCUMENT_POSITION_FOLLOWING),
    insideDomain: !!sec.closest("[data-domain]"),
    text: sec.textContent,
    products: [...sec.querySelectorAll("[data-product-strain]")].map((g) => [
      g.dataset.productStrain, g.querySelector("h4").textContent,
      [...g.querySelectorAll("[data-product]")].map((li) => [
        li.dataset.product,
        li.querySelector("[data-product-name]")?.textContent ?? null,
        li.querySelector("[data-product-company]")?.textContent ?? null,
        li.querySelector("[data-match-level]").textContent,
        li.querySelector("[data-basis]").textContent,
        li.querySelector("[data-l2-notice]")?.textContent ?? null,
        li.querySelector("[data-no-token-badge]")?.textContent ?? null,
        [...li.querySelectorAll("a")].map((a) => a.href),
        (/데이터 기준일 (\\S+)/.exec(li.textContent) ?? [])[1] ?? null,
      ])]),
  };
})()`;

const kb = onKb();
const kbFile = join(tmpdir(), `probiofit-on-${process.pid}.kb.json`);
writeFileSync(kbFile, JSON.stringify(kb));
const outOn = join(web, "out-on");
const build = (env) =>
  execSync("npm run build", { cwd: web, stdio: "pipe", env });
// 되돌릴 때는 기본 예제 KB로(사용자가 PROBIOFIT_KB에 ON KB를 줬어도 OFF 빌드가 되게)
const offEnv = { ...process.env };
delete offEnv.FEATURE_PRODUCT_MATCH;
delete offEnv.PROBIOFIT_KB;

const failures = [];
const cases = [
  ["d1", scenario("p2-bowel-d1")],
  ["d1-d2", { ...scenario("p2-bowel-d1"), domains: ["D1", "D2"] }],
  ["d2-only", scenario("p1-glucose-d2")],
  ["hs-2", scenario("hs-2-central-line")],
];
let server;
let tab;
try {
  build({
    ...process.env,
    PROBIOFIT_KB: kbFile,
    FEATURE_PRODUCT_MATCH: "true",
  });
  rmSync(outOn, { recursive: true, force: true });
  renameSync(join(web, "out"), outOn);
  try {
    execSync(`node scripts/check-export.mjs out-on`, {
      cwd: web,
      stdio: "pipe",
    });
  } catch (e) {
    failures.push(`ON 빌드 check-export: ${e.stderr}`);
  }
  // 번들 lint(E5): ON 빌드 위반 0, 웹 예외는 OFF(dist/channels/web)·ON 빌드 중 어디서든 쓰여야 한다
  const on = lintBundle(outOn);
  failures.push(...on.failures.map((f) => `ON 빌드 번들 lint: ${f}`));
  const offDir = join(web, "../dist/channels/web");
  if (!existsSync(offDir)) {
    failures.push("dist/channels/web 없음: build-channels --dev 먼저");
  }
  const offUsed = existsSync(offDir) ? lintBundle(offDir).used : [];
  const used = new Set([...on.used, ...offUsed]);
  const allow = loadAllowlist();
  if (used.size !== allow.size)
    failures.push(`쓰이지 않는 웹 예외 ${allow.size - used.size}개`);
  // 이용 안내(G7): ON 빌드에는 선정 기준이 있다. 생성 파일이 ON 상태일 때 돌린다.
  try {
    execSync(`node scripts/e2e-pages.mjs out-on`, { cwd: web, stdio: "pipe" });
  } catch (e) {
    failures.push(`ON 빌드 e2e-pages: ${e.stderr}`);
  }
  const files = {};
  server = await serveStatic(outOn, { files });
  tab = await launchChrome();
  let seen = { l2: 0, badge: 0, manual: 0, idsOnly: 0 };
  for (const [id, input] of cases) {
    await runToResult(tab, server.origin, input, id);
    const got = await tab.evaluate(READ);
    const want = expectedProducts(recommend(kb, input));
    if (want) {
      const flat = want.flatMap((g) => g[2]);
      seen = {
        l2: seen.l2 + flat.filter((p) => p[5]).length,
        badge: seen.badge + flat.filter((p) => p[6]).length,
        manual: seen.manual + flat.filter((p) => p[7].length > 1).length,
        idsOnly: seen.idsOnly + flat.filter((p) => p[1] === null).length,
      };
    }
    if (JSON.stringify(got.products) !== JSON.stringify(want))
      failures.push(
        `${id}: 제품 섹션 불일치\n  기대 ${JSON.stringify(want)}\n  화면 ${JSON.stringify(got.products)}`,
      );
    if (!want) {
      if (got.count) failures.push(`${id}: 섹션 밖 제품 카드 ${got.count}개`);
      continue;
    }
    if (got.count !== got.inSection)
      failures.push(`${id}: 섹션 밖 제품 카드 ${got.count - got.inSection}개`);
    if (got.title !== "균주별 제품 정보") failures.push(`${id}: 섹션 제목`);
    // PRD 기준 단정(엔진 기대값과 별개): D2 전용 균주 제품·trgm L1 제품은 보이지 않는다(AC-6.5·6.6)
    const shown = got.products.flatMap((g) => g[2].map((p) => p[0]));
    for (const no of ["2026-0004", "2026-0005"])
      if (shown.includes(no)) failures.push(`${id}: 보이면 안 되는 제품 ${no}`);
    // 금지 표현: "추천 제품", 가격(F-6 금지)
    const banned = ["추천", "가격", "원"].filter((w) =>
      w === "원" ? /\d원/.test(got.text) : got.text.includes(w),
    );
    if (banned.length) failures.push(`${id}: 금지 표현 ${banned}`);
    if (!got.after || got.insideDomain)
      failures.push(`${id}: 제품 섹션이 결과 아래 별도 섹션이 아님`);
    const labels = CONDITION_LABELS.filter((s) => got.text.includes(s));
    if (labels.length) failures.push(`${id}: 조건 라벨 ${labels} (AC-6.5)`);
    if (got.text.includes(RAW)) failures.push(`${id}: 원재료 문자열 표시`);
    const links = got.products.flatMap((g) => g[2].flatMap((p) => p[7]));
    const bad = links.filter((h) => h !== FOODSAFETY && h !== MANUAL_URL);
    if (bad.length) failures.push(`${id}: 허용 밖 링크 ${bad} (AC-6.2)`);
  }
  // 테스트 KB가 분기를 실제로 지나는지(빈 검사 방지)
  if (!seen.l2 || !seen.badge || !seen.manual || !seen.idsOnly)
    failures.push(
      `테스트 KB가 L2·배지·수작업·ids_links_only 분기를 덮지 못함 ${JSON.stringify(seen)}`,
    );
  files["/status.json"] = JSON.stringify({
    schema_version: "0",
    halted: false,
    product_match_disabled: true,
    notice: null,
  });
  for (const [label, stale] of [
    ["제품 중지", false],
    ["제품 중지 후 조회 실패", true],
  ]) {
    if (stale) files["/status.json"] = "{";
    await runToResult(tab, server.origin, cases[0][1], label);
    const { count } = await tab.evaluate(READ);
    const ranked = await tab.evaluate(
      'Boolean(document.querySelector("[data-result=ok] [data-strain]"))',
    );
    const staleShown = await tab.evaluate(
      'Boolean(document.querySelector("[data-status-stale]"))',
    );
    if (count || !ranked || staleShown !== stale)
      failures.push(`${label}: 균주 결과·제품 제한·조회 실패 표시 불일치`);
  }
} catch (e) {
  failures.push(e.stderr?.toString() || e.message);
} finally {
  await tab?.close();
  server?.close();
  rmSync(kbFile, { force: true });
  // out/·src/generated를 기본 OFF 빌드로 되돌리고 확인한다. 실패해도 앞의 실패 목록은 출력한다.
  try {
    build(offEnv);
    execSync("node scripts/check-export.mjs", { cwd: web, stdio: "pipe" });
  } catch (e) {
    failures.push(
      `OFF 빌드 복원 실패(npm run build -w web로 다시 빌드할 것): ${e.stderr ?? e.message}`,
    );
  }
}

if (failures.length) {
  for (const m of failures) console.error(`FAIL ${m}`);
  process.exit(1);
}
console.log(`e2e-products: ok (ON 빌드 ${cases.length}개 경우)`);
