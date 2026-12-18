import { describe, expect, test } from "vitest";
import example from "../../kb/examples/valid/minimal.kb.json";
import type { SafetyChecks, UserInput } from "../src/input";
import { hardStops, safetyGate } from "../src/safety";
import type { Kb } from "../src/types";

const kb = example as Kb;

const NO_CHECKS: SafetyChecks = {
  immunocompromised: false,
  central_line: false,
  hospitalized_or_acute: false,
  short_bowel: false,
  heart_valve: false,
  recent_surgery: false,
};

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
    safety: NO_CHECKS,
    ...over,
  };
}

const checks = (over: Partial<SafetyChecks>) => ({
  safety: { ...NO_CHECKS, ...over },
});

describe("HS-1~HS-5: 하나라도 참이면 카드·제품 0개, 해당 경고만", () => {
  test.each([
    ["HS-1", checks({ immunocompromised: true })],
    ["HS-1", { medications: ["immunosuppressant"] } as Partial<UserInput>],
    ["HS-2", checks({ central_line: true })],
    ["HS-3", checks({ hospitalized_or_acute: true })],
    ["HS-4", checks({ short_bowel: true })],
    ["HS-5", checks({ heart_valve: true })],
  ])("%s", (rule, over) => {
    const res = safetyGate(kb, input(over));
    expect(res).toMatchObject({
      status: "hard_stop",
      rules: [rule],
      cards: [],
      products: [],
    });
    expect(res?.warnings.map((w) => w.rule_id)).toEqual([rule]);
  });

  test("여러 HS가 참이면 HS 순서대로 모두", () => {
    const res = safetyGate(
      kb,
      input({
        ...checks({ heart_valve: true, central_line: true }),
        medications: ["immunosuppressant"],
      }),
    );
    expect(res?.rules).toEqual(["HS-1", "HS-2", "HS-5"]);
    expect(res?.warnings.map((w) => w.id)).toEqual([
      "w-hs-1",
      "w-hs-2",
      "w-hs-5",
    ]);
  });
});

describe("AG: 미선택·19세 미만은 차단, HS보다 먼저", () => {
  test.each([[null], ["minor" as const]])("age_gate=%s", (gate) => {
    const res = safetyGate(
      kb,
      input({ age_gate: gate, ...checks({ heart_valve: true }) }),
    );
    expect(res).toMatchObject({
      status: "age_blocked",
      rules: ["AG"],
      cards: [],
      products: [],
    });
    expect(res?.warnings.map((w) => w.id)).toEqual(["w-ag"]);
  });
});

describe("HS가 아닌 조건은 관문을 통과한다(SW는 F3)", () => {
  test.each([
    ["조건 없음", {}],
    ["최근 대수술(SW-5)", checks({ recent_surgery: true })],
    [
      "HS-1 외 약 전부",
      {
        medications: [
          "antibiotic",
          "antifungal",
          "glucose_lowering",
          "lipid_lowering",
          "other",
        ],
      } as Partial<UserInput>,
    ],
    [
      "임신·질환·식이",
      { pregnancy: "pregnant", diagnoses: ["diabetes"], diet: ["vegan"] },
    ],
  ] as [string, Partial<UserInput>][])("%s", (_name, over) => {
    expect(safetyGate(kb, input(over))).toBeNull();
  });
});

test("HS 판정은 KB에 의존하지 않는다(경고가 없어도 차단)", () => {
  const empty = { ...kb, warnings: [] } as Kb;
  expect(safetyGate(empty, input(checks({ short_bowel: true })))).toMatchObject(
    {
      status: "hard_stop",
      rules: ["HS-4"],
      warnings: [],
      cards: [],
    },
  );
  expect(hardStops(input(checks({ short_bowel: true })))).toEqual(["HS-4"]);
});

describe("모양이 틀린 입력은 통과시키지 않는다(fail-closed)", () => {
  const base = input() as unknown as Record<string, unknown>;
  test.each([
    ["입력 없음", null, "age_blocked"],
    ["age_gate 대문자", { ...base, age_gate: "Adult" }, "age_blocked"],
    ["age_gate 없음", { ...base, age_gate: undefined }, "age_blocked"],
    ["safety 없음", { ...base, safety: undefined }, "input_invalid"],
    ["safety 빈 객체", { ...base, safety: {} }, "input_invalid"],
    [
      "HS 키 오타",
      {
        ...base,
        safety: { ...NO_CHECKS, heart_valve: undefined, heartValve: true },
      },
      "input_invalid",
    ],
    [
      "HS 값이 문자열",
      { ...base, safety: { ...NO_CHECKS, heart_valve: "yes" } },
      "input_invalid",
    ],
    [
      "SW-5 값 누락",
      { ...base, safety: { ...NO_CHECKS, recent_surgery: undefined } },
      "input_invalid",
    ],
    ["medications 없음", { ...base, medications: undefined }, "input_invalid"],
    [
      "medications 문자열",
      { ...base, medications: "immunosuppressant" },
      "input_invalid",
    ],
    [
      "모르는 약 ID",
      { ...base, medications: ["IMMUNOSUPPRESSANT"] },
      "input_invalid",
    ],
    ["나이 범위 밖", { ...base, age: 12 }, "input_invalid"],
    ["나이 정수 아님", { ...base, age: "35" }, "input_invalid"],
    ["모르는 관심 영역", { ...base, domains: ["D9"] }, "input_invalid"],
  ])("%s → %s", (_name, raw, status) => {
    const res = safetyGate(kb, raw);
    expect(res).toMatchObject({ status, cards: [], products: [] });
    if (status === "input_invalid") {
      expect(res?.rules).toEqual([]);
      expect(res?.problem).toBeTruthy();
    }
  });
});
