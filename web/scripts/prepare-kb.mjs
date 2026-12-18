// AR-S2 빌드 순서 ②: 발행된 kb.json의 sha256을 계산해 JS 번들 상수로 넣는다.
// kb.json은 바이트 그대로 public/에 복사해 별도 정적 파일로 둔다(LCP 경로 밖, NFR-5).
// 입력 KB: env PROBIOFIT_KB(기본값은 예제 KB, `--published`면 발행본 kb/published/kb.json). 산출물은 gitignore 대상.
// 제품 매칭 빌드 플래그: env FEATURE_PRODUCT_MATCH=true일 때만 ON(기본 OFF, PRD F-6). KB의
// feature_product_match와 다르면 빌드를 멈춘다. OFF면 features.ts가 제품 모듈을 아예 import하지 않아
// 제품 코드·문자열이 번들에 들어가지 않는다(AC-6.4, G6). 번들러의 상수 접기에 기대지 않고 파일을 바꾼다.
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { statusUrl } from "./status-url.mjs";

const webDir = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const kbPath = resolve(
  process.env.PROBIOFIT_KB ??
    resolve(
      webDir,
      process.argv.includes("--published")
        ? "../kb/published/kb.json"
        : "../kb/examples/valid/minimal.kb.json",
    ),
);

const bytes = readFileSync(kbPath);
const kb = JSON.parse(bytes.toString("utf8"));
const sha256 = createHash("sha256").update(bytes).digest("hex");
const productMatch = process.env.FEATURE_PRODUCT_MATCH === "true";
if (kb.feature_product_match !== productMatch) {
  console.error(
    `FEATURE_PRODUCT_MATCH=${productMatch}인데 KB feature_product_match=${kb.feature_product_match}: ${kbPath}`,
  );
  process.exit(1);
}

// 문의 이메일(G7, §6.3 오류 신고): env PROBIOFIT_CONTACT_EMAIL. 없으면 문의 화면이 "미정"을 보인다(출시 전 설정).
const contactEmail = process.env.PROBIOFIT_CONTACT_EMAIL?.trim() || null;
if (
  contactEmail &&
  !/^[^\s@<>"'()]+@[^\s@<>"'()]+\.[a-z]{2,}$/i.test(contactEmail)
) {
  console.error(`PROBIOFIT_CONTACT_EMAIL 형식 오류: ${contactEmail}`);
  process.exit(1);
}

// 앱이 읽을 호스팅 상태 파일(H4): env PROBIOFIT_STATUS_URL. 없으면 앱은 조회 실패로 처리한다.
let status;
try {
  status = statusUrl();
} catch (e) {
  console.error(e.message);
  process.exit(1);
}

mkdirSync(resolve(webDir, "public"), { recursive: true });
writeFileSync(resolve(webDir, "public/kb.json"), bytes);

mkdirSync(resolve(webDir, "src/generated"), { recursive: true });
writeFileSync(
  resolve(webDir, "src/generated/kb-meta.ts"),
  `// 자동 생성(scripts/prepare-kb.mjs). 직접 고치지 않는다.
export const KB_URL = "/kb.json";
export const KB_SHA256 = "${sha256}";
export const KB_VERSION = ${JSON.stringify(kb.kb_version)};
export const PRODUCT_MATCH = ${productMatch};
export const CONTACT_EMAIL: string | null = ${JSON.stringify(contactEmail)};
export const STATUS_URL: string | null = ${JSON.stringify(status)};
`,
);

writeFileSync(
  resolve(webDir, "src/generated/features.ts"),
  productMatch
    ? `// 자동 생성(scripts/prepare-kb.mjs). 제품 매칭 ON 빌드.
export { recommend } from "@probiofit/engine";
export { ProductSection } from "../app/product-section";
export { SELECTION_PAGE } from "../app/selection-criteria";
`
    : `// 자동 생성(scripts/prepare-kb.mjs). 제품 매칭 OFF 빌드: 제품 모듈을 import하지 않는다(AC-6.4).
import type { ProductGroup } from "@probiofit/engine";
import type { InfoPage } from "../app/info-pages";

export { recommendWithoutProducts as recommend } from "@probiofit/engine";
/** 선정 기준 페이지는 OFF 빌드에서 뺀다(F-6, G7). */
export const SELECTION_PAGE: InfoPage | null = null;
export function ProductSection(_: { groups: ProductGroup[] }): null {
  return null;
}
`,
);

console.log(
  `kb.json ${kb.kb_version} sha256=${sha256.slice(0, 12)}… 제품 매칭 ${productMatch ? "ON" : "OFF"}`,
);
