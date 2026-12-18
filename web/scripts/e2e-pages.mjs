// G7 완료 확인: 이용 안내(서비스 소개·개인정보 처리방침·문의, ON 빌드면 선정 기준) 인앱 뷰.
// 빌드 산출물을 headless Chrome으로 열어 확인한다:
//   푸터에서 각 안내를 열고 닫음, 여는 동안 입력 흐름은 숨김, 고정 문구(§6.2 목적·§6.3·OQ-06),
//   금칙어·위치 lint(copy-lint.mjs, E2 규칙) 0건, 안내를 열어도 추가 요청 0(AC-1.3c, NFR-1),
//   입력 도중 안내를 열고 돌아와도 입력이 남고 URL·storage·cookie는 비어 있음(AC-1.2),
//   OFF 빌드는 선정 기준 링크 없음(F-6), 푸터 외부 링크 고지(AC-1.3c).
// 사용: node scripts/e2e-pages.mjs [out 폴더](e2e-products가 out-on을 넘긴다)

import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { launchChrome, serveStatic, waitFor } from "./chrome.mjs";
import { lintCopy } from "./copy-lint.mjs";
import { click, step } from "./flow.mjs";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const outName = process.argv[2] ?? "out";
const out = join(web, outName);
const kb = JSON.parse(readFileSync(join(out, "kb.json"), "utf8"));
const productOn = kb.feature_product_match === true;
const meta = readFileSync(join(web, "src/generated/kb-meta.ts"), "utf8");
const email = /CONTACT_EMAIL: string \| null = "([^"]+)"/.exec(meta)?.[1];

// 페이지마다 반드시 보여야 하는 문구(PRD 고정 문구 또는 정책 요지).
const MUST = {
  about: [
    "일상 건강관리를 위한 균주 연구 정보 제공",
    "지식베이스 큐레이션에 AI 보조 도구를 쓰고, 모든 내용은 사람이 검수합니다.",
    kb.kb_version,
  ],
  privacy: ["수집하는 정보", "전송되지 않습니다", "쿠키", "분석 도구"],
  contact: ["이메일", "건강정보를 적지 마세요"],
  criteria: [
    "품목제조신고",
    "L1 균주 일치",
    "L2 종 일치",
    "브랜드, 후원, 클릭 수는 순서에 반영하지 않습니다",
    "대가를 받지 않으며",
    "건강정보를 적지 마세요",
  ],
};
const pages = [
  "about",
  "privacy",
  "contact",
  ...(productOn ? ["criteria"] : []),
];

const failures = [];
// 규칙 자체 점검은 copy-lint-corpus.mjs(npm test 첫 단계)가 한다.
const check = (ok, msg) => {
  if (!ok) failures.push(`${outName}: ${msg}`);
};

