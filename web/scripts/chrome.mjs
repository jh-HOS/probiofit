// E2E 공용: web/out을 127.0.0.1에 정적으로 서빙하고 headless Chrome을 DevTools 프로토콜로 조작한다.
// 의존성 없음(engine/bench/match-bench.mjs와 같은 방식). Chrome 경로가 다르면 env CHROME_PATH.
// G8(해시 불일치)·J2(네트워크 0)·J4(저장·제3자 0) E2E도 이 모듈을 쓴다.

import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { extname, join, normalize, resolve, sep } from "node:path";

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".txt": "text/plain; charset=utf-8",
  ".ico": "image/x-icon",
  ".svg": "image/svg+xml",
};

/**
 * out 디렉터리를 서빙한다. "/"는 index.html.
 * opts.files: 경로 → 바이트로 파일을 바꿔 서빙, opts.replace: [찾을 문자열, 바꿀 문자열] 쌍을
 * .js·.html 본문에 적용(골든 KB를 다시 빌드하지 않고 붙일 때 번들 sha256 상수 교체용).
 */
export async function serveStatic(root, opts = {}) {
  const { files = {}, replace = [] } = opts;
  const base = resolve(root);
  const server = createServer((req, res) => {
    const path = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (files[path]) {
      res
        .writeHead(200, {
          "content-type": TYPES[extname(path)] ?? "application/octet-stream",
        })
        .end(files[path]);
      return;
    }
    const file = normalize(
      join(base, path.endsWith("/") ? `${path}index.html` : path),
    );
    if (!file.startsWith(base + sep) || !existsSync(file)) {
      res.writeHead(404).end();
      return;
    }
    res
      .writeHead(200, {
        "content-type": TYPES[extname(file)] ?? "application/octet-stream",
      })
      .end(patch(file, readFileSync(file), replace));
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  return {
    origin: `http://127.0.0.1:${server.address().port}`,
    close: () => server.close(),
  };
}

function patch(file, bytes, replace) {
  if (replace.length === 0 || ![".js", ".html"].includes(extname(file)))
    return bytes;
  let text = bytes.toString("utf8");
  for (const [from, to] of replace) text = text.replaceAll(from, to);
  return text;
}

/** headless Chrome 한 탭. send(method, params), evaluate(expr), on(event, fn), close(). */
export async function launchChrome() {
  const chromePath =
    process.env.CHROME_PATH ??
    {
      win32: "C:/Program Files/Google/Chrome/Application/chrome.exe",
      darwin: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    }[process.platform] ??
    "google-chrome";
  const profile = mkdtempSync(join(tmpdir(), "pbf-e2e-"));
  const chrome = spawn(chromePath, [
    "--headless=new",
    "--remote-debugging-port=0",
    `--user-data-dir=${profile}`,
    "--no-first-run",
    // GitHub ubuntu 러너는 AppArmor가 샌드박스를 막는다. 로컬 신뢰 페이지만 여는 테스트라 CI에서만 끈다.
    ...(process.env.CI ? ["--no-sandbox"] : []),
    "about:blank",
  ]);
  const close = async () => {
    chrome.kill();
    await new Promise((r) => setTimeout(r, 500));
    try {
      rmSync(profile, { recursive: true, force: true, maxRetries: 3 });
    } catch {
      // 임시 프로필 삭제 실패는 결과와 무관
    }
  };
  try {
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
    await new Promise((ok, fail) => {
      ws.addEventListener("open", ok, { once: true });
      ws.addEventListener("error", () => fail(new Error("DevTools 연결 실패")));
    });
    const pending = new Map();
    const listeners = new Map();
    ws.addEventListener("message", (e) => {
      const msg = JSON.parse(e.data);
      if (msg.id === undefined) {
        for (const fn of listeners.get(msg.method) ?? []) fn(msg.params);
        return;
      }
      pending.get(msg.id)?.(msg);
      pending.delete(msg.id);
    });
    const on = (method, fn) =>
      listeners.set(method, [...(listeners.get(method) ?? []), fn]);
    let seq = 0;
    const send = (method, params = {}) =>
      new Promise((ok) => {
        const id = ++seq;
        pending.set(id, ok);
        ws.send(JSON.stringify({ id, method, params }));
      });
    const evaluate = async (expression) => {
      const r = await send("Runtime.evaluate", {
        expression,
        returnByValue: true,
        awaitPromise: true,
      });
      if (r.result?.exceptionDetails)
        throw new Error(`페이지 오류: ${r.result.exceptionDetails.text}`);
      return r.result?.result?.value;
    };
    return {
      send,
      evaluate,
      on,
      close: async () => {
        ws.close();
        await close();
      },
    };
  } catch (e) {
    await close();
    throw e;
  }
}

/** expr이 참이 될 때까지 기다린다. */
export async function waitFor(tab, expr, label, timeoutMs = 15_000) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    if (await tab.evaluate(`Boolean(${expr})`)) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`시간 초과: ${label}`);
}
