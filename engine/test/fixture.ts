// 엔진 테스트용 KB·입력 생성기(예제 KB의 경고를 그대로 쓴다).
import example from "../../kb/examples/valid/minimal.kb.json";
import type { UserInput } from "../src/input";
import type { Approval, Domain, Kb, Strain } from "../src/types";

const base = example as Kb;

export function strain(id: string, over: Partial<Strain> = {}): Strain {
  return {
    ...(base.strains[0] as Strain),
    id,
    display_name: id,
    kb_status: "verified",
    contraindication_flags: [],
    ...over,
  };
}

export function approval(
  id: string,
  strain_ids: string[],
  over: Partial<Approval> = {},
): Approval {
  return { ...(base.approvals[0] as Approval), id, strain_ids, ...over };
}

/** 균주마다 인정 하나씩(도메인 일치 카드 후보 조건, §5.3). 기본은 개별인정. */
export function grant(
  strain_ids: string[],
  domains: Domain[] = ["D1"],
  over: Partial<Approval> = {},
): Approval[] {
  return strain_ids.map((id) =>
    approval(`ap-${id}`, [id], {
      type: "individual",
      level: "ingredient",
      domains,
      ...over,
    }),
  );
}

export function kbWith(parts: Partial<Kb>): Kb {
  return {
    ...base,
    strains: [],
    approvals: [],
    ...parts,
  } as Kb;
}

export function input(over: Partial<UserInput> = {}): UserInput {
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
