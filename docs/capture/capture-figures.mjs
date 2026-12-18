// 설명서·발표자료 그림: 단계 번호 마커를 얹고 필요한 영역만 잘라 찍는다(앱 코드는 그대로, 오버레이 DOM만 주입).
// 마커 규칙은 docs/design-tokens.md. 번호 = 본문 단계 번호. 입력은 모두 가상의 예시다.
// 준비: 발행본 KB로 web 빌드. 사용: node docs/capture/capture-figures.mjs <출력 폴더> <접미사>
import { mkdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { chromium } from "playwright";
import { serveStatic } from "../../web/scripts/chrome.mjs";

const [outDir, stamp] = process.argv.slice(2);
if (!outDir || !stamp) throw new Error("출력 폴더와 접미사가 필요합니다");
mkdirSync(outDir, { recursive: true });
const root = resolve(import.meta.dirname, "../..");
const server = await serveStatic(join(root, "web/out"));
const broken = await serveStatic(join(root, "web/out"), { files: { "/kb.json": Buffer.from("{broken") } });
const ACCENT = "#c2255c";
const NO = { immunocompromised: "no", central_line: "no", hospitalized_or_acute: "no", short_bowel: "no", heart_valve: "no", recent_surgery: "no" };
const P2 = { age: "26", sex: "female", pregnancy: "none", domains: ["D1"], diet: ["lactose_sensitive"], diagnoses: ["none"], medications: ["none"], safety: NO };
const made = [];

const pick = (page, n, v) =>
  page.evaluate(([n, v]) => {
    const i = document.querySelector(`input[name="${n}"][value="${v}"]`);
    if (!i) throw new Error(`선택지 없음: ${n}=${v}`);
    if (!(i.type === "radio" && i.checked)) i.click();
  }, [n, v]);

async function start(page, origin = server.origin) {
  await page.goto(`${origin}/`);
  await page.waitForSelector('[data-step="start"] button:not([disabled])');
}
async function info(page, u = P2) {
  await start(page);
  await page.click('[data-step="start"] button');
  await page.waitForSelector('[data-step="input"]');
  await page.fill('input[name="age"]', u.age);
  await pick(page, "sex", u.sex);
  if (u.sex !== "male") await pick(page, "pregnancy", u.pregnancy);
  for (const d of u.domains) await pick(page, "domains", d);
  await page.locator("input[name=age]").blur();
}
async function health(page, u = P2) {
  await info(page, u);
  await page.click('[data-step="input"] button[type="submit"]');
  await page.waitForSelector('[data-step="health"]');
  for (const v of u.diet) await pick(page, "diet", v);
  for (const v of u.diagnoses) await pick(page, "diagnoses", v);
  for (const v of u.medications) await pick(page, "medications", v);
  for (const [k, v] of Object.entries(u.safety)) await pick(page, `safety_${k}`, v);
}
async function result(page, u = P2) {
  await health(page, u);
  await page.click('[data-step="health"] button[type="submit"]');
  await page.waitForSelector('[data-step="result"]');
  await page.evaluate(() => window.scrollTo(0, 0));
}

/** marks: [[선택자, 번호, "left"|"right"|"inside"]]. 선택자는 CSS 또는 {sel, text}. */
async function annotate(page, marks) {
  await page.evaluate(([marks, accent]) => {
    const find = (s) =>
      typeof s === "string"
        ? document.querySelector(s)
        : [...document.querySelectorAll(s.sel)].find((e) => e.textContent.includes(s.text));
    for (const [s, n, side = "right"] of marks) {
      const el = find(s);
      if (!el) throw new Error(`마커 대상 없음: ${JSON.stringify(s)}`);
      const r = el.getBoundingClientRect();
      const x = r.left + scrollX, y = r.top + scrollY, pad = 5;
      const box = document.createElement("div");
      box.dataset.mark = "";
      Object.assign(box.style, { position: "absolute", left: `${x - pad}px`, top: `${y - pad}px`, width: `${r.width + pad * 2}px`, height: `${r.height + pad * 2}px`, border: `2.5px solid ${accent}`, borderRadius: "14px", zIndex: 9999, pointerEvents: "none" });
      const dot = document.createElement("div");
      dot.dataset.mark = "";
      dot.textContent = String(n);
      const want = side === "left" ? x - pad - 32 : side === "inside" ? x + r.width - 34 : x + r.width + pad - 2;
      Object.assign(dot.style, { position: "absolute", left: `${Math.min(Math.max(2, want), innerWidth - 32)}px`, top: `${side === "inside" ? y + 4 : y - pad - 14}px`, width: "28px", height: "28px", borderRadius: "50%", background: accent, color: "#fff", font: "700 16px/28px Pretendard, sans-serif", textAlign: "center", zIndex: 10000, boxShadow: "0 0 0 2px #fff" });
      document.body.append(box, dot);
    }
  }, [marks, ACCENT]);
}
const clearMarks = (page) => page.evaluate(() => document.querySelectorAll("[data-mark]").forEach((e) => e.remove()));

/** 영역(선택자들의 합집합 + 여백)을 잘라 찍는다. 문서 전체 높이로 창을 늘려 고정 하단 탭이 겹치지 않게 한다. */
async function figure(page, name, note, selectors, { pad = 16, fullWidth = false } = {}) {
  const vp = page.viewportSize();
  const h = await page.evaluate(() => document.documentElement.scrollHeight);
  await page.setViewportSize({ width: vp.width, height: Math.max(h, vp.height) });
  const r = await page.evaluate(([sels, pad, fullWidth]) => {
    const els = sels.flatMap((s) => [...document.querySelectorAll(s)]);
    if (els.length === 0) throw new Error(`영역 없음: ${sels}`);
    const rs = els.map((e) => e.getBoundingClientRect());
    const top = Math.min(...rs.map((r) => r.top)) - pad, bottom = Math.max(...rs.map((r) => r.bottom)) + pad;
    const left = fullWidth ? 0 : Math.min(...rs.map((r) => r.left)) - pad - 34;
    const right = fullWidth ? innerWidth : Math.max(...rs.map((r) => r.right)) + pad + 34;
    return { x: Math.max(0, left), y: Math.max(0, top + scrollY), width: Math.min(innerWidth, right) - Math.max(0, left), height: bottom - top };
  }, [selectors, pad, fullWidth]);
  const file = `${name}_${stamp}.png`;
  await page.screenshot({ path: join(outDir, file), clip: r });
  await page.setViewportSize(vp);
  made.push(`${file}\t${note}`);
}
async function view(page, name, note) {
  const file = `${name}_${stamp}.png`;
  await page.screenshot({ path: join(outDir, file) });
  made.push(`${file}\t${note}`);
}

const browser = await chromium.launch();
const M = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: "ko-KR" };
const D = { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, locale: "ko-KR" };
const m = await (await browser.newContext(M)).newPage();
const d = await (await browser.newContext(D)).newPage();

