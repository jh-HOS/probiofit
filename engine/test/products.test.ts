// 제품 섹션(F7, PRD F-6·AR-S1·AC-6.1·6.3·6.6·6.7).
import { describe, expect, test } from "vitest";
import { L2_NOTICE, NO_TOKEN_BADGE } from "../src/products";
import {
  type OkResult,
  recommend,
  recommendWithoutProducts,
} from "../src/recommend";
import type { Kb, Product, ProductStrainLink } from "../src/types";
import { grant, input, kbWith, strain } from "./fixture";

const prod = (no: string, over: Partial<Product> = {}): Product => ({
  report_no: no,
  name: `제품${no}`,
  company: "회사",
  raw_material_text: "원재료 원문",
  chng_dt: "2026-11-01",
  strain_id_token_present: true,
  ...over,
});
const pl = (
  product_id: string,
  strain_id: string,
  over: Partial<ProductStrainLink> = {},
): ProductStrainLink => ({
  product_id,
  strain_id,
  match_level: "L1",
  publishable: true,
  source: "C003_token",
  status: "approved",
  ...over,
});

/** a는 D1·D2, b는 D1만, c는 D2만(모두 인정 기능성 일치). */
function kbOn(products: Product[], links: ProductStrainLink[]): Kb {
  return {
    ...kbWith({
      strains: [strain("a"), strain("b"), strain("c")],
      approvals: [
        ...grant(["a"], ["D1", "D2"]),
        ...grant(["b"], ["D1"]),
        ...grant(["c"], ["D2"]),
      ],
    }),
    feature_product_match: true,
    products,
    product_strain_links: links,
  } as Kb;
}
const run = (kb: Kb, domains: ("D1" | "D2")[] = ["D1"]) =>
  recommend(kb, input({ domains })) as OkResult;
const shape = (r: OkResult) =>
  r.products.map((g) => [g.strain_id, g.products.map((p) => p.report_no)]);

const allLinked = kbOn(
  [prod("1"), prod("2"), prod("3")],
  [pl("1", "a"), pl("2", "b"), pl("3", "c")],
);

describe("범위: D1 균주만(AR-S1)", () => {
  test("플래그 OFF면 제품 없음", () => {
    const off = kbWith({
      strains: [strain("a")],
      approvals: grant(["a"]),
    });
    expect(run(off).products).toEqual([]);
  });

  test("D1 결과 균주별로 묶는다(D1 순위 순)", () => {
    expect(shape(run(allLinked))).toEqual([
      ["a", ["1"]],
      ["b", ["2"]],
    ]);
  });

  test("D2만 고르면 제품 섹션이 비어 있다", () => {
    const r = run(allLinked, ["D2"]);
    expect(r.cards.length).toBeGreaterThan(0);
    expect(r.products).toEqual([]);
  });

  test("D1·D2에 다 나온 균주는 한 번만, D2에서만 나온 균주는 없음", () => {
    const r = run(allLinked, ["D1", "D2"]);
    expect(r.cards.some((c) => c.domain === "D2" && c.strain_id === "c")).toBe(
      true,
    );
    expect(shape(r)).toEqual([
      ["a", ["1"]],
      ["b", ["2"]],
    ]);
  });

  test("HS로 차단되면 제품 없음", () => {
    const i = input();
    const r = recommend(allLinked, {
      ...i,
      safety: { ...i.safety, short_bowel: true },
    });
    expect(r.products).toEqual([]);
  });
});

