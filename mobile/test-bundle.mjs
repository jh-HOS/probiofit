import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { chromium, webkit } from "playwright";
import { verifyChannels } from "../web/scripts/channels.mjs";
import { openApp, toResult } from "./app-page.mjs";

const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const { input } = json("../engine/golden/scenarios.json").find(
  (s) => s.id === "p1-glucose-d2",
);
const channels = "../dist/channels";
const manifest = json(join(channels, "web/build-manifest.json"));
assert.deepEqual(
  verifyChannels(
    ["web", "android", "ios"].map((id) => join(channels, id)),
    manifest.kb_sha256,
    manifest.bundle_sha256,
  ),
  [],
);

let expected;
for (const [channel, dir, engine] of [
  ["android", "android/app/src/main/assets/public", chromium],
  ["ios", "ios/App/App/public", webkit],
]) {
  const built = json(join(dir, "build-manifest.json"));
  assert.equal(built.channel, channel);
  assert.equal(built.kb_version, manifest.kb_version);
  const app = await openApp(engine, dir);
  try {
    const { browser, page, errors } = app;
    const result = await toResult(page, app.server.origin, input);
    // biome-ignore lint/performance/useDomNodeTextContent: 숨겨진 버전 문구는 표시 검증에서 제외한다.
    const text = await result.innerText();
    assert(text.includes(`지식베이스 버전 ${built.kb_version}`), text);
    const summary = await result.evaluate((el) => ({
      status:
        el.querySelector("[data-result]")?.dataset.result ?? el.dataset.result,
      cards: [...el.querySelectorAll("[data-strain]")].map((card) => [
        card.dataset.strain,
        card.dataset.level,
      ]),
    }));
    assert(["ok", "empty"].includes(summary.status), text);
    assert.deepEqual(errors, []);
    assert.deepEqual(app.external, [], "외부 요청 시도");
    expected ??= summary;
    assert.deepEqual(summary, expected);
    console.log(
      channel,
      engine.name(),
      browser.version(),
      built.kb_version,
      summary,
    );
  } finally {
    await app.close();
  }
}
