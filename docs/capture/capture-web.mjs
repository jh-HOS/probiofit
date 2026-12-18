// 사용설명서·발표자료용 웹 화면 캡처. 앱 코드는 바꾸지 않고 빌드 산출물(web/out)만 서빙한다.
// 준비: PROBIOFIT_KB=<절대경로>/kb/published/kb.json npm run build -w web
// 사용: node docs/capture/capture-web.mjs <출력 폴더> <접미사(생성 일시)>
// 데스크톱 1280×800, 모바일 390×844, deviceScaleFactor 2. 입력값은 모두 가상의 예시다.
import { mkdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { chromium } from "playwright";
import { serveStatic } from "../../web/scripts/chrome.mjs";

const [outDir, stamp] = process.argv.slice(2);
if (!outDir || !stamp) throw new Error("출력 폴더와 접미사가 필요합니다");
mkdirSync(outDir, { recursive: true });
const root = resolve(import.meta.dirname, "../..");
const server = await serveStatic(join(root, "web/out"));
const failKb = await serveStatic(join(root, "web/out"), {
  files: { "/kb.json": Buffer.from("{broken") },
});

const VIEWPORTS = {
  d: { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 },
  m: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
};
const NO = { immunocompromised: "no", central_line: "no", hospitalized_or_acute: "no", short_bowel: "no", heart_valve: "no", recent_surgery: "no" };
// 가상 사용자: 26세 여성, 장 건강 관심(페르소나 P2 기반)
const P2 = { age: "26", sex: "female", pregnancy: "none", domains: ["D1"], diet: ["lactose_sensitive"], diagnoses: ["none"], medications: ["none"], safety: NO };
const MULTI = { ...P2, age: "54", sex: "male", domains: ["D1", "D2"], diet: ["general"], diagnoses: ["diabetes"], medications: ["glucose_lowering"] };
const PREG = { ...P2, age: "31", pregnancy: "pregnant" };
const STOP = { ...P2, safety: { ...NO, immunocompromised: "yes" } };

const shots = [];
async function shot(page, name, where, note, full = false) {
  const file = `${name}_${stamp}.png`;
  // 전체 페이지는 창 높이를 문서 높이로 늘려 찍는다. fullPage는 고정 하단 탭이 중간에 찍힌다.
  await tall(page, full, () => page.screenshot({ path: join(outDir, file) }));
  shots.push({ file, where, note });
}
async function tall(page, on, fn) {
  const vp = page.viewportSize();
  if (on) {
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.setViewportSize({ width: vp.width, height: Math.max(h, vp.height) });
  }
  try {
    return await fn();
  } finally {
    if (on) await page.setViewportSize(vp);
  }
}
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
async function toInput(page) {
  await page.click('[data-step="start"] button');
  await page.waitForSelector('[data-step="input"]');
}
async function fillInfo(page, u) {
  await page.fill('input[name="age"]', u.age);
  await pick(page, "sex", u.sex);
  if (u.sex !== "male") await pick(page, "pregnancy", u.pregnancy);
  for (const d of u.domains) await pick(page, "domains", d);
}
async function fillHealth(page, u) {
  for (const v of u.diet) await pick(page, "diet", v);
  for (const v of u.diagnoses) await pick(page, "diagnoses", v);
  for (const v of u.medications) await pick(page, "medications", v);
  for (const [k, v] of Object.entries(u.safety)) await pick(page, `safety_${k}`, v);
}
async function toResult(page, u) {
  await start(page);
  await toInput(page);
  await fillInfo(page, u);
  await page.click('[data-step="input"] button[type="submit"]');
  await page.waitForSelector('[data-step="health"]');
  await fillHealth(page, u);
  await page.click('[data-step="health"] button[type="submit"]');
  await page.waitForSelector('[data-step="result"]');
  await page.evaluate(() => window.scrollTo(0, 0));
}

const browser = await chromium.launch();
for (const [v, opts] of Object.entries(VIEWPORTS)) {
  const ctx = await browser.newContext({ ...opts, locale: "ko-KR" });
  const page = await ctx.newPage();
  const size = `${opts.viewport.width}×${opts.viewport.height}`;

  await start(page);
  await shot(page, `01_start_${v}`, size, "시작 화면");
  await toInput(page);
  await shot(page, `02_info-empty_${v}`, size, "정보 입력(빈 상태)", true);
  await page.locator("#input-gaps").scrollIntoViewIfNeeded();
  await shot(page, `03_info-required_${v}`, size, "정보 입력: 필수 항목이 남아 [다음]이 비활성");
  await page.fill('input[name="age"]', "17");
  await shot(page, `04_info-minor_${v}`, size, "정보 입력: 19세 미만 안내");
  await fillInfo(page, P2);
  await shot(page, `05_info-filled_${v}`, size, "정보 입력 완료(가상 26세 여성, 장 건강)", true);
  await page.click('[data-step="input"] button[type="submit"]');
  await page.waitForSelector('[data-step="health"]');
  await shot(page, `06_health-empty_${v}`, size, "현재 건강 상태(빈 상태)", true);
  await fillHealth(page, P2);
  await shot(page, `07_health-filled_${v}`, size, "현재 건강 상태 입력 완료", true);
  await page.click('[data-step="health"] button[type="submit"]');
  await page.waitForSelector('[data-step="result"]');
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot(page, `08_result-top_${v}`, size, "결과 화면 첫 화면");
  await shot(page, `09_result-full_${v}`, size, "결과 화면 전체", true);
  const det = page.locator("details.evidence").first();
  if (await det.count()) {
    await det.locator("summary").click();
    const card = det.locator("xpath=ancestor::li[1]");
    await tall(page, true, () =>
      card.screenshot({ path: join(outDir, `10_card-detail_${v}_${stamp}.png`) }),
    );
    shots.push({ file: `10_card-detail_${v}_${stamp}.png`, where: size, note: "균주 카드 상세 펼침" });
  }

  await toResult(page, MULTI);
  await shot(page, `11_result-multi_${v}`, size, "결과: 관심 영역 2개(가상 54세 남성, 혈당약 복용)", true);
  await toResult(page, PREG);
  await shot(page, `12_result-pregnant_${v}`, size, "결과: 임신 중 선택 시 안내", true);
  await toResult(page, { ...P2, domains: ["D3"] });
  await shot(page, `16_result-empty-d3_${v}`, size, "결과: 콜레스테롤 관심만 선택(카드 후보 없음)", true);
  await toResult(page, STOP);
  await shot(page, `13_result-hardstop_${v}`, size, "결과: 안전성 체크 '예' → 이용 불가 안내", true);

  for (const id of ["about", "privacy", "contact"]) {
    await start(page);
    await page.click(`[data-info-link="${id}"]`);
    await page.waitForSelector(`[data-info="${id}"]`);
    await shot(page, `14_info-${id}_${v}`, size, `하단 탭: ${id}`, true);
  }

  await page.goto(`${failKb.origin}/`);
  await page.waitForSelector("[data-kb-error], [role=alert]");
  await shot(page, `15_kb-error_${v}`, size, "데이터를 불러오지 못한 화면(손상된 kb.json 주입)");
  await ctx.close();
}
await browser.close();
server.close();
failKb.close();
for (const s of shots) console.log(`${s.file}\t${s.where}\t${s.note}`);
