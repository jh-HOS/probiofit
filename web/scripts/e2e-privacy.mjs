// J4 완료 확인: NFR-2(URL·storage·cookie에 입력값 0)와 NFR-3(분석·텔레메트리·에러 트래킹 0, 제3자 스크립트 0).
// 1) 번들 검사: 런타임 의존성 허용 목록, HTML의 외부 자원 참조 0, 산출물에 분석·에러 트래킹 서명 0.
// 2) E2E: 빌드 산출물(기본 web/out, 인자로 다른 폴더)을 headless Chrome으로 열고 문서 시작 전에
//    저장 API(Storage·cookie·IndexedDB·CacheStorage·서비스 워커·sendBeacon·window.name)와 history 호출을
//    기록한다. 결과 단계까지 입력한 뒤 저장 API 호출 0, history 호출은 "/" 유지·입력값 없음,
//    URL·storage·cookie(CDP 포함)·IndexedDB·캐시·서비스 워커가 비어 있는지 본다.
//    같은 동안 모든 요청과 파싱된 스크립트의 출처가 서빙 출처뿐인지 본다(제3자 0).
// 입력 후 네트워크 0은 J2 몫이고, 여기서는 출처만 본다.

import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { launchChrome, serveStatic, waitFor } from "./chrome.mjs";
import { runToResult, step } from "./flow.mjs";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const out = resolve(web, process.argv[2] ?? "out");
const failures = [];
const check = (ok, msg) => {
  if (!ok) failures.push(msg);
};

// ---------- 1. 번들 검사(NFR-3) ----------

// 런타임 의존성은 이 목록만. 늘리려면 NFR-3 검토 후 여기에 추가한다(fail-closed).
const RUNTIME_DEPS = ["@probiofit/engine", "next", "react", "react-dom"];
for (const pkg of ["web", "engine"]) {
  const deps = Object.keys(
    JSON.parse(readFileSync(resolve(web, "..", pkg, "package.json"), "utf8"))
      .dependencies ?? {},
  );
  const extra = deps.filter((d) => !RUNTIME_DEPS.includes(d));
  check(
    extra.length === 0,
    `${pkg} 런타임 의존성 허용 목록 밖: ${extra.join(", ")}`,
  );
}

// 분석·텔레메트리·에러 트래킹·세션 녹화 도구의 도메인·SDK 서명(대소문자 무시).
const TRACKERS = [
  /google-analytics\.com|googletagmanager\.com|\bgtag\(|\bdataLayer\b/i,
  /sentry\.io|@sentry\/|Sentry\.init/i,
  /datadoghq|DD_RUM|nr-data\.net|newrelic/i,
  /cdn\.segment\.com|api\.segment\.io|mixpanel|amplitude\.com|posthog/i,
  /hotjar|clarity\.ms|fullstory|logrocket|plausible\.io|bugsnag|rollbar/i,
  /_vercel\/(insights|speed-insights)|va\.vercel-scripts|cloudflareinsights/i,
  /\bsendBeacon\b/,
];
function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}
const urlOf = (p) => `/${relative(out, p).split(sep).join("/")}`;
const files = walk(out).filter((p) => /\.(js|html|txt|json|css)$/.test(p));
for (const f of files) {
  const text = readFileSync(f, "utf8");
  for (const re of TRACKERS) {
    const m = re.exec(text);
    if (m) failures.push(`분석·추적 서명 "${m[0]}": ${urlOf(f)}`);
  }
  if (!f.endsWith(".html")) continue;
  // 자원을 불러오는 속성은 같은 출처 경로만(절대 URL·프로토콜 상대 URL 금지).
  for (const m of text.matchAll(
    /<(script|link|img|iframe|source|embed|object)\b[^>]*?\s(src|href|data|srcset)="([^"]*)"/gi,
  )) {
    const tag = m[1].toLowerCase();
    if (tag === "link" && /rel="(canonical|alternate)"/.test(m[0])) continue;
    if (!/^\/(?!\/)/.test(m[3]))
      failures.push(`외부 자원 참조 <${tag} ${m[2]}="${m[3]}">: ${urlOf(f)}`);
  }
  if (/<iframe\b/i.test(text)) failures.push(`iframe: ${urlOf(f)}`);
}

// ---------- 2. E2E(NFR-2·NFR-3) ----------

// 문서마다 페이지 스크립트보다 먼저 실행돼 저장 API·history 호출을 window.__j4에 기록한다.
const HOOK = `(() => {
  const log = (window.__j4 = []);
  const str = (a) => { try { return JSON.stringify(a); } catch { return String(a); } };
  const wrap = (obj, name, kind) => {
    const orig = obj?.[name];
    if (typeof orig !== "function") return;
    obj[name] = function (...args) { log.push({ kind, args: str(args) }); return orig.apply(this, args); };
  };
  wrap(Storage.prototype, "setItem", "storage");
  wrap(History.prototype, "pushState", "history");
  wrap(History.prototype, "replaceState", "history");
  wrap(IDBFactory.prototype, "open", "indexedDB");
  wrap(globalThis.CacheStorage?.prototype, "open", "caches");
  wrap(globalThis.ServiceWorkerContainer?.prototype, "register", "serviceWorker");
  wrap(Navigator.prototype, "sendBeacon", "beacon");
  const cookie = Object.getOwnPropertyDescriptor(Document.prototype, "cookie");
  Object.defineProperty(Document.prototype, "cookie", {
    configurable: true, get() { return cookie.get.call(this); },
    set(v) { log.push({ kind: "cookie", args: str(v) }); cookie.set.call(this, v); } });
  const name = Object.getOwnPropertyDescriptor(window, "name");
  Object.defineProperty(window, "name", {
    configurable: true, get() { return name.get.call(this); },
    set(v) { log.push({ kind: "window.name", args: str(v) }); name.set.call(this, v); } });
})();`;

