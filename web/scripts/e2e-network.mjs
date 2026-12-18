// J2: 시작 버튼이 활성화된 순간부터 결과·세션 초기화까지 CDP 요청 시작을 검사한다.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { launchChrome, serveStatic, waitFor } from "./chrome.mjs";
import { click, runToResult, step } from "./flow.mjs";

const out =
  process.argv[2] ?? fileURLToPath(new URL("../out", import.meta.url));
const scenarios = JSON.parse(
  readFileSync(
    new URL("../../engine/golden/scenarios.json", import.meta.url),
    "utf8",
  ),
);
// Node 쪽 폴링 사이에 시작한 요청도 잡도록 CDP wallTime과 같은 epoch 단위로 기록한다.
const markReady = `new MutationObserver((_, observer) => {
  if (document.querySelector('[data-step="start"] button:enabled')) {
    window.__j2Ready = performance.timeOrigin + performance.now();
    observer.disconnect();
  }
}).observe(document, {subtree: true, childList: true, attributes: true});`;

async function checkSession(origin, id) {
  const tab = await launchChrome();
  const requests = [];
  const ended = new Map();
  try {
    await tab.send("Page.enable");
    await tab.send("Page.addScriptToEvaluateOnNewDocument", {
      source: markReady,
    });
    tab.on(
      "Network.requestWillBeSent",
      ({ requestId, request, timestamp, wallTime, type, initiator }) => {
        if (!/^https?:/.test(request.url)) return;
        // Chrome이 아이콘 선언 없는 페이지에서도 자동 조회하는 기본 파비콘.
        if (
          request.url === `${origin}/favicon.ico` &&
          type === "Other" &&
          initiator.type === "other"
        )
          return;
        requests.push({
          requestId,
          timestamp,
          url: request.url,
          method: request.method,
          time: wallTime * 1000,
        });
      },
    );
    for (const event of ["Network.loadingFinished", "Network.loadingFailed"])
      tab.on(event, ({ requestId, timestamp }) =>
        ended.set(requestId, timestamp),
      );
    const sockets = new Map();
    tab.on("Network.webSocketCreated", ({ requestId, url }) =>
      sockets.set(requestId, url),
    );
    tab.on(
      "Network.webSocketWillSendHandshakeRequest",
      ({ requestId, wallTime }) =>
        requests.push({
          url: sockets.get(requestId),
          method: "WebSocket",
          time: wallTime * 1000,
        }),
    );
    await tab.send("Network.enable");
    const { input } = scenarios.find((s) => s.id === id);
    await runToResult(tab, origin, input, id);
    const ready = await tab.evaluate("window.__j2Ready");
    assert.ok(Number.isFinite(ready), "시작 버튼 활성화 시각 누락");
    await delay(500); // 결과 렌더 직후 예약된 요청까지 관측한다.
    await tab.evaluate(click('[data-step="result"] [data-action="reset"]'));
    await waitFor(tab, step("start"), "세션 초기화");
    assert.ok(
      requests.some((r) => r.url === `${origin}/`),
      "문서 요청 기록 누락",
    );
    const status = requests.filter(
      (r) => new URL(r.url).pathname === "/status.json",
    );
    assert.ok(
      status.length <= 1 &&
        status.every(
          (r) =>
            r.url === `${origin}/status.json` &&
            r.method === "GET" &&
            r.time < ready,
        ),
      `${id}: 시작 전 상태 파일 GET 1회 한도 위반 (${status.length}건)`,
    );
    const late = requests.filter((r) => r.time >= ready);
    for (const r of status) {
      const duration = (ended.get(r.requestId) - r.timestamp) * 1000;
      assert.ok(r.time + duration < ready, `${id}: 활성화 전 상태 조회 미종료`);
    }
    assert.equal(
      late.length,
      0,
      `${id}: 시작 활성화 후 요청 ${JSON.stringify(late)}`,
    );
    console.log(
      `${id}: 시작 전 상태 파일 ${status.length}건, 활성화 후 요청 0건`,
    );
  } finally {
    await tab.close();
  }
}

const server = await serveStatic(out);
try {
  for (const id of ["p1-glucose-d2", "hs-multi-with-pregnancy"])
    await checkSession(server.origin, id);
} finally {
  server.close();
}
