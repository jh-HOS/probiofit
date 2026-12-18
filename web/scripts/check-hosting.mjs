// 사용법: node web/scripts/check-hosting.mjs <호스팅 origin>
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { launchChrome } from "./chrome.mjs";
import { runToResult } from "./flow.mjs";

const origin = new URL(process.argv[2]).origin;
const html = await fetch(origin);
assert.equal(html.status, 200);
const markup = await html.text();
const asset = markup.match(/<script src="(\/_next\/[^"]+\.js)"/)?.[1];
assert.ok(asset, "Next.js 스크립트 경로 누락");

for (const [path, status] of [
  ["/", 200],
  ["/kb.json", 200],
  ["/status.json", 200],
  [asset, 200],
  ["/g11-not-found", 404],
]) {
  const response = await fetch(new URL(path, origin), { redirect: "manual" });
  assert.equal(response.status, status, path);
  assert.equal(response.headers.get("x-content-type-options"), "nosniff", path);
  assert.equal(response.headers.get("x-frame-options"), "DENY", path);
  assert.equal(response.headers.get("referrer-policy"), "no-referrer", path);
  const csp = response.headers.get("content-security-policy");
  assert.ok(csp, `${path}: CSP 누락`);
  const directives = new Map(
    csp.split(";").map((rule) => rule.trim().split(/\s+(.+)/, 2)),
  );
  for (const name of [
    "default-src",
    "base-uri",
    "frame-ancestors",
    "form-action",
  ])
    assert.equal(directives.get(name), "'none'", `${path}: ${name}`);
  // 상태 파일 출처(H4) 하나만 더할 수 있다
  assert.match(
    directives.get("connect-src") ?? "",
    /^'self'(?: https:\/\/[a-z0-9.-]+(?::\d+)?)?$/,
    path,
  );
  if (path === "/status.json")
    assert.equal(response.headers.get("access-control-allow-origin"), "*");
  assert.match(
    directives.get("script-src") ?? "",
    /^'self'(?: 'sha256-[A-Za-z0-9+/]{43}=')+$/,
    path,
  );
  await response.body?.cancel();
}

const scenarios = JSON.parse(
  readFileSync(
    new URL("../../engine/golden/scenarios.json", import.meta.url),
    "utf8",
  ),
);
const tab = await launchChrome();
try {
  await tab.send("Page.enable");
  await tab.send("Page.addScriptToEvaluateOnNewDocument", {
    source: `window.g11Violations = [];
      addEventListener("securitypolicyviolation", (event) =>
        g11Violations.push(event.violatedDirective));`,
  });
  const { id, input } = scenarios.find(({ id }) => id === "p1-glucose-d2");
  await runToResult(tab, origin, input, id);
  assert.deepEqual(await tab.evaluate("g11Violations"), []);
  const blocked = await tab.evaluate(`new Promise((resolve) => {
    const script = document.createElement("script");
    script.textContent = "window.g11InlineRan = true";
    document.head.append(script);
    setTimeout(() => resolve(!window.g11InlineRan &&
      g11Violations.includes("script-src-elem")), 500);
  })`);
  assert.equal(blocked, true, "해시가 없는 인라인 스크립트 차단 미확인");
} finally {
  await tab.close();
}
console.log("G11: 응답 5개 헤더, 추천 흐름, 미허용 인라인 스크립트 차단 통과");
