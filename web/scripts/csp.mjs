// CSP 정책 한 곳(G11 호스팅 헤더·H2 앱 meta). 허용 목록은 동일 출처와 빌드에서 추출한 인라인 스크립트 해시.
// 앱은 번들을 기기에서 직접 열어 호스팅 헤더가 없으므로 <meta http-equiv>로 넣는다(§8 앱 보안 설정).
// meta에서는 frame-ancestors가 동작하지 않아 뺀다. 세 채널 트리 해시가 같아야 하므로(E5) 채널 복사 전
// 웹 산출물 전체에 넣고, 호스팅 헤더는 frame-ancestors를 더해 그대로 둔다.
// meta는 charset 바로 뒤(첫 스크립트 전)에 둔다. Android 구형 WebView 폴백은 Capacitor 브리지 인라인
// 스크립트를 <head> 바로 뒤에 넣으므로 meta보다 앞이라 정책 적용 전에 실행된다.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { statusOrigin } from "./status-url.mjs";

const SCRIPT = /<script\b([^>]*)>([\s\S]*?)<\/script>/gi;
const CHARSET = '<meta charSet="utf-8"/>';
// g 정규식은 lastIndex를 공유하므로 쓰는 곳마다 새로 만든다
export const metaCspRe = () =>
  /<meta http-equiv="Content-Security-Policy" content="([^"]*)"\/>/g;

const htmlFiles = (dir) =>
  readdirSync(dir, { recursive: true }).filter((f) => f.endsWith(".html"));

/** HTML 하나의 인라인 스크립트 본문 해시(CSP 형식). 파서처럼 개행을 \n으로 맞춘다. */
export function inlineHashes(html) {
  const hashes = [];
  for (const [, attrs, body] of html.replace(/\r\n?/g, "\n").matchAll(SCRIPT)) {
    if (/(?:^|\s)src\s*=/i.test(attrs)) continue; // data-src 등은 인라인
    hashes.push(
      `'sha256-${createHash("sha256").update(body).digest("base64")}'`,
    );
  }
  return hashes;
}

/** 폴더 안 모든 HTML의 인라인 스크립트 해시(중복 제거·정렬). */
export function folderHashes(dir) {
  const all = htmlFiles(dir).flatMap((f) =>
    inlineHashes(readFileSync(join(dir, f), "utf8")),
  );
  return [...new Set(all)].sort();
}

/** 정책 지시어 목록. frameAncestors는 헤더에서만 true. connect-src는 동일 출처와 상태 파일 출처(H4)뿐. */
export function cspPolicy(
  hashes,
  { frameAncestors = false, status = statusOrigin() } = {},
) {
  return [
    "default-src 'none'",
    "base-uri 'none'",
    ...(frameAncestors ? ["frame-ancestors 'none'"] : []),
    "form-action 'none'",
    `script-src 'self' ${hashes.join(" ")}`.trimEnd(),
    // Next 기본 404의 인라인 스타일을 허용한다.
    "style-src 'self' 'unsafe-inline'",
    "font-src 'self'",
    "img-src 'self'",
    `connect-src 'self'${status ? ` ${status}` : ""}`,
  ].join("; ");
}

/** 폴더 안 모든 HTML의 charset 뒤에 같은 meta CSP를 넣는다(있으면 교체). 반환: 정책 문자열.
 * 해시는 모든 HTML의 합집합(호스팅 헤더와 같은 정책, 페이지가 셋뿐이라 페이지별로 나누지 않음). */
export function injectMetaCsp(dir) {
  const policy = cspPolicy(folderHashes(dir));
  const meta = `<meta http-equiv="Content-Security-Policy" content="${policy}"/>`;
  for (const f of htmlFiles(dir)) {
    const path = join(dir, f);
    const html = readFileSync(path, "utf8").replace(metaCspRe(), "");
    const at = html.indexOf(CHARSET);
    const script = html.search(/<script\b/i);
    if (at < 0 || (script >= 0 && script < at)) {
      throw new Error(`${f}: 첫 스크립트 전 charset meta 없음(meta CSP 위치)`);
    }
    const end = at + CHARSET.length;
    writeFileSync(path, html.slice(0, end) + meta + html.slice(end));
  }
  return policy;
}
