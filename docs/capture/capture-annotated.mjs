// 번호 마커를 얹은 캡처(설명서 절차·슬라이드용). 페이지에 오버레이 DOM만 주입하고 앱 코드는 바꾸지 않는다.
// 마커: 강조색 원형 번호 + 대상 영역 둥근 사각 테두리(docs/design-tokens.md). 번호 = 본문 단계 번호.
// 사용: node docs/capture/capture-annotated.mjs <출력 폴더> <접미사>
import { mkdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { chromium } from "playwright";
import { serveStatic } from "../../web/scripts/chrome.mjs";

const [outDir, stamp] = process.argv.slice(2);
if (!outDir || !stamp) throw new Error("출력 폴더와 접미사가 필요합니다");
mkdirSync(outDir, { recursive: true });
const root = resolve(import.meta.dirname, "../..");
const server = await serveStatic(join(root, "web/out"));
const ACCENT = "#c2255c";
const NO = { immunocompromised: "no", central_line: "no", hospitalized_or_acute: "no", short_bowel: "no", heart_valve: "no", recent_surgery: "no" };

const pick = (page, n, v) =>
  page.evaluate(([n, v]) => {
    const i = document.querySelector(`input[name="${n}"][value="${v}"]`);
    if (!(i.type === "radio" && i.checked)) i.click();
  }, [n, v]);

async function info(page) {
  await page.goto(`${server.origin}/`);
  await page.click('[data-step="start"] button:not([disabled])');
  await page.waitForSelector('[data-step="input"]');
  await page.fill('input[name="age"]', "26");
  await pick(page, "sex", "female");
  await pick(page, "pregnancy", "none");
  await pick(page, "domains", "D1");
  await page.locator("input[name=age]").blur();
}
async function result(page) {
  await info(page);
  await page.click('[data-step="input"] button[type="submit"]');
  await page.waitForSelector('[data-step="health"]');
  for (const [n, v] of [["diet", "lactose_sensitive"], ["diagnoses", "none"], ["medications", "none"]]) await pick(page, n, v);
  for (const k of Object.keys(NO)) await pick(page, `safety_${k}`, "no");
  await page.click('[data-step="health"] button[type="submit"]');
  await page.waitForSelector('[data-step="result"]');
  await page.evaluate(() => window.scrollTo(0, 0));
}

/** marks: [[CSS 선택자 또는 {text}, 번호, 마커 위치 "left"|"right"]] */
async function annotate(page, marks) {
  await page.evaluate(([marks, accent]) => {
    const find = (s) =>
      typeof s === "string"
        ? document.querySelector(s)
        : [...document.querySelectorAll(s.sel)].find((e) => e.textContent.includes(s.text));
    for (const [s, n, side] of marks) {
      const el = find(s);
      if (!el) throw new Error(`마커 대상 없음: ${JSON.stringify(s)}`);
      const r = el.getBoundingClientRect();
      const x = r.left + scrollX, y = r.top + scrollY, pad = 5;
      const box = document.createElement("div");
      Object.assign(box.style, { position: "absolute", left: `${x - pad}px`, top: `${y - pad}px`, width: `${r.width + pad * 2}px`, height: `${r.height + pad * 2}px`, border: `2.5px solid ${accent}`, borderRadius: "14px", zIndex: 9999, pointerEvents: "none" });
      const dot = document.createElement("div");
      dot.textContent = String(n);
      const left = side === "left" ? x - pad - 30 : x + r.width + pad - 2;
      Object.assign(dot.style, { position: "absolute", left: `${Math.min(Math.max(2, left), innerWidth - 32)}px`, top: `${y - pad - 14}px`, width: "28px", height: "28px", borderRadius: "50%", background: accent, color: "#fff", font: "700 16px/28px Pretendard, sans-serif", textAlign: "center", zIndex: 10000, boxShadow: "0 0 0 2px #fff" });
      document.body.append(box, dot);
    }
  }, [marks, ACCENT]);
}
async function full(page, path) {
  const vp = page.viewportSize();
  const h = await page.evaluate(() => document.documentElement.scrollHeight);
  await page.setViewportSize({ width: vp.width, height: h });
  await page.screenshot({ path });
  await page.setViewportSize(vp);
}

const browser = await chromium.launch();
const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: "ko-KR" });
await info(mobile);
await annotate(mobile, [
  ['input[name="age"]', 1, "right"],
  [{ sel: "fieldset, .q, section div", text: "성별" }, 2, "right"],
  [{ sel: "fieldset, .q, section div", text: "임신·수유" }, 3, "right"],
  [{ sel: "fieldset, .q, section div", text: "관심 영역(" }, 4, "right"],
  ['[data-step="input"] button[type="submit"]', 5, "right"],
]);
await full(mobile, join(outDir, `A05_info-steps_m_${stamp}.png`));

const desk = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, locale: "ko-KR" });
await result(desk);
await annotate(desk, [
  ['[data-domain="D1"] h3, [data-domain="D1"] h2', 1, "left"],
  ["[data-level-label]", 2, "left"],
  ["details.evidence summary", 3, "left"],
]);
await desk.screenshot({ path: join(outDir, `A08_result-marked_d_${stamp}.png`) });
await browser.close();
server.close();
console.log("ok");
