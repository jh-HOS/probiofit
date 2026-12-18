// KB 로더(SESSION_PLAN F1, PRD NFR-4·부록 C.3). 받은 kb.json 바이트를 빌드에 든 sha256과
// 대조하고, 맞을 때만 파싱해 돌려준다. 실패하면 호출 측은 새 입력과 결과 생성을 막는다.
// 해시는 배포 후 변조·손상만 탐지한다(큐레이션 오류는 발행 검증·PR 리뷰 몫, NFR-4).
// 순수·결정적: Date·난수·로캘 API 없음. sha256은 Web Crypto(브라우저·node 공통).

import type { Kb } from "./types.ts";

export const SUPPORTED_SCHEMA_VERSION = "1";

const ARRAY_KEYS = ["strains", "approvals", "warnings"] as const;
const PRODUCT_KEYS = ["products", "product_strain_links"] as const;

export type KbLoadError =
  | "hash_mismatch" // 변조·손상(입력 차단)
  | "parse_error" // JSON이 아님
  | "incompatible" // 이 엔진이 읽을 수 없는 스키마·구조
  | "crypto_unavailable"; // 비보안 출처(https·localhost 아님)라 Web Crypto 없음

export type KbLoadResult =
  | { ok: true; kb: Kb; sha256: string }
  | { ok: false; error: KbLoadError; detail: string };

export async function sha256Hex(bytes: BufferSource): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

/** 해시 일치 → JSON 파싱 → 호환성(스키마 버전, 필수 배열, 제품 플래그와 키 일치) 순서로 확인. */
export async function loadKb(
  bytes: BufferSource,
  expectedSha256: string,
): Promise<KbLoadResult> {
  if (!globalThis.crypto?.subtle) {
    return {
      ok: false,
      error: "crypto_unavailable",
      detail: "https 또는 localhost 필요",
    };
  }
  const sha256 = await sha256Hex(bytes);
  if (sha256 !== expectedSha256.toLowerCase()) {
    return {
      ok: false,
      error: "hash_mismatch",
      detail: `sha256 ${sha256.slice(0, 12)}…`,
    };
  }
  let raw: unknown;
  try {
    raw = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    return {
      ok: false,
      error: "parse_error",
      detail: "kb.json을 해석할 수 없음",
    };
  }
  const problem = incompatibility(raw);
  if (problem) return { ok: false, error: "incompatible", detail: problem };
  return { ok: true, kb: raw as Kb, sha256 };
}

function incompatibility(raw: unknown): string | null {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw))
    return "객체가 아님";
  const kb = raw as Record<string, unknown>;
  if (kb.schema_version !== SUPPORTED_SCHEMA_VERSION) {
    return `schema_version ${String(kb.schema_version)} 미지원`;
  }
  for (const key of ARRAY_KEYS) {
    if (!Array.isArray(kb[key])) return `${key} 배열 없음`;
  }
  const flag = kb.feature_product_match;
  if (typeof flag !== "boolean") return "feature_product_match 없음";
  for (const key of PRODUCT_KEYS) {
    if (flag ? !Array.isArray(kb[key]) : key in kb) {
      return flag ? `${key} 배열 없음` : `플래그 OFF인데 ${key} 있음`;
    }
  }
  return null;
}
