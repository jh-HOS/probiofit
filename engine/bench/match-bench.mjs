// 매칭 시간 측정(SESSION_PLAN F9, PRD NFR-5: 매칭 ≤ 100ms, Lighthouse 모바일 프리셋의 CPU 4배 감속 조건).
// 데스크톱 headless Chrome에 DevTools 프로토콜로 CPU 4배 감속만 건 프록시 측정이다(네트워크 감속·모바일
// 기기·WebView 엔진은 아님). 실기기 확인은 J1. 페이지 안에서 performance.now로 recommend만 잰다.
// 의존성 없음: 엔진 .ts는 node의 stripTypeScriptTypes(Node ≥ 22.13)로 타입만 지워 서빙한다.
// 실행: npm run bench -w engine  (Chrome 경로가 다르면 env CHROME_PATH). CI에서는 돌리지 않는다.

import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { stripTypeScriptTypes } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { stressKb } from "./stress-kb.mjs";

const ENGINE = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const CPU_SLOWDOWN = Number(process.env.BENCH_CPU_SLOWDOWN ?? 4); // 1이면 감속 없음(대조용)
const RUNS = 200;
const BUDGET_MS = 100;
const TIMEOUT_MS = 120_000;

const golden = JSON.parse(readFileSync(join(ENGINE, "golden/kb.json"), "utf8"));
const scenarios = JSON.parse(
  readFileSync(join(ENGINE, "golden/scenarios.json"), "utf8"),
);
const stress = stressKb(golden);
const kbs = { golden, stress };
const input = (id) => scenarios.find((s) => s.id === id).input;
const all4 = { ...input("p2-bowel-d1"), domains: ["D1", "D2", "D3", "D4"] };
const preg4 = { ...all4, pregnancy: "pregnant" };
const cases = [
  ["골든 KB, P2(D1) 기준선", "golden", input("p2-bowel-d1")],
  ["스트레스 KB, P2(D1)", "stress", input("p2-bowel-d1")],
  ["스트레스 KB, D1~D4 전부", "stress", all4],
  ["스트레스 KB, 임신 D1~D4(카드 안내만)", "stress", preg4],
];

const page = `<!doctype html><meta charset="utf-8"><script type="module">
try {
  const { recommend } = await import("/src/recommend.ts");
  const kbs = {};
  for (const k of ${JSON.stringify(Object.keys(kbs))}) kbs[k] = await (await fetch("/kb/" + k)).json();
  const out = [];
  for (const [name, kb, input] of ${JSON.stringify(cases)}) {
    const t0 = performance.now(); recommend(kbs[kb], input); const first = performance.now() - t0;
    const ts = [];
    for (let i = 0; i < ${RUNS}; i++) { const s = performance.now(); recommend(kbs[kb], input); ts.push(performance.now() - s); }
    ts.sort((a, b) => a - b);
    const r = recommend(kbs[kb], input);
    out.push({ name, first, median: ts[ts.length >> 1], p95: ts[Math.floor(ts.length * 0.95)], max: ts.at(-1),
      cards: r.cards.length, products: r.products.length, empty: r.empty_reason ?? "-" });
  }
  window.__result = { out };
} catch (e) { window.__result = { error: String(e?.stack ?? e) }; }
</script>`;

