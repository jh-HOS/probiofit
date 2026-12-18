// 앱 public 폴더를 로컬 HTTP로 열어 모바일 화면 흐름을 돈다(H1-b 번들 검증·H2 보안 검사 공용).
// 네이티브 WebView가 아니라 같은 엔진(Android=Chromium, iOS=WebKit)의 브라우저다.
import { serveStatic } from "../web/scripts/chrome.mjs";
import { fillChoices, HEALTH, INFO } from "../web/scripts/flow.mjs";

/**
 * 앱 폴더를 서빙하고 390×844 터치 화면을 연다. 서빙 출처 밖 요청은 기록하고 막는다.
 * serve는 serveStatic 옵션(골든 KB 바꿔 끼우기), mobile=false면 터치·모바일 없이(Firefox는 isMobile 미지원).
 */
export async function openApp(engine, dir, { serve, mobile = true } = {}) {
  const server = await serveStatic(dir, serve);
  const browser = await engine.launch();
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    ...(mobile && { isMobile: true, hasTouch: true }),
  });
  const external = [];
  await context.route("**/*", (route) => {
    const url = route.request().url();
    if (new URL(url).origin === server.origin) return route.continue();
    external.push(url);
    return route.abort();
  });
  // CSP 위반을 문서 시작 전부터 모은다(초기화 스크립트는 페이지 CSP를 받지 않음)
  await context.addInitScript(() => {
    window.__cspViolations = [];
    addEventListener("securitypolicyviolation", (e) =>
      window.__cspViolations.push(e.effectiveDirective),
    );
  });
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const close = async () => {
    server.close();
    await browser.close();
  };
  return { server, browser, context, page, errors, external, close };
}

/** 시작 → 정보 입력 → 현재 건강 상태 → 결과. 결과 단계 locator를 돌려준다. */
export async function toResult(page, origin, input) {
  await page.goto(origin);
  await page.locator('[data-step="start"] button').tap();
  await page.locator('input[name="age"]').fill(String(input.age));
  await fillChoices(page, input, INFO);
  await page.locator('[data-step="input"] button[type="submit"]').tap();
  await page.locator('[data-step="health"]').waitFor();
  await fillChoices(page, input, HEALTH);
  await page.locator('[data-step="health"] button[type="submit"]').tap();
  const result = page.locator('[data-step="result"]');
  await result.waitFor();
  return result;
}
