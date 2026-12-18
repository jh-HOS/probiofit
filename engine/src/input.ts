// 엔진 입력(PRD F-1). 브라우저 메모리 상태에만 있고 어디로도 보내지 않는다(AC-1.2).
// 값은 화면 문구가 아니라 고정 ID다. 문구는 UI(G2)가 붙인다.

import type { Domain } from "./types.ts";

export const SEXES = ["female", "male", "undisclosed"] as const;
export const PREGNANCIES = ["pregnant", "lactating", "none"] as const;
export const DIAGNOSES = ["diabetes", "dyslipidemia", "obesity"] as const;
export const DIETS = [
  "general",
  "vegan",
  "lactose_sensitive",
  "dairy_allergy",
] as const;
export const MEDICATIONS = [
  "antibiotic", // 항생제(현재·최근 2주)
  "immunosuppressant", // 면역억제제·항암제·고용량 스테로이드
  "antifungal",
  "glucose_lowering",
  "lipid_lowering",
  "other",
] as const;
export const DOMAINS = [
  "D1",
  "D2",
  "D3",
  "D4",
] as const satisfies readonly Domain[];
/** recent_surgery는 SW-5(soft), 나머지는 HS-1~HS-5. */
export const SAFETY_KEYS = [
  "immunocompromised", // HS-1
  "central_line", // HS-2
  "hospitalized_or_acute", // HS-3
  "short_bowel", // HS-4
  "heart_valve", // HS-5
  "recent_surgery", // SW-5
] as const;
export const AGE_MIN = 19;
export const AGE_MAX = 100;

export type AgeGate = "adult" | "minor"; // "19세 이상입니다" / "19세 미만입니다"
export type Sex = (typeof SEXES)[number];
export type Pregnancy = (typeof PREGNANCIES)[number];
export type Diagnosis = (typeof DIAGNOSES)[number];
export type Diet = (typeof DIETS)[number];
export type Medication = (typeof MEDICATIONS)[number];
export type SafetyChecks = Record<(typeof SAFETY_KEYS)[number], boolean>;

/** "없음" 선택은 빈 배열로 나타낸다. */
export interface UserInput {
  age_gate: AgeGate | null; // 미선택이면 null → AG 차단
  age: number;
  sex: Sex;
  pregnancy: Pregnancy;
  diagnoses: Diagnosis[];
  domains: Domain[];
  diet: Diet[];
  medications: Medication[];
  safety: SafetyChecks;
}

/**
 * 성인 확인 뒤 입력의 런타임 모양 검사. 문제가 있으면 첫 문제를, 없으면 null.
 * 안전 관문은 모르는 값을 "해당 없음"으로 읽지 않고 차단한다(fail-closed).
 */
export function inputProblem(raw: unknown): string | null {
  if (!isObject(raw)) return "입력이 객체가 아님";
  const age = raw.age;
  if (
    !Number.isInteger(age) ||
    (age as number) < AGE_MIN ||
    (age as number) > AGE_MAX
  ) {
    return `age는 ${AGE_MIN}~${AGE_MAX} 정수`;
  }
  if (!oneOf(raw.sex, SEXES)) return "sex 값 오류";
  if (!oneOf(raw.pregnancy, PREGNANCIES)) return "pregnancy 값 오류";
  const lists: [string, readonly string[]][] = [
    ["diagnoses", DIAGNOSES],
    ["domains", DOMAINS],
    ["diet", DIETS],
    ["medications", MEDICATIONS],
  ];
  for (const [key, allowed] of lists) {
    const v = raw[key];
    if (!Array.isArray(v) || !v.every((x) => oneOf(x, allowed)))
      return `${key} 값 오류`;
  }
  const safety = raw.safety;
  if (!isObject(safety)) return "safety 없음";
  for (const key of SAFETY_KEYS) {
    if (typeof safety[key] !== "boolean") return `safety.${key}는 true/false`;
  }
  return null;
}

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function oneOf(v: unknown, allowed: readonly string[]): boolean {
  return typeof v === "string" && allowed.includes(v);
}
