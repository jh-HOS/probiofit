import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { launchChrome, serveStatic, waitFor } from "./chrome.mjs";
import { click, step } from "./flow.mjs";

const out = fileURLToPath(new URL("../out", import.meta.url));
const normal = JSON.parse(
  readFileSync(new URL("../out/status.json", import.meta.url), "utf8"),
);
const notice = "운영 상태를 점검하고 있습니다.";
const files = {};
const server = await serveStatic(out, { files });
const tab = await launchChrome();
const start = `${step("start")}?.querySelector("button:enabled")`;
const stale = 'document.querySelector("[data-status-stale]")';
const halted = 'document.querySelector("[data-status-halted]")';
const statusNotice = 'document.querySelector("[data-status-notice]")';
const statusUrl = `${server.origin}/status.json`;
let requests = 0;

async function open(expected, label) {
  const before = requests;
  await tab.send("Page.reload", { ignoreCache: true });
  await waitFor(tab, expected, label);
  assert.equal(requests - before, 1, `${label}: 상태 파일 요청 횟수`);
}

async function assertBlocked() {
  const button = '[data-step="start"] button';
  assert.equal(
    await tab.evaluate(`document.querySelector('${button}').disabled`),
    true,
  );
  await tab.evaluate(click(button));
  assert.equal(
    await tab.evaluate(
      `Boolean(${step("input")} || ${step("health")} || ${step("result")})`,
    ),
    false,
  );
}

try {
  tab.on("Network.requestWillBeSent", ({ request }) => {
    if (request.url === statusUrl) requests++;
  });
  await tab.send("Network.enable");
  await tab.send("Page.navigate", { url: `${server.origin}/` });
  await waitFor(tab, start, "정상 상태에서 시작 활성화");
  assert.equal(requests, 1);
  assert.equal(await tab.evaluate(`Boolean(${stale} || ${halted})`), false);
  await tab.evaluate(click('[data-step="start"] button'));
  await waitFor(tab, step("input"), "정상 상태에서 정보 입력");

  files["/status.json"] = JSON.stringify({ ...normal, halted: true, notice });
  await open(halted, "운영 중지 안내");
  await assertBlocked();
  assert.equal(await tab.evaluate(`${statusNotice}.textContent`), notice);

  files["/status.json"] = "{";
  await open(stale, "잘못된 상태 응답");
  assert.equal(
    await tab.evaluate(`${stale}.textContent`),
    "최신 운영 상태를 확인하지 못함",
  );
  assert.equal(await tab.evaluate(`Boolean(${halted})`), true);
  await assertBlocked();

  delete files["/status.json"];
  await open(start, "중지 해제");
  await tab.send("Network.setBlockedURLs", { urls: ["*/status.json"] });
  await open(`${stale} && ${start}`, "상태 조회 실패 시 빌드 제한 적용");
  assert.equal(await tab.evaluate(`Boolean(${halted})`), false);
  await tab.send("Network.setBlockedURLs", { urls: [] });

  files["/kb.json"] = Buffer.concat([
    readFileSync(`${out}/kb.json`),
    Buffer.from("\n"),
  ]);
  const reason = 'document.querySelector("[data-kb-error] [role=alert]")';
  await open(
    `${reason}?.textContent.includes("손상되었거나 변경")`,
    "KB 해시 불일치",
  );
  await assertBlocked();
  const beforeRetry = requests;
  delete files["/kb.json"];
  await tab.evaluate(click('[data-action="kb-retry"]'));
  await waitFor(tab, start, "정상 KB를 다시 받아 시작 활성화");
  assert.equal(await tab.evaluate(`Boolean(${reason})`), false);
  assert.equal(requests, beforeRetry, "KB 재시도 중 상태 파일 재조회");
} finally {
  await tab.close();
  server.close();
}