describe("카드 내용·정렬", () => {
  const kb = kbOn(
    [
      prod("10", { name: "나" }),
      prod("11", { name: "가" }),
      prod("12", { name: "다" }),
      prod("13", { name: "가", strain_id_token_present: false }),
    ],
    [
      pl("10", "a"),
      pl("11", "a", { match_level: "L2", source: "trgm_candidate" }),
      pl("12", "a", {
        source: "manual",
        manual_source_url: "https://example.org/label",
      }),
      pl("13", "a", { match_level: "L2", source: "C003_species" }),
      pl("10", "a", { match_level: "L2", source: "C003_species" }), // 같은 (제품, 균주)의 약한 근거
    ],
  );
  const cards = run(kb).products[0]?.products ?? [];

  test("L1 > L2, 그다음 제품명 코드포인트, 같은 제품은 가장 강한 근거 하나", () => {
    expect(cards.map((p) => p.report_no)).toEqual(["10", "12", "11", "13"]);
  });

  test("근거 유형·L2_NOTICE·수작업 URL", () => {
    expect(
      cards.map((p) => [p.match_level, p.basis, p.notice, p.manual_source_url]),
    ).toEqual([
      ["L1", "strain_id_token", null, null],
      ["L1", "manual", null, "https://example.org/label"],
      ["L2", "species", L2_NOTICE, null],
      ["L2", "species", L2_NOTICE, null],
    ]);
    expect(L2_NOTICE).toBe(
      "같은 종이지만 연구된 균주와 같은지 확인되지 않았습니다",
    );
  });

  test("같은 강도의 근거가 둘이면 KB 순서와 무관하게 같은 것을 고른다", () => {
    const m = (u: string) =>
      pl("1", "a", { source: "manual", manual_source_url: u });
    const pick = (links: ProductStrainLink[]) =>
      run(kbOn([prod("1")], links)).products[0]?.products[0]?.manual_source_url;
    const [x, y] = [m("https://b.org"), m("https://a.org")];
    expect(pick([x, y])).toBe("https://a.org");
    expect(pick([y, x])).toBe("https://a.org");
  });

  test("원재료 문자열은 내보내지 않는다", () => {
    expect(JSON.stringify(cards)).not.toContain("원재료 원문");
  });

  test("제품·연결 배열 순서를 뒤집어도 결과 전체가 같다(NFR-7)", () => {
    if (!kb.feature_product_match) throw new Error("ON KB여야 함");
    const rev = {
      ...kb,
      products: [...kb.products].reverse(),
      product_strain_links: [...kb.product_strain_links].reverse(),
    };
    expect(run(rev).products).toEqual(run(kb).products);
  });
});

describe("표시 가능 연결만(AC-6.1·6.6)", () => {
  test("미승인·비공개·근거 없는 L1은 빠진다", () => {
    const kb = kbOn(
      ["1", "2", "3", "4", "5"].map((n) => prod(n)),
      [
        pl("1", "a"),
        { ...pl("2", "a"), status: "pending" } as unknown as ProductStrainLink,
        { ...pl("3", "a"), publishable: false } as unknown as ProductStrainLink,
        pl("4", "a", { source: "trgm_candidate" }), // L1 후보 제안만
        pl("5", "a", { source: "manual" }), // 출처 URL 없는 수작업
      ],
    );
    expect(shape(run(kb))).toEqual([["a", ["1"]]]);
  });

  test("연결이 KB에 없는 제품을 가리키면 무시", () => {
    const kb = kbOn([prod("1")], [pl("1", "a"), pl("9", "a")]);
    expect(shape(run(kb))).toEqual([["a", ["1"]]]);
  });
});

describe("배지(AC-6.7)", () => {
  const kb = kbOn(
    [
      prod("1", { strain_id_token_present: false }),
      prod("2", { strain_id_token_present: false }),
      prod("3"),
    ],
    [
      pl("1", "a", { match_level: "L2", source: "C003_species" }),
      pl("2", "a", { match_level: "L2", source: "C003_species" }),
      // 제품 2는 다른 균주에 수작업 L1 기록이 있다
      pl("2", "c", { source: "manual", manual_source_url: "https://x.org" }),
      pl("3", "a", { match_level: "L2", source: "C003_species" }),
    ],
  );
  test("토큰 없음 + 수작업 L1 없음일 때만", () => {
    const badges = Object.fromEntries(
      (run(kb).products[0]?.products ?? []).map((p) => [p.report_no, p.badge]),
    );
    expect(badges).toEqual({ "1": NO_TOKEN_BADGE, "2": null, "3": null });
  });
});

describe("제품 없는 추천(OFF 빌드 웹, AC-6.4)", () => {
  test("ON KB: products만 비고 나머지는 recommend와 같다", () => {
    const full = run(allLinked, ["D1", "D2"]);
    const bare = recommendWithoutProducts(
      allLinked,
      input({ domains: ["D1", "D2"] }),
    ) as OkResult;
    expect(full.products.length).toBeGreaterThan(0);
    expect(bare.products).toEqual([]);
    expect({ ...bare, products: full.products }).toEqual(full);
    expect(Object.keys(bare)).toEqual(Object.keys(full));
  });

  test("차단 결과는 그대로", () => {
    const blocked = input({
      safety: { ...input().safety, central_line: true },
    });
    expect(recommendWithoutProducts(allLinked, blocked)).toEqual(
      recommend(allLinked, blocked),
    );
  });
});