const golden = JSON.parse(
  readFileSync(resolve(web, "../engine/golden/scenarios.json"), "utf8"),
);
// 결과 화면(p1)과 즉시 중단 화면(HS 여러 개 + 임신)을 지난다. 나이는 흔하지 않은 값으로 바꾼다.
const SCENARIOS = [
  { id: "p1-glucose-d2", age: 73 },
  { id: "hs-multi-with-pregnancy", age: 41 },
].map(({ id, age }) => ({
  id,
  input: { ...golden.find((s) => s.id === id).input, age },
}));
/** 저장·URL에 나오면 안 되는 입력 흔적(선택값 코드와 나이). */
const tokensOf = (input) =>
  [
    String(input.age),
    input.sex,
    input.pregnancy,
    ...input.diagnoses,
    ...input.medications,
    ...input.diet,
    ...input.domains,
  ].filter((t) => t && t !== "none");

const STATE = `(async () => JSON.stringify({
  href: location.href, name: window.name, cookie: document.cookie,
  local: Object.entries(localStorage), session: Object.entries(sessionStorage),
  idb: (await indexedDB.databases()).map((d) => d.name),
  caches: await caches.keys(),
  sw: (await navigator.serviceWorker.getRegistrations()).length,
  log: window.__j4 ?? null }))()`;

const server = await serveStatic(out);
const tab = await launchChrome();
const requests = [];
const scripts = [];
try {
  await tab.send("Page.enable");
  await tab.send("Page.addScriptToEvaluateOnNewDocument", { source: HOOK });
  await tab.send("Network.enable");
  await tab.send("Debugger.enable");
  tab.on("Network.requestWillBeSent", (p) => requests.push(p.request.url));
  tab.on("Debugger.scriptParsed", (p) => scripts.push(p.url));

  for (const { id, input } of SCENARIOS) {
    await runToResult(tab, server.origin, input, id);
    await waitFor(tab, step("result"), `${id}: 결과`);
    const s = JSON.parse(await tab.evaluate(STATE));
    const tokens = tokensOf(input);
    check(s.log !== null, `${id}: 저장 API 기록 훅이 설치되지 않음`);
    const writes = (s.log ?? []).filter((e) => e.kind !== "history");
    check(
      writes.length === 0,
      `${id}: 저장 API 호출 ${JSON.stringify(writes)}`,
    );
    for (const e of (s.log ?? []).filter((x) => x.kind === "history")) {
      const [, , url] = JSON.parse(e.args);
      const path = url == null ? "/" : new URL(url, server.origin).pathname;
      const search = url == null ? "" : new URL(url, server.origin).search;
      const leaked = tokens.filter((t) => e.args.includes(`"${t}"`));
      check(
        path === "/" && search === "" && leaked.length === 0,
        `${id}: history 호출에 입력 흔적 ${e.args.slice(0, 200)}`,
      );
    }
    check(
      s.href === `${server.origin}/`,
      `${id}: 결과 단계 URL이 "/"가 아님: ${s.href}`,
    );
    check(
      s.name === "" &&
        s.cookie === "" &&
        s.local.length === 0 &&
        s.session.length === 0 &&
        s.idb.length === 0 &&
        s.caches.length === 0 &&
        s.sw === 0,
      `${id}: 브라우저 저장소에 값 ${JSON.stringify(s)}`,
    );
    const { cookies } = (await tab.send("Network.getAllCookies")).result;
    check(cookies.length === 0, `${id}: 쿠키 ${JSON.stringify(cookies)}`);
  }
} catch (e) {
  failures.push(e.message);
} finally {
  await tab.close();
  server.close();
}

const own = (u) => u.startsWith(`${server.origin}/`) || u.startsWith("data:");
check(requests.length > 0, "요청 기록 없음(감시 실패)");
check(scripts.length > 0, "스크립트 파싱 기록 없음(감시 실패)");
for (const u of new Set(requests.filter((x) => !own(x))))
  failures.push(`제3자 요청: ${u}`);
// url ""은 같은 문서의 인라인·평가 스크립트다(외부 src가 아님).
for (const u of new Set(scripts.filter((x) => x !== "" && !own(x))))
  failures.push(`제3자 스크립트: ${u}`);

if (failures.length) {
  for (const m of failures) console.error(`FAIL ${m}`);
  process.exit(1);
}
console.log(
  `e2e-privacy: ok (요청 ${requests.length}, 스크립트 ${scripts.length})`,
);
