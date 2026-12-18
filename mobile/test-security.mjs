// H2 앱 보안 설정(PRD §8): meta CSP·외부 탐색 차단·외부 링크는 시스템 브라우저.
// 1) 정적: 앱 public HTML마다 meta CSP 하나(첫 스크립트 전, frame-ancestors 없음, 인라인 스크립트 해시 전부
//    허용, 'unsafe-inline' 없음), Capacitor 설정에 server(url·allowNavigation·cleartext) 없음, 평문 HTTP 없음,
//    Capacitor 9.2.0 고정(아래 네이티브 동작을 소스로 확인한 버전).
// 2) 같은 엔진 브라우저(Android=Chromium, iOS=WebKit): 결과까지 CSP 위반 0, 앱 밖 링크는 https·mailto만이고
//    https는 target=_blank·noopener, 누르면 앱 화면은 그대로이고 새 창으로만 나감. 외부 iframe·fetch·
//    인라인 스크립트는 CSP가 막고 요청이 나가지 않음.
// 네이티브 몫(시뮬레이터 미검증): allowNavigation이 비면 앱 밖 최상위 탐색과 새 창을 시스템 브라우저로 넘긴다.
// Android Bridge.launchIntent(ACTION_VIEW), iOS WebViewDelegationHandler decidePolicyFor·createWebViewWith
// (UIApplication.shared.open). iOS는 하위 프레임 외부 탐색을 허용하므로 frame-src를 CSP(default-src)로 막는다.
// 사용법: 동기화 후 mobile 폴더에서 node test-security.mjs (npm run test:security)
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { chromium, webkit } from "playwright";
import { inlineHashes, metaCspRe } from "../web/scripts/csp.mjs";
import { openApp, toResult } from "./app-page.mjs";

const require = createRequire(import.meta.url);
const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const { input } = json("../engine/golden/scenarios.json").find(
  (s) => s.id === "p1-glucose-d2",
);
const PROBE = "https://example.com/";

// --- 정적 검사 ---
// 플러그인의 shouldOverrideLoad는 allowNavigation보다 먼저 평가되므로 탐색을 가로챌 의존성이 없어야 한다
const deps = Object.keys(json("package.json").dependencies).sort();
const CAP = ["android", "cli", "core", "ios"];
assert.deepEqual(
  deps,
  CAP.map((n) => `@capacitor/${n}`),
  "추가 의존성",
);
for (const name of CAP) {
  const pkg = require(`@capacitor/${name}/package.json`);
  assert.equal(pkg.version, "9.2.0", `@capacitor/${name}`);
}
for (const platform of ["android", "ios"]) {
  process.env.PROBIOFIT_PLATFORM = platform;
  delete require.cache[require.resolve("./capacitor.config.js")];
  assert(!("server" in require("./capacitor.config.js")), "config server");
}
const platforms = [
  ["android", "android/app/src/main/assets", chromium],
  ["ios", "ios/App/App", webkit],
];
for (const [platform, assets] of platforms) {
  const cfg = json(join(assets, "capacitor.config.json"));
  assert(!("server" in cfg), `${platform} 네이티브 설정에 server`);
  assert.equal(cfg.webDir, `../dist/channels/${platform}`);
}
const manifestXml = readFileSync(
  "android/app/src/main/AndroidManifest.xml",
  "utf8",
);
assert(!/usesCleartextTraffic="true"/.test(manifestXml), "평문 HTTP 허용");
assert(!/networkSecurityConfig/.test(manifestXml), "network_security_config");
const plist = readFileSync("ios/App/App/Info.plist", "utf8");
assert(
  !/NSAppTransportSecurity|NSAllowsArbitraryLoads/.test(plist),
  "iOS ATS 예외",
);

