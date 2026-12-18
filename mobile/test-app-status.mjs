// H4 운영 제한 기기 보관(PRD NFR-9·NFR-12): 앱은 번들 안 사본이 아니라 호스팅 상태 파일(manifest
// status_url)을 시작할 때 한 번 읽고, 기기에는 마지막으로 확인한 운영 제한만 건강 입력과 분리해 남긴다.
// 같은 엔진 브라우저(Android=Chromium, iOS=WebKit)로 앱 public 폴더를 열고, 네이티브 WebView처럼
// window.Capacitor.isNativePlatform()을 넣는다. 상태 URL은 가로채서 응답·실패를 바꾼다(--dev 기본은 .invalid).
// 1) 정상 → 시작 가능·저장 0, 2) 공지 → 그 상태로 전체 흐름을 마친 뒤 기기 저장소에 상태 파일 키 하나뿐,
// 3) 중지 → 조회 실패(연결 실패·잘못된 JSON)에도 중지 유지 + "최신 운영 상태를 확인하지 못함",
// 4) 정상 확인으로 해제 → 저장 0, 조회 실패면 빌드 제한(시작 가능) + 같은 표시. 시작마다 상태 요청 1건.
// 사용법: 동기화 후 mobile 폴더에서 node test-app-status.mjs (npm run test:status)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { chromium, webkit } from "playwright";
import { openApp, toResult } from "./app-page.mjs";

const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const { input } = json("../engine/golden/scenarios.json").find(
  (s) => s.id === "p1-glucose-d2",
);
const STATUS_KEY = "probiofit:operating-status";
const STALE = "최신 운영 상태를 확인하지 못함";
const base = {
  schema_version: "0",
  halted: false,
  product_match_disabled: false,
  notice: null,
};
const notice = "운영 상태를 점검하고 있습니다.";

/** 기기 저장소 전체(입력값이 들어갈 수 있는 모든 곳). */
async function deviceStorage(page, context) {
  const web = await page.evaluate(async () => ({
    local: Object.entries(localStorage),
    session: Object.entries(sessionStorage),
    idb: (await indexedDB.databases()).map((d) => d.name),
    caches: await caches.keys().catch(() => []),
    cookie: document.cookie,
  }));
  return { ...web, cookies: (await context.cookies()).map((c) => c.name) };
}

const empty = { local: [], session: [], idb: [], caches: [], cookie: "" };

for (const [platform, dir, engine] of [
  ["android", "android/app/src/main/assets/public", chromium],
  ["ios", "ios/App/App/public", webkit],
]) {
  const { status_url } = json(join(dir, "build-manifest.json"));
  assert(status_url, `${platform} manifest에 status_url 없음`);
  const app = await openApp(engine, dir);
  try {
    const { page, context, errors, external, server } = app;
    await context.addInitScript(() => {
      window.Capacitor = { isNativePlatform: () => true };
    });
    let reply = null; // 문자열 = 본문, null = 연결 실패
    let requests = 0;
    await context.route(status_url, (route) => {
      requests++;
      return reply === null
        ? route.abort("internetdisconnected")
        : route.fulfill({
            contentType: "application/json",
            // 호스팅(prepare-hosting)이 붙이는 헤더와 같게
            headers: { "Access-Control-Allow-Origin": "*" },
            body: reply,
          });
    });
    const serve = (status) => {
      reply = status === null ? null : JSON.stringify({ ...base, ...status });
    };
    const startEnabled = '[data-step="start"] button:not([disabled])';
    const shown = (sel) => page.locator(sel).count();
    async function open(ready, label) {
      const before = requests;
      await page.goto(server.origin);
      await page.locator(ready).first().waitFor();
      assert.equal(requests - before, 1, `${label}: 상태 요청 횟수`);
    }
    async function assertHalted(label) {
      assert.equal(await shown("[data-status-halted]"), 1, label);
      assert.equal(await shown(startEnabled), 0, `${label}: 시작 가능`);
      assert.equal(
        await page.locator("[data-status-notice]").textContent(),
        notice,
      );
    }
    const stored = async () =>
      (await deviceStorage(page, context)).local.find(
        ([k]) => k === STATUS_KEY,
      );

    // 1. 정상: 시작 가능, 저장할 제한 없음
    serve({});
    await open(startEnabled, "정상");
    assert.equal(await shown("[data-status-stale]"), 0);
    assert.deepEqual(await deviceStorage(page, context), {
      ...empty,
      cookies: [],
    });

    // 2. 공지만 있는 상태로 전체 흐름 → 기기 저장소에는 상태 파일 키 하나뿐(입력값 0)
    serve({ notice });
    const before = requests;
    await toResult(page, server.origin, input);
    assert.equal(requests - before, 1, "입력 중 상태 재조회");
    assert.deepEqual(await deviceStorage(page, context), {
      ...empty,
      local: [[STATUS_KEY, JSON.stringify({ ...base, notice })]],
      cookies: [],
    });

    // 3. 중지 → 조회 실패에도 마지막 제한(중지) 유지
    serve({ halted: true, notice });
    await open("[data-status-halted]", "중지");
    await assertHalted("중지");
    assert.equal(await shown("[data-status-stale]"), 0);
    serve(null);
    await open("[data-status-stale]", "중지 뒤 연결 실패");
    await assertHalted("연결 실패");
    assert.equal(
      await page.locator("[data-status-stale]").textContent(),
      STALE,
    );
    reply = "{";
    await open("[data-status-stale]", "중지 뒤 잘못된 JSON");
    await assertHalted("잘못된 JSON");
    assert.deepEqual(JSON.parse((await stored())[1]), {
      ...base,
      halted: true,
      notice,
    });

    // 4. 정상 확인으로 해제 → 저장 0, 그 뒤 조회 실패면 빌드 제한만(시작 가능) + 표시
    serve({});
    await open(startEnabled, "해제");
    assert.equal(await stored(), undefined, "정상 확인 뒤 저장 남음");
    serve(null);
    await open(startEnabled, "해제 뒤 연결 실패");
    assert.equal(await shown("[data-status-stale]"), 1);
    assert.equal(await shown("[data-status-halted]"), 0);

    // 손상된 저장값은 지우고 빌드 제한으로 진행
    await page.evaluate(
      (k) => localStorage.setItem(k, '{"halted":true}'),
      STATUS_KEY,
    );
    await open(startEnabled, "손상된 저장값");
    assert.equal(await shown("[data-status-stale]"), 1);
    assert.equal(await stored(), undefined, "손상된 저장값 남음");

    assert.deepEqual(external, [], "상태 URL 밖 외부 요청");
    assert.deepEqual(errors, []);
    console.log(
      `${platform} ${engine.name()} ${app.browser.version()}: 상태 보관·조회 실패 엄격 처리 통과, 저장소 입력값 0`,
    );
  } finally {
    await app.close();
  }
}
