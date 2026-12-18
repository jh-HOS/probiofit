// SW-1~SW-6 경고와 임신 고정 안내(SESSION_PLAN F3, PRD F-5·§5.3 4·7단계).
// safetyGate를 통과한(검증된) 입력에만 쓴다. 문구는 모두 KB warnings에서 rule_id로 가져온다.
// 문구를 엔진에 하드코딩하지 않는다: SW-2 간격 수치(OQ-14)·효모 고유 안전성(OQ-20)은 KB 검수 몫.

import type { UserInput } from "./input.ts";
import type { Kb, RuleId, Strain, Warning } from "./types.ts";

export type SoftRule = "SW-1" | "SW-2" | "SW-3" | "SW-4" | "SW-5" | "SW-6";

/** 참인 SW 규칙을 SW-1 → SW-6 순서로. */
export function softRules(input: UserInput): SoftRule[] {
  const meds = input.medications;
  const hits: [SoftRule, boolean][] = [
    ["SW-1", input.pregnancy !== "none"], // 임신·수유
    ["SW-2", meds.includes("antibiotic")],
    ["SW-3", meds.includes("antifungal")],
    [
      "SW-4", // 혈당강하제·지질저하제, 또는 진단받은 질환 있음
      meds.includes("glucose_lowering") ||
        meds.includes("lipid_lowering") ||
        input.diagnoses.length > 0,
    ],
    ["SW-5", input.safety.recent_surgery],
    ["SW-6", input.diet.some((d) => d !== "general")], // 비건·유당 민감·유제품 알레르기
  ];
  return hits.filter(([, on]) => on).map(([rule]) => rule);
}

export interface SoftWarnings {
  rules: SoftRule[];
  /** SW-1 고정 배너(결과 최상단). 임신·수유가 아니면 null */
  banner: Warning | null;
  /** SW-2~SW-6 경고(SW-1은 배너로만) */
  warnings: Warning[];
  /** 임신·수유이면 균주 카드마다 붙이는 PREG_NOTICE. 아니면 null */
  cardNotice: Warning | null;
}

function first(kb: Kb, rule: RuleId): Warning | null {
  return kb.warnings.find((w) => w.rule_id === rule) ?? null;
}

export function softWarnings(kb: Kb, input: UserInput): SoftWarnings {
  const rules = softRules(input);
  const pregnant = rules.includes("SW-1");
  return {
    rules,
    banner: pregnant ? first(kb, "SW-1") : null,
    warnings: rules
      .filter((r) => r !== "SW-1")
      .flatMap((r) => kb.warnings.filter((w) => w.rule_id === r)),
    cardNotice: pregnant ? first(kb, "PREG_NOTICE") : null,
  };
}

/** 사용자 soft 플래그(균주 contraindication_flags와 대조). SW-3 항진균제 → 효모. */
export function userSoftFlags(
  input: UserInput,
): Strain["contraindication_flags"] {
  return input.medications.includes("antifungal") ? ["yeast"] : [];
}

export type SoftExclusion = "contraindication";

/** §5.3 4단계 중 SW에 딸린 제외 사유. 빈 배열이면 남긴다(임신·수유는 제외하지 않고 카드 안내로만). */
export function softExclusions(
  strain: Strain,
  input: UserInput,
): SoftExclusion[] {
  const flags = userSoftFlags(input);
  return strain.contraindication_flags.some((f) => flags.includes(f))
    ? ["contraindication"]
    : [];
}