// 모바일 한 화면(빠른 시작·슬라이드 흐름용)
await start(m);
await annotate(m, [['[data-step="start"] button', 1, "inside"]]);
await view(m, "F01_start-mark_m", "시작 화면, [시작하기] 마커 1");
await info(m);
await view(m, "F02_info-view_m", "정보 입력 첫 화면(입력함)");
await health(m);
await m.evaluate(() => window.scrollTo(0, 0));
await view(m, "F03_health-view_m", "현재 건강 상태 첫 화면(입력함)");
await result(m);
await view(m, "F04_result-view_m", "결과 첫 화면");

// 4장 정보 입력 (모바일 두 조각)
await info(m);
await annotate(m, [['input[name="age"]', 1], ['[data-question="sex"]', 2, "inside"], ['[data-question="pregnancy"]', 3, "inside"], ['[data-question="domains"]', 4, "inside"], ['[data-step="input"] button[type="submit"]', 5, "inside"]]);
await figure(m, "F10_info-a_m", "정보 입력 ①~③", ['[data-question="age"]', '[data-question="sex"]', '[data-question="pregnancy"]'], { fullWidth: true });
await figure(m, "F11_info-b_m", "정보 입력 ④·⑤", ['[data-question="domains"]', '[data-step="input"] button[type="submit"]'], { fullWidth: true });

