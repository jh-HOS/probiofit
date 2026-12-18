// 변천 다이어그램 HTML을 1600×900, 2배 해상도 PNG로 렌더한다.
// 사용: node docs/capture/render-evolution.mjs <출력 PNG 경로>
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium } from 'playwright';

const out = process.argv[2];
if (!out) throw new Error('출력 PNG 경로가 필요합니다');
const html = resolve(import.meta.dirname, 'evolution-diagram.html');
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 2 });
await page.goto(pathToFileURL(html).href);
await page.screenshot({ path: out, fullPage: false });
await browser.close();
console.log(out);