function checkMetaCsp(dir) {
  const files = readdirSync(dir, { recursive: true }).filter((f) =>
    f.endsWith(".html"),
  );
  assert(files.length >= 2, `${dir}: HTML 없음`);
  // 상태 파일 출처(H4)만 더한다: 빌드 manifest의 status_url
  const status = json(join(dir, "build-manifest.json")).status_url;
  const connect = `'self'${status ? ` ${new URL(status).origin}` : ""}`;
  for (const f of files) {
    const html = readFileSync(join(dir, f), "utf8");
    const metas = [...html.matchAll(metaCspRe())];
    assert.equal(metas.length, 1, `${f}: meta CSP ${metas.length}개`);
    const first = html.search(/<script\b/i);
    assert(first < 0 || metas[0].index < first, `${f}: meta가 스크립트 뒤`);
    const pairs = metas[0][1]
      .split(";")
      .map((r) => r.trim().split(/\s+(.+)/, 2));
    const rules = new Map(pairs);
    assert.equal(rules.size, pairs.length, `${f}: 지시어 중복`);
    for (const name of ["default-src", "base-uri", "form-action"])
      assert.equal(rules.get(name), "'none'", `${f}: ${name}`);
    assert.equal(rules.get("connect-src"), connect, f);
    assert(!rules.has("frame-ancestors"), `${f}: meta에 frame-ancestors`);
    const script = rules.get("script-src") ?? "";
    assert.match(script, /^'self'(?: 'sha256-[A-Za-z0-9+/]{43}=')*$/, f);
    for (const h of inlineHashes(html))
      assert(script.includes(h), `${f}: 인라인 스크립트 ${h} 미허용`);
  }
  return files.length;
}

// --- 브라우저 검사 ---
async function probe(page) {
  return page.evaluate(async (url) => {
    const frame = document.createElement("iframe");
    frame.src = url;
    document.body.append(frame);
    const fetched = await fetch(url).then(
      () => "응답",
      () => "차단",
    );
    const s = document.createElement("script");
    s.textContent = "window.__inlineRan = true";
    document.head.append(s);
    await new Promise((r) => setTimeout(r, 500));
    frame.remove();
    return { fetched, inlineRan: window.__inlineRan === true };
  }, PROBE);
}

for (const [platform, assets, engine] of platforms) {
  const dir = join(assets, "public");
  const htmlCount = checkMetaCsp(dir);
  const app = await openApp(engine, dir);
  try {
    const { page, context, errors, external, server } = app;
    await toResult(page, server.origin, input);
    const violations = () => page.evaluate(() => window.__cspViolations);
    assert.deepEqual(await violations(), [], "정상 흐름에서 CSP 위반");

    const links = await page.$$eval("a[href]", (as) =>
      as.map((a) => ({
        href: a.href,
        target: a.target,
        rel: a.rel.split(/\s+/),
      })),
    );
    const outside = links.filter(
      (l) => new URL(l.href).origin !== server.origin,
    );
    const web = outside.filter((l) => l.href.startsWith("https:"));
    assert(web.length > 0, "앱 밖 https 링크 없음(검사 대상 없음)");
    for (const l of outside) {
      assert(/^(https|mailto):/.test(l.href), `허용 안 된 스킴: ${l.href}`);
      if (l.href.startsWith("mailto:")) continue;
      assert.equal(l.target, "_blank", l.href);
      assert(["noopener", "noreferrer"].every((r) => l.rel.includes(r)));
    }

    // 앱 화면 유지는 브라우저 기준(target·클릭 처리). 네이티브의 시스템 브라우저 이관은 시뮬레이터 몫
    const before = page.url();
    const { href } = web[0];
    const [popup] = await Promise.all([
      context.waitForEvent("page"),
      page.locator("a[href]").nth(links.indexOf(web[0])).click(),
    ]);
    await popup.close();
    assert.equal(page.url(), before, "외부 링크가 앱 화면을 이동시킴");
    await page.locator('[data-step="result"]').waitFor();
    assert.deepEqual(external, [href], "링크 외 외부 요청");

    const r = await probe(page);
    assert.equal(r.fetched, "차단", "외부 fetch");
    assert.equal(r.inlineRan, false, "미허용 인라인 스크립트 실행");
    const seen = await violations();
    for (const d of [/^frame-src$/, /^connect-src$/, /^script-src(-elem)?$/])
      assert(
        seen.some((v) => d.test(v)),
        `CSP 위반 ${d} 없음: ${seen.join(",")}`,
      );
    assert.deepEqual(external, [href], "CSP가 막은 요청이 나감");
    // 다른 HTML의 인라인 스크립트 해시도 실제 엔진에서 확인한다
    for (const path of ["/404.html", "/_not-found.html"]) {
      await page.goto(server.origin + path);
      await page.waitForLoadState("load");
      assert.deepEqual(await violations(), [], `${path} CSP 위반`);
    }
    assert.deepEqual(external, [href], "404 화면 외부 요청");
    assert.deepEqual(errors, []);
    console.log(
      `${platform} ${engine.name()} ${app.browser.version()}: HTML ${htmlCount}개 meta CSP, 앱 밖 링크 ${outside.length}개, 새 창 1회, 위반 ${seen.join("·")}`,
    );
  } finally {
    await app.close();
  }
}