// 5장 현재 건강 상태 (모바일 두 조각)
await health(m);
await annotate(m, [['[data-question="diet"]', 1, "inside"], ['[data-question="diagnoses"]', 2, "inside"], ['[data-question="medications"]', 3, "inside"], ['[data-question="recent_surgery"]', 4, "inside"], ['[data-question="safety"]', 5, "inside"], ['[data-step="health"] button[type="submit"]', 6, "inside"]]);
await figure(m, "F12_health-a_m", "건강 상태 ①~③", ['[data-question="diet"]', '[data-question="diagnoses"]', '[data-question="medications"]'], { fullWidth: true });
await figure(m, "F13_health-b_m", "건강 상태 ④~⑥", ['[data-question="recent_surgery"]', '[data-question="safety"]', '[data-step="health"] button[type="submit"]'], { fullWidth: true });

// 3장 화면 둘러보기 (모바일 첫 화면 영역 번호)
await info(m);
await annotate(m, [[".journey", 1, "right"], ['[data-step="input"] .step-heading', 2, "inside"], ['[data-question="age"]', 3, "inside"], ["nav.tab-bar", 4, "inside"]]);
await view(m, "F20_layout_m", "화면 구성 ①~④");

// 6장 결과, 7장 카드 상세 (데스크톱)
await result(d);
await annotate(d, [['[data-domain="D1"] h3, [data-domain="D1"] h2', 1, "left"], ["[data-level-label]", 2, "left"], ["details.evidence summary", 3, "left"], ['.result-tools button', 4, "right"]]);
await figure(d, "F30_result_d", "결과 ①~④", [".result-tools", '[data-domain="D1"] li:first-child'], { pad: 20 });
await clearMarks(d);
await d.locator("details.evidence summary").first().click();
await annotate(d, [["details.evidence [data-badge]", 1, "right"], ["details.evidence [data-approval-label]", 2, "right"], ["details.evidence [data-fallback] a", 3, "right"]]);
await figure(d, "F31_card-detail_d", "카드 상세 ①~③", ['[data-domain="D1"] li:first-child'], { pad: 12 });

// 8장 안내 (데스크톱 영역)
await result(d, { ...P2, age: "31", pregnancy: "pregnant" });
await figure(d, "F40_pregnant_d", "임신·수유 안내", ["[data-disclaimer]", '[data-domain="D1"] li:first-child']);
await result(d, { ...P2, safety: { ...NO, immunocompromised: "yes" } });
await figure(d, "F41_hardstop_d", "안전성 체크 '예' → 이용 불가", ["[data-disclaimer]", "[data-result]"]);
await result(d, { ...P2, domains: ["D3"] });
await figure(d, "F42_empty_d", "카드 후보 없음(콜레스테롤 관심)", ['[data-result="empty"]']);

// 9장 하단 탭, 10장 문제 해결
await start(d);
await annotate(d, [['[data-info-link="about"]', 1, "inside"], ['[data-info-link="privacy"]', 2, "inside"], ['[data-info-link="contact"]', 3, "inside"]]);
await figure(d, "F50_tabs_d", "하단 탭 ①~③", ["nav.tab-bar"], { pad: 12 });
await start(d);
await d.click('[data-step="start"] button');
await d.waitForSelector('[data-step="input"]');
await figure(d, "F60_gaps_d", "[다음] 비활성·아직 고르지 않은 항목", ["#input-gaps", '[data-step="input"] button[type="submit"]']);
await d.fill('input[name="age"]', "17");
await figure(d, "F61_minor_d", "19세 미만 안내", ['[data-question="age"]']);
await d.goto(`${broken.origin}/`);
await d.waitForSelector("[data-kb-error]");
await figure(d, "F62_kb-error_d", "데이터 오류·[다시 시도]", ["[data-kb-error]"]);

await browser.close();
server.close();
broken.close();
console.log(made.join("\n"));
