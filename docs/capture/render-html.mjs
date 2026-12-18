// HTML 시안을 정해진 크기·2배 해상도 PNG로 렌더한다.
// 사용: node docs/capture/render-html.mjs <html> <png> <폭> <높이>
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { chromium } from "playwright";

const [html, out, w, h] = process.argv.slice(2);
if (!html || !out || !w || !h) throw new Error("html png 폭 높이가 필요합니다");
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: +w, height: +h }, deviceScaleFactor: 2 });
await page.goto(pathToFileURL(resolve(html)).href);
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: out });
await browser.close();
console.log(out);
