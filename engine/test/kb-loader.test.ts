import { describe, expect, test, vi } from "vitest";
import { loadKb, sha256Hex } from "../src/kb-loader";

const enc = new TextEncoder();

const KB = {
  schema_version: "1",
  kb_version: "0.1.0",
  published_at: "2026-12-09T09:00:00+09:00",
  feature_product_match: false,
  strains: [],
  approvals: [],
  warnings: [],
};

async function signed(value: unknown | string) {
  const bytes = enc.encode(
    typeof value === "string" ? value : JSON.stringify(value),
  );
  return { bytes, sha: await sha256Hex(bytes) };
}

test("sha256Hex는 표준 벡터와 같다", async () => {
  expect(await sha256Hex(enc.encode("abc"))).toBe(
    "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
  );
});

test("해시가 맞으면 KB를 돌려준다(기대 해시 대소문자 무시)", async () => {
  const { bytes, sha } = await signed(KB);
  const res = await loadKb(bytes, sha.toUpperCase());
  expect(res.ok && res.kb.kb_version).toBe("0.1.0");
  expect(res.ok && res.sha256).toBe(sha);
});

describe("변조 KB 차단", () => {
  test("바이트 1개만 바뀌어도 hash_mismatch", async () => {
    const { bytes, sha } = await signed(KB);
    const tampered = bytes.slice();
    const i = tampered.length - 2;
    tampered[i] = (tampered[i] ?? 0) ^ 1;
    expect(await loadKb(tampered, sha)).toMatchObject({
      ok: false,
      error: "hash_mismatch",
    });
  });

  test("내용을 바꾸고 다시 직렬화해도 hash_mismatch", async () => {
    const { sha } = await signed(KB);
    const { bytes } = await signed({ ...KB, kb_version: "9.9.9" });
    expect(await loadKb(bytes, sha)).toMatchObject({
      ok: false,
      error: "hash_mismatch",
    });
  });

  test("빈 바이트도 hash_mismatch", async () => {
    const { sha } = await signed(KB);
    expect(await loadKb(new Uint8Array(), sha)).toMatchObject({
      error: "hash_mismatch",
    });
  });
});

test.each([
  ["JSON 아님", "{not json", "parse_error"],
  ["잘못된 UTF-8", new Uint8Array([0xff, 0xfe]), "parse_error"],
  ["배열", [], "incompatible"],
  ["스키마 버전", { ...KB, schema_version: "0" }, "incompatible"],
  ["필수 배열 없음", { ...KB, approvals: undefined }, "incompatible"],
  ["플래그 OFF인데 제품 키", { ...KB, products: [] }, "incompatible"],
  [
    "플래그 ON인데 제품 키 없음",
    { ...KB, feature_product_match: true, products: [] },
    "incompatible",
  ],
])("해시는 맞아도 %s → %s", async (_name, value, error) => {
  const bytes =
    value instanceof Uint8Array
      ? value
      : enc.encode(typeof value === "string" ? value : JSON.stringify(value));
  expect(await loadKb(bytes, await sha256Hex(bytes))).toMatchObject({
    ok: false,
    error,
  });
});

test("플래그 ON이고 제품 키가 모두 있으면 통과", async () => {
  const { bytes, sha } = await signed({
    ...KB,
    feature_product_match: true,
    products: [],
    product_strain_links: [],
  });
  expect((await loadKb(bytes, sha)).ok).toBe(true);
});

test("Web Crypto가 없으면(비보안 출처) 예외 대신 crypto_unavailable", async () => {
  const { bytes, sha } = await signed(KB);
  vi.stubGlobal("crypto", undefined);
  try {
    expect(await loadKb(bytes, sha)).toMatchObject({
      ok: false,
      error: "crypto_unavailable",
    });
  } finally {
    vi.unstubAllGlobals();
  }
});
