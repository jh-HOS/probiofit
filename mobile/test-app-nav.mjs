// H3 앱다운 이동·오프라인(PRD §6.4 앱 심사 거절 행): 비행기 모드에서 전체 흐름.
// 앱은 기기에 든 번들을 열므로 첫 로드도 네트워크가 없다. 여기서는 같은 엔진 브라우저(Android=Chromium,
// iOS=WebKit)로 앱 public 폴더를 연 뒤 KB가 준비되면 오프라인으로 바꾸고, 그 뒤 요청 0인 채로
// 시작 → 정보 입력 → 건강 상태 → 결과, 뒤로 가기(결과 → 건강 상태 → 정보 입력 초안 유지 → 시작,
// 19세 미만 알림 → 새 세션),
// 하단 탭(안내 뷰 전환·뒤로 가기로 홈)을 확인한다. 뒤로 가기는 네이티브가 부르는 history.back과 같다.
// 정적: Android MainActivity가 뒤로 버튼을 WebView 히스토리로, iOS가 스와이프 뒤로 가기를 켬.
// 사용법: 동기화 후 mobile 폴더에서 node test-app-nav.mjs (npm run test:nav)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { chromium, webkit } from "playwright";
import { box, fillChoices, HEALTH, INFO } from "../web/scripts/flow.mjs";
import { openApp } from "./app-page.mjs";

const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const { input } = json("../engine/golden/scenarios.json").find(
  (s) => s.id === "p1-glucose-d2",
);

const main = readFileSync(
  "android/app/src/main/java/dev/probiofit/app/MainActivity.java",
  "utf8",
);
for (const s of ["OnBackPressedCallback", "canGoBack()", "webView.goBack()"])
  assert(main.includes(s), `MainActivity: ${s}`);
const ios = readFileSync("ios/App/App/CapacitorView.swift", "utf8");
assert(/allowsBackForwardNavigationGestures = true/.test(ios), "iOS 스와이프");
assert(/^\s+AppBridgeViewController\(\)$/m.test(ios), "iOS 하위 클래스 사용");

const step = (page, name) => page.locator(`[data-step="${name}"]`);
const back = async (page, name) => {
  await page.evaluate(() => history.back());
  await step(page, name).waitFor();
};

async function toInput(page) {
  await page.locator('[data-step="start"] button').tap();
  await step(page, "input").waitFor();
}

for (const [platform, dir, engine] of [
  ["android", "android/app/src/main/assets/public", chromium],
  ["ios", "ios/App/App/public", webkit],
]) {
  const { kb_version } = json(join(dir, "build-manifest.json"));
  const app = await openApp(engine, dir);
  try {
    const { page, context, errors, external, server } = app;
    await page.goto(server.origin);
    await page.locator('[data-step="start"] button:not([disabled])').waitFor();
    await context.setOffline(true);
    const offline = [];
    page.on("request", (r) => offline.push(r.url()));

    // 1. 전체 흐름
    await toInput(page);
    await page.locator('input[name="age"]').fill(String(input.age));
    await fillChoices(page, input, INFO);
    await page.locator('[data-step="input"] button[type="submit"]').tap();
    await step(page, "health").waitFor();
    await fillChoices(page, input, HEALTH);
    await page.locator('[data-step="health"] button[type="submit"]').tap();
    await step(page, "result").waitFor();
    // biome-ignore lint/performance/useDomNodeTextContent: 표시 문구만 본다.
    const text = await step(page, "result").innerText();
    assert(text.includes(`지식베이스 버전 ${kb_version}`), "결과 KB 버전");

    // 2. 하단 탭: 결과를 내려도 화면 아래에 있고, 안내 뷰끼리 바꿔도 뒤로 한 번이면 결과로
    const tabs = page.locator("nav.tab-bar");
    await page.evaluate(() => window.scrollTo(0, 0));
    const bar = await tabs.boundingBox();
    assert(Math.abs(bar.y + bar.height - 844) < 2, `탭 위치 ${bar.y}`);
    await tabs.locator('[data-info-link="about"]').tap();
    await page.locator('[data-info="about"]').waitFor();
    await tabs.locator('[data-info-link="privacy"]').tap();
    await page.locator('[data-info="privacy"]').waitFor();
    assert(!(await step(page, "result").isVisible()), "안내 중 흐름이 보임");
    await back(page, "result");
    assert.equal(await page.locator("[data-info]").count(), 0, "안내 안 닫힘");
    await tabs.locator('[data-info-link="contact"]').tap();
    await tabs.locator('[data-tab="home"]').tap();
    await step(page, "result").waitFor();

    // 3. 뒤로 가기: 결과 → 건강 상태 → 정보 입력(초안 유지) → 시작, URL은 "/" 그대로
    await back(page, "health");
    await back(page, "input");
    assert.equal(
      await page.locator('input[name="age"]').inputValue(),
      String(input.age),
      "입력 초안이 지워짐",
    );
    assert(await page.locator(box("sex", input.sex)).isChecked(), "선택 지움");
    await back(page, "start");
    assert.equal(page.url(), `${server.origin}/`);
    // 시작 화면에는 표지가 없어야 다음 뒤로 가기가 앱을 닫는다
    await page.waitForFunction(() => !history.state?.pbf, null, {
      timeout: 2000,
    });

    // 시작 화면에서 앞으로 가기: 표지에 와도 새로 고침 없이 시작 화면 그대로
    await page.evaluate(() => {
      window.__sameDoc = true;
      history.forward();
    });
    await page.waitForTimeout(300);
    assert(
      await page.evaluate(() => window.__sameDoc),
      "앞으로 가기 새로 고침",
    );
    await step(page, "start").waitFor();

    // 연달아 두 번 뒤로 가기(렌더 전): 결과 → 건강 상태 → 정보 입력, 앱을 벗어나지 않음
    await page.locator('[data-step="start"] button').tap();
    await page.locator('[data-step="input"] button[type="submit"]').tap();
    await page.locator('[data-step="health"] button[type="submit"]').tap();
    await step(page, "result").waitFor();
    // 첫 popstate 처리 직후(앱 리스너 다음, React 렌더 전) 두 번째 뒤로 가기
    await page.evaluate(
      () =>
        new Promise((resolve) => {
          addEventListener(
            "popstate",
            () => {
              history.back();
              resolve();
            },
            { once: true },
          );
          history.back();
        }),
    );
    await step(page, "input").waitFor();
    await page.waitForTimeout(300);
    assert(await page.evaluate(() => window.__sameDoc), "두 번 뒤로 앱 벗어남");
    await back(page, "start");

    // 4. 19세 미만: 알림·다음 꺼짐, "처음으로" → 새 세션(입력 없음)
    await page.locator('[data-step="start"] button').tap();
    await page.locator('input[name="age"]').fill("18");
    await page.locator("[data-adult-only]").waitFor();
    assert(
      await page
        .locator('[data-step="input"] button[type="submit"]')
        .isDisabled(),
      "19세 미만인데 다음이 켜짐",
    );
    await page.locator('[data-step="input"] button[data-action="reset"]').tap();
    await page.locator('[data-step="start"] button').tap();
    assert.equal(
      await page.locator('input[name="age"]').inputValue(),
      "",
      "새 세션에 나이가 남음",
    );

    assert.deepEqual(offline, [], "오프라인 중 요청");
    assert.deepEqual(external, []);
    assert.deepEqual(errors, []);
    console.log(
      `${platform} ${engine.name()} ${app.browser.version()}: 오프라인 흐름·탭·뒤로 가기 통과, 요청 0`,
    );
  } finally {
    await app.close();
  }
}