const server = await serveStatic(out);
const tab = await launchChrome();
try {
  const t = (expr) => tab.evaluate(expr);
  const flowHidden = `document.querySelector("[data-flow]").hidden`;

  // 0. KB 받기 실패(네트워크 장애): 사유와 다시 시도, 다시 시도하면 입력이 열린다(부록 C.1)
  await tab.send("Network.enable");
  await tab.send("Network.setBlockedURLs", { urls: ["*/kb.json"] });
  await tab.send("Page.navigate", { url: `${server.origin}/` });
  await waitFor(tab, `document.querySelector("[data-kb-error]")`, "KB 오류");
  check(
    await t(`${step("start")}.querySelector("button").disabled`),
    "KB를 못 받았는데 시작하기가 켜져 있음",
  );
  await tab.send("Network.setBlockedURLs", { urls: [] });
  await t(click('[data-action="kb-retry"]'));
  await waitFor(
    tab,
    `${step("start")}?.querySelector("button:not([disabled])")`,
    "다시 시도 뒤 시작하기 활성화",
  );
  await tab.send("Network.disable");

  await tab.send("Page.navigate", { url: `${server.origin}/` });
  await waitFor(
    tab,
    `${step("start")}?.querySelector("button:not([disabled])")`,
    "시작하기 활성화",
  );

  // 1. 푸터 링크 목록: OFF면 선정 기준 없음
  const links = await t(
    `[...document.querySelectorAll("[data-info-link]")].map((b) => b.dataset.infoLink)`,
  );
  check(
    JSON.stringify(links) === JSON.stringify(pages),
    `푸터 안내 링크 ${JSON.stringify(links)} ≠ ${JSON.stringify(pages)}`,
  );

  // 2. 각 안내: 열면 흐름 숨김·제목 포커스·필수 문구·lint 0, 닫으면 흐름 복귀. 요청 0
  const requests = `performance.getEntriesByType("resource").length`;
  const before = await t(requests);
  for (const id of pages) {
    await t(click(`[data-info-link="${id}"]`));
    await waitFor(tab, `document.querySelector('[data-info="${id}"]')`, id);
    check(await t(flowHidden), `${id}: 안내를 여는 동안 입력 흐름이 보임`);
    check(
      await t(`document.activeElement?.id === "info-title"`),
      `${id}: 제목에 포커스 없음`,
    );
    const text = await t(
      `document.querySelector('[data-info="${id}"]').innerText`,
    );
    for (const s of MUST[id])
      check(text.includes(s), `${id}: 필수 문구 없음 "${s}"`);
    for (const v of lintCopy(text)) check(false, `${id}: 금칙어 ${v}`);
    await t(click('[data-action="info-close"]'));
    await waitFor(tab, `!document.querySelector("[data-info]")`, `${id} 닫기`);
    check(!(await t(flowHidden)), `${id}: 닫은 뒤 입력 흐름이 숨겨져 있음`);
    check(
      (await t(`document.activeElement?.dataset?.infoLink`)) === id,
      `${id}: 닫은 뒤 연 버튼으로 포커스가 돌아오지 않음`,
    );
  }
  check(
    (await t(requests)) === before,
    "안내를 여는 동안 추가 요청이 생김(AC-1.3c)",
  );

  // 3. 문의 주소: env가 있으면 mailto, 없으면 "미정" 표시
  await t(click('[data-info-link="contact"]'));
  const contact = await t(`JSON.stringify({
    href: document.querySelector("[data-contact-email]")?.getAttribute("href") ?? null,
    missing: Boolean(document.querySelector("[data-contact-missing]")) })`);
  const c = JSON.parse(contact);
  check(
    email
      ? c.href === `mailto:${email}` && !c.missing
      : c.href === null && c.missing,
    `문의 주소 표시가 빌드 상수(${email ?? "없음"})와 다름: ${contact}`,
  );
  await t(click('[data-action="info-close"]'));

  // 4. 푸터와 안내 전체 문구 lint, PubMed 링크는 없어야 한다
  const footer = await t(`document.querySelector(".site-footer").innerText`);
  for (const v of lintCopy(footer)) check(false, `푸터: 금칙어 ${v}`);
  const ncbi = await t(
    `Boolean(document.querySelector('.site-footer a[href*="ncbi"]'))`,
  );
  check(!ncbi, "푸터에 NCBI 링크가 남아 있음");

  // 5. 입력 도중 안내를 열고 돌아오기: 입력 유지, URL·storage·cookie 0
  await t(click('[data-step="start"] button'));
  await waitFor(tab, step("input"), "입력 단계");
  await t(`document.querySelector('input[name="age"]').focus()`);
  await tab.send("Input.insertText", { text: "47" });
  await t(click('[data-info-link="privacy"]'));
  await waitFor(
    tab,
    `document.querySelector('[data-info="privacy"]')`,
    "처리방침",
  );
  await t(click('[data-action="info-close"]'));
  await waitFor(tab, `!document.querySelector("[data-info]")`, "처리방침 닫기");
  check(
    (await t(`document.querySelector('input[name="age"]')?.value`)) === "47",
    "안내를 열고 돌아오니 입력이 사라짐",
  );
  const leaks = await t(`JSON.stringify({
    path: location.pathname, search: location.search, hash: location.hash,
    local: localStorage.length, session: sessionStorage.length, cookie: document.cookie })`);
  const l = JSON.parse(leaks);
  check(
    l.path === "/" &&
      !l.search &&
      !l.hash &&
      !l.local &&
      !l.session &&
      !l.cookie,
    `안내 열기 뒤 입력 흔적: ${leaks}`,
  );
} catch (e) {
  failures.push(`${outName}: ${e.message}`);
} finally {
  await tab.close();
  server.close();
}

if (failures.length) {
  for (const m of failures) console.error(`FAIL ${m}`);
  process.exit(1);
}
console.log(`e2e-pages(${outName}): ok`);
