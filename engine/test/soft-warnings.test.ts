import { describe, expect, test } from "vitest";
import example from "../../kb/examples/valid/minimal.kb.json";
import type { UserInput } from "../src/input";
import { softExclusions, softRules, softWarnings } from "../src/soft-warnings";
import type { Kb, Strain } from "../src/types";

const base = example as Kb;
const lgg = base.strains[0] as Strain;
const yeast: Strain = {
  ...lgg,
  id: "sb-cncm",
  genus: "Saccharomyces",
  species: "boulardii",
  display_name: "Saccharomyces boulardii CNCM I-745",
  contraindication_flags: ["yeast"],
};
const kb: Kb = { ...base, strains: [lgg, yeast] };

function input(over: Partial<UserInput> = {}): UserInput {
  return {
    age_gate: "adult",
    age: 35,
    sex: "female",
    pregnancy: "none",
    diagnoses: [],
    domains: ["D1"],
    diet: [],
    medications: [],
    safety: {
      immunocompromised: false,
      central_line: false,
      hospitalized_or_acute: false,
      short_bowel: false,
      heart_valve: false,
      recent_surgery: false,
    },
    ...over,
  };
}

describe("규칙별 SW 판정", () => {
  test.each([
    ["SW-1 임신", { pregnancy: "pregnant" }, ["SW-1"]],
    ["SW-1 수유", { pregnancy: "lactating" }, ["SW-1"]],
    ["SW-2 항생제", { medications: ["antibiotic"] }, ["SW-2"]],
    ["SW-3 항진균제", { medications: ["antifungal"] }, ["SW-3"]],
    ["SW-4 혈당강하제", { medications: ["glucose_lowering"] }, ["SW-4"]],
    ["SW-4 지질저하제", { medications: ["lipid_lowering"] }, ["SW-4"]],
    ["SW-4 진단 질환만", { diagnoses: ["obesity"] }, ["SW-4"]],
    ["SW-6 비건", { diet: ["vegan"] }, ["SW-6"]],
    ["SW-6 유당 민감", { diet: ["lactose_sensitive"] }, ["SW-6"]],
    ["SW-6 유제품 알레르기", { diet: ["dairy_allergy"] }, ["SW-6"]],
    [
      "일반식·기타 약은 없음",
      { diet: ["general"], medications: ["other"] },
      [],
    ],
  ] as [string, Partial<UserInput>, string[]][])("%s", (_n, over, rules) => {
    expect(softRules(input(over))).toEqual(rules);
  });

  test("SW-5 최근 대수술", () => {
    const i = input();
    expect(
      softRules({ ...i, safety: { ...i.safety, recent_surgery: true } }),
    ).toEqual(["SW-5"]);
  });

  test("여러 규칙은 SW 순서대로, 경고는 KB 문구", () => {
    const res = softWarnings(
      kb,
      input({ diet: ["vegan"], medications: ["antibiotic", "lipid_lowering"] }),
    );
    expect(res.rules).toEqual(["SW-2", "SW-4", "SW-6"]);
    expect(res.warnings.map((w) => w.id)).toEqual([
      "w-sw-2",
      "w-sw-4",
      "w-sw-6",
    ]);
    expect(res.banner).toBeNull();
    expect(res.cardNotice).toBeNull();
  });
});

describe("SW-1 임신 고정 배너와 카드별 PREG_NOTICE", () => {
  test.each([["pregnant"], ["lactating"]] as const)("%s", (pregnancy) => {
    const res = softWarnings(kb, input({ pregnancy }));
    expect(res.banner?.id).toBe("w-sw-1");
    expect(res.cardNotice?.id).toBe("w-preg-notice");
    expect(res.warnings).toEqual([]); // SW-1은 배너로만
  });
});

describe("SW에 딸린 균주 제외", () => {
  test("SW-3: 항진균제면 효모 제외, 비효모 유지", () => {
    const i = input({ medications: ["antifungal"] });
    expect(softExclusions(yeast, i)).toEqual(["contraindication"]);
    expect(softExclusions(lgg, i)).toEqual([]);
  });

  test("항진균제가 아니면 효모도 유지", () => {
    expect(softExclusions(yeast, input())).toEqual([]);
  });

  test("임신·수유는 제외 사유가 아니다(카드 안내로만)", () => {
    const i = input({ pregnancy: "pregnant", medications: ["antifungal"] });
    expect(softExclusions(lgg, i)).toEqual([]);
    expect(softExclusions(yeast, i)).toEqual(["contraindication"]);
  });
});