const server = createServer((req, res) => {
  const url = req.url ?? "";
  if (url === "/") return res.end(page);
  const kb = /^\/kb\/(\w+)$/.exec(url)?.[1];
  if (kb && kb in kbs) return res.end(JSON.stringify(kbs[kb]));
  const m = /^\/src\/([\w-]+\.ts)$/.exec(url);
  if (!m) return res.writeHead(404).end();
  const js = stripTypeScriptTypes(
    readFileSync(join(ENGINE, "src", m[1]), "utf8"),
  );
  res.writeHead(200, { "content-type": "text/javascript" }).end(js);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const origin = `http://127.0.0.1:${server.address().port}`;

const chromePath =
  process.env.CHROME_PATH ??
  {
    win32: "C:/Program Files/Google/Chrome/Application/chrome.exe",
    darwin: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  }[process.platform] ??
  "google-chrome";
const profile = mkdtempSync(join(tmpdir(), "pbf-bench-"));
let chrome;
const deadline = setTimeout(() => {
  console.error(`시간 초과(${TIMEOUT_MS}ms)`);
  chrome?.kill();
  process.exit(2);
}, TIMEOUT_MS);

try {
  chrome = spawn(chromePath, [
    "--headless=new",
    "--remote-debugging-port=0",
    `--user-data-dir=${profile}`,
    "--no-first-run",
    "about:blank",
  ]);
  const port = await new Promise((ok, fail) => {
    let buf = "";
    chrome.stderr.on("data", (d) => {
      buf += d;
      const m = /DevTools listening on ws:\/\/[^:]+:(\d+)\//.exec(buf);
      if (m) ok(m[1]);
    });
    const failed = () => fail(new Error(`Chrome 실행 실패: ${chromePath}`));
    chrome.on("error", failed);
    chrome.on("exit", failed);
  });
  const targets = await (
    await fetch(`http://127.0.0.1:${port}/json/list`)
  ).json();
  const ws = new WebSocket(
    targets.find((t) => t.type === "page").webSocketDebuggerUrl,
  );
  const pending = new Map();
  const dead = new Promise((_, fail) => {
    const bye = () => {
      const err = new Error("DevTools 연결 끊김");
      for (const [, p] of pending) p.fail(err);
      fail(err);
    };
    ws.addEventListener("close", bye);
    ws.addEventListener("error", bye);
  });
  dead.catch(() => {});
  await Promise.race([
    new Promise((r) => ws.addEventListener("open", r, { once: true })),
    dead,
  ]);
  ws.addEventListener("message", (e) => {
    const msg = JSON.parse(e.data);
    pending.get(msg.id)?.ok(msg);
    pending.delete(msg.id);
  });
  let seq = 0;
  const send = (method, params = {}) =>
    new Promise((ok, fail) => {
      const id = ++seq;
      pending.set(id, { ok, fail });
      ws.send(JSON.stringify({ id, method, params }));
    });

  // 감속을 먼저 걸고 이동한다: 모듈 로드·측정 전체가 감속 아래에서 돈다
  await send("Emulation.setCPUThrottlingRate", { rate: CPU_SLOWDOWN });
  await send("Page.navigate", { url: `${origin}/` });
  let result = null;
  while (!result) {
    await new Promise((r) => setTimeout(r, 500));
    const r = await send("Runtime.evaluate", {
      expression: "JSON.stringify(window.__result ?? null)",
      returnByValue: true,
    });
    result = JSON.parse(r.result?.result?.value ?? "null");
  }
  if (result.error) throw new Error(`페이지 오류: ${result.error}`);
  const v = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
  const f = (n) => n.toFixed(2).padStart(7);
  console.log(
    `${v.Browser}, CPU ${CPU_SLOWDOWN}배 감속(프록시), 반복 ${RUNS}회, 예산 ${BUDGET_MS}ms (단위 ms)`,
  );
  console.log("   첫 호출   중앙값    p95      최대   카드 제품  빈결과  경우");
  for (const r of result.out)
    console.log(
      `${f(r.first)} ${f(r.median)} ${f(r.p95)} ${f(r.max)}  ${String(r.cards).padStart(3)} ${String(r.products).padStart(3)}  ${r.empty.padEnd(16)} ${r.name}`,
    );
  // 판정: 첫 호출(사용자가 겪는 한 번의 매칭)과 p95. 최대는 GC·OS 스케줄링 튐이 섞여 참고로만 출력한다
  const worst = Math.max(...result.out.map((r) => Math.max(r.first, r.p95)));
  const peak = Math.max(...result.out.map((r) => r.max));
  const pass = worst <= BUDGET_MS;
  console.log(
    `${pass ? "통과" : "초과"}: 첫 호출·p95 중 최악 ${worst.toFixed(2)}ms (참고: 반복 최대 ${peak.toFixed(2)}ms)`,
  );
  process.exitCode = pass ? 0 : 1;
  ws.close();
} finally {
  clearTimeout(deadline);
  chrome?.kill();
  server.close();
  await new Promise((r) => setTimeout(r, 500));
  try {
    rmSync(profile, { recursive: true, force: true, maxRetries: 3 });
  } catch (e) {
    console.warn(`임시 프로필 삭제 실패(측정 결과와 무관): ${e.message}`);
  }
}
