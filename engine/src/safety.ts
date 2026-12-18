// 안전 분기(SESSION_PLAN F2, PRD F-5·§5.3 1~2단계·부록 C.1 안전 분기).
// AG 또는 HS-1~HS-5 중 하나라도 참이면 추천·제품 카드 0개와 상담 안내만 돌려준다(AC-5.1).
// 이 관문은 후보 선택·정렬보다 먼저 실행한다(AC-5.2). 통과하면 null.
// 순서: AG(age_gate가 정확히 "adult"가 아니면 차단) → 입력 모양 검사(틀리면 input_invalid로
// 차단, fail-closed) → HS. 입력은 UI 상태에서 오므로 런타임 타입을 믿지 않는다.
// 경고가 비는 경우: KB에 해당 rule_id 경고가 없을 때뿐이며, 발행 검증이 AG·HS 경고 존재를 강제한다.

import { inputProblem, type UserInput } from "./input.ts";
import type { Kb, RuleId, Warning } from "./types.ts";

export type HardStopRule = "HS-1" | "HS-2" | "HS-3" | "HS-4" | "HS-5";

/** 차단 결과. 카드 배열은 타입으로 항상 비어 있다. */
export interface BlockedResult {
  status: "age_blocked" | "input_invalid" | "hard_stop";
  rules: ("AG" | HardStopRule)[]; // input_invalid이면 빈 배열
  problem?: string; // input_invalid일 때 첫 문제(개발·로그 없는 화면 표시용)
  warnings: Warning[];
  cards: [];
  products: [];
}

export function ageBlocked(input: unknown): boolean {
  return (input as { age_gate?: unknown } | null)?.age_gate !== "adult";
}

/** 참인 HS 규칙을 HS-1 → HS-5 순서로. 검증된 입력 전제: 외부 입력은 safetyGate를 거친다. */
export function hardStops(
  input: Pick<UserInput, "safety" | "medications">,
): HardStopRule[] {
  const s = input.safety;
  const hits: [HardStopRule, boolean][] = [
    [
      "HS-1",
      s.immunocompromised ||
        // HS-1: 면역저하 상태 또는 면역억제제·항암제·고용량 스테로이드 복용(§5.4)
        input.medications.includes("immunosuppressant"),
    ],
    ["HS-2", s.central_line],
    ["HS-3", s.hospitalized_or_acute],
    ["HS-4", s.short_bowel],
    ["HS-5", s.heart_valve],
  ];
  return hits.filter(([, on]) => on).map(([rule]) => rule);
}

function warningsFor(kb: Kb, rules: RuleId[]): Warning[] {
  return rules.flatMap((rule) => kb.warnings.filter((w) => w.rule_id === rule));
}

export function safetyGate(kb: Kb, input: unknown): BlockedResult | null {
  if (ageBlocked(input)) {
    return block("age_blocked", ["AG"], kb);
  }
  const problem = inputProblem(input);
  if (problem !== null) {
    return { ...block("input_invalid", [], kb), problem };
  }
  const hs = hardStops(input as UserInput);
  return hs.length > 0 ? block("hard_stop", hs, kb) : null;
}

function block(
  status: BlockedResult["status"],
  rules: BlockedResult["rules"],
  kb: Kb,
): BlockedResult {
  return {
    status,
    rules,
    warnings: warningsFor(kb, rules),
    cards: [],
    products: [],
  };
}
