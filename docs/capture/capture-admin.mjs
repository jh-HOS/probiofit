// 관리자 대시보드 화면 캡처(읽기만, 저장·검수 버튼은 누르지 않는다).
// 준비: npm run build -w admin, 로컬 PostgreSQL, uv run --env-file .env python -m probiofit_backend.api
// 사용: node docs/capture/capture-admin.mjs <출력 폴더> <접미사>
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const [outDir, stamp] = process.argv.slice(2);
if (!outDir || !stamp) throw new Error("출력 폴더와 접미사가 필요합니다");
mkdirSync(outDir, { recursive: true });
const URL = process.env.ADMIN_URL ?? "http://127.0.0.1:8000/admin/";
const SCREENS = [
  ["ops", "운영 현황"],
  ["kb", "지식베이스"],
  ["display", "입력·결과·안전"],
  ["release", "검수·배포"],
  ["status", "채널·기능 플래그"],
  ["products", "제품 데이터"],
];

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, locale: "ko-KR" });
await page.goto(URL);
await page.waitForSelector("nav .nav-item");
let n = 20;
for (const [key, label] of SCREENS) {
  await page.getByRole("button", { name: label, exact: true }).click();
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(800);
  const file = `${n++}_admin-${key}_d_${stamp}.png`;
  await page.screenshot({ path: join(outDir, file) });
  console.log(`${file}\t1280×800\t관리자: ${label}`);
}
// 지식베이스: 균주 하나를 골라 현재 값·초안·이력 패널을 연다(편집·저장 안 함)
await page.getByRole("button", { name: "지식베이스", exact: true }).click();
await page.waitForLoadState("networkidle");
const row = page.locator("main table tbody tr").first();
if (await row.count()) {
  await row.click();
  await page.waitForTimeout(800);
  const file = `${n++}_admin-kb-strain_d_${stamp}.png`;
  await page.screenshot({ path: join(outDir, file) });
  console.log(`${file}\t1280×800\t관리자: 지식베이스 균주 선택`);
}
await browser.close();
