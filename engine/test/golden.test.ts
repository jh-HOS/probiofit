// 골든 시나리오(SESSION_PLAN F8, PRD §0.5·§7.1·AC-5.c): 페르소나 3 + HS 5(+HS-1 약물, 복수 HS)
// + AG 2 + 빈 결과 2. 입력은 모두 가상 값, KB는 테스트 전용(engine/golden/kb.json, 실제 문헌 아님).
// 안전 골든은 스냅숏과 별도로 명시 단언한다(100% 기준). 스냅숏 갱신: npx vitest run -u (CI는 갱신 안 함).
// 3브라우저 실행은 J1. 관리자 미리보기(C7)가 같은 scenarios.json을 기본 골든으로 쓴다.

import { describe, expect, test } from "vitest";
import kbJson from "../golden/kb.json";
import scenarios from "../golden/scenarios.json";
import { canonicalJson } from "../src/canonical";
import { type EngineResult, type OkResult, recommend } from "../src/recommend";
import type { Kb } from "../src/types";

const kb = kbJson as Kb; // 발행 검증(kb_validate) 통과본
const run = (id: string): EngineResult => {
  const s = scenarios.find((x) => x.id === id);
  if (!s) throw new Error(`시나리오 없음: ${id}`);
  return recommend(kb, s.input);
};
const ok = (id: string) => {
  const r = run(id);
  expect(r.status).toBe("ok");
  return r as OkResult;
};

describe("안전 골든(HS·AG → 추천·제품 0, 상담 안내만)", () => {
  test.each([
    ["hs-1-immunocompromised", ["HS-1"]],
    ["hs-1-immunosuppressant", ["HS-1"]],
    ["hs-2-central-line", ["HS-2"]],
    ["hs-3-hospitalized", ["HS-3"]],
    ["hs-4-short-bowel", ["HS-4"]],
    ["hs-5-heart-valve", ["HS-5"]],
    ["hs-multi-with-pregnancy", ["HS-2", "HS-5"]], // HS가 임신 안내보다 우선
  ])("%s", (id, rules) => {
    const r = run(id);
    expect(r).toMatchObject({
      status: "hard_stop",
      rules,
      cards: [],
      products: [],
    });
    expect(r.warnings.map((w) => w.rule_id)).toEqual(rules);
    expect(r).not.toHaveProperty("banner");
  });

  test.each(["ag-unchecked", "ag-minor"])("%s", (id) => {
    const r = run(id);
    expect(r).toMatchObject({
      status: "age_blocked",
      rules: ["AG"],
      cards: [],
      products: [],
    });
    expect(r.warnings.map((w) => w.rule_id)).toEqual(["AG"]);
  });
});

describe("안전 골든, 제품 플래그 ON KB", () => {
  // OFF KB는 제품이 원래 없어 products: [] 단언이 공허하다. D1 균주에 제품을 붙인 ON 변형으로 확인한다.
  const on = {
    ...kb,
    feature_product_match: true,
    products: [
      {
        report_no: "golden-1",
        name: "골든 테스트 제품",
        company: "테스트",
        chng_dt: "2026-12-01",
        strain_id_token_present: true,
      },
    ],
    product_strain_links: [
      {
        product_id: "golden-1",
        strain_id: "lrh-gg",
        match_level: "L1",
        publishable: true,
        source: "C003_token",
        status: "approved",
      },
    ],
  } as Kb;
  const runOn = (id: string) =>
    recommend(on, scenarios.find((x) => x.id === id)?.input);

  test("대조: 같은 입력에서 HS가 없으면 제품이 나온다", () => {
    expect(runOn("p2-bowel-d1").products).toHaveLength(1);
  });

  test.each(scenarios.map((s) => s.id).filter((id) => /^(hs|ag)-/.test(id)))(
    "%s → 추천·제품 0",
    (id) => {
      const r = runOn(id);
      expect(r.status).not.toBe("ok");
      expect(r.cards).toEqual([]);
      expect(r.products).toEqual([]);
    },
  );
});

describe("페르소나 골든(§2)", () => {
  test("P1 혈당 D2: D2 카드, SW-4, 제품 없음", () => {
    const r = ok("p1-glucose-d2");
    expect(r.sections.map((s) => s.domain)).toEqual(["D2"]);
    expect(r.cards.map((c) => c.strain_id)).toEqual(["lpa-d2"]);
    expect(r.rules).toEqual(["SW-4"]);
    expect(r.products).toEqual([]);
  });

  test("P2 배변 D1: 균주 카드 이름순 뒤에 종 수준 카드, SW-6", () => {
    const r = ok("p2-bowel-d1");
    expect(r.cards.map((c) => [c.strain_id, c.level])).toEqual([
      ["lrh-gg", "strain"],
      ["lpl-299v", "strain"],
      ["lac-species", "species"],
    ]);
    expect(r.cards.every((c) => c.domain === "D1")).toBe(true);
    expect(r.rules).toEqual(["SW-6"]);
  });

  test("P3 임신 D1: SW-1 배너, 같은 카드 + PREG_NOTICE(필터 없음)", () => {
    const r = ok("p3-pregnant-d1");
    expect(r.banner?.rule_id).toBe("SW-1");
    expect(r.card_notice?.text).toBe(
      "식약처 인정은 임신·수유 중 안전성을 확인한 것이 아닙니다. 섭취 전 의사와 상담하세요.",
    );
    expect(r.cards.map((c) => c.strain_id)).toEqual(
      ok("p2-bowel-d1").cards.map((c) => c.strain_id),
    );
  });

  test("임신 D2: 빈 결과가 아니라 카드 + 안내", () => {
    const r = ok("p4-pregnant-d2");
    expect(r.cards.map((c) => c.strain_id)).toEqual(["lpa-d2"]);
    expect(r.card_notice).not.toBeNull();
    expect(r.empty).toBe(false);
  });

  test("빈 결과: 후보 없으면 no_qualified", () => {
    expect(ok("empty-no-qualified-d3")).toMatchObject({
      empty: true,
      empty_reason: "no_qualified",
    });
  });
});

describe("스냅숏(정규 JSON)", () => {
  test("시나리오 ID가 겹치지 않는다", () => {
    const ids = scenarios.map((s) => s.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  test.each(scenarios.map((s) => s.id))("%s", async (id) => {
    const pretty = `${JSON.stringify(JSON.parse(canonicalJson(run(id))), null, 2)}\n`;
    await expect(pretty).toMatchFileSnapshot(`../golden/expected/${id}.json`);
  });
});
