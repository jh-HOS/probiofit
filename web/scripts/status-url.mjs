// 앱이 읽을 호스팅 상태 파일 URL(H4, PRD §0.6·NFR-9·NFR-12). 앱 번들 안의 /status.json은 빌드 시점
// 사본이라 긴급 중지를 반영하지 못하고 조회 실패도 나지 않는다. 앱은 이 URL을 읽고, 웹은 같은 출처를 읽는다.
// env PROBIOFIT_STATUS_URL: https 절대 URL, 경로 끝 /status.json, 쿼리·해시·계정 없음.
// prepare-kb(번들 상수)와 csp(connect-src)가 같은 값을 쓴다.

/** --dev 채널 빌드 기본값. .invalid는 해석되지 않으므로 개발 앱은 항상 조회 실패 경로를 탄다(테스트는 가로챔). */
export const DEV_STATUS_URL = "https://status.probiofit.invalid/status.json";

/** env 값 검사. 없으면 null, 형식이 틀리면 예외. */
export function statusUrl(env = process.env) {
  const raw = env.PROBIOFIT_STATUS_URL?.trim();
  if (!raw) return null;
  let url;
  try {
    url = new URL(raw);
  } catch {
    throw new Error(`PROBIOFIT_STATUS_URL 형식 오류: ${raw}`);
  }
  if (
    url.protocol !== "https:" ||
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    !url.pathname.endsWith("/status.json") ||
    url.href !== raw
  )
    throw new Error(
      `PROBIOFIT_STATUS_URL은 쿼리·해시 없는 https://…/status.json: ${raw}`,
    );
  return url.href;
}

/** CSP connect-src에 더할 출처(없으면 null). */
export function statusOrigin(env = process.env) {
  const url = statusUrl(env);
  return url && new URL(url).origin;
}
