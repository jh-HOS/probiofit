"use client";

import {
  AGE_MAX,
  AGE_MIN,
  DIAGNOSES,
  DIETS,
  DOMAINS,
  type Kb,
  MEDICATIONS,
  PREGNANCIES,
  SAFETY_KEYS,
  type SafetyChecks,
  SEXES,
  type UserInput,
} from "@probiofit/engine";
import type { Dispatch, ReactNode, SetStateAction } from "react";
import { displaySettings } from "./display";

// 정보 입력 → 현재 건강 상태(SESSION_PLAN G2, PRD F-1). 값은 부모 React 상태에만 있다(AC-1.2, NFR-1).
// 진단 질환은 경고 전용, 관심 영역만 추천 도메인을 정한다(둘을 다른 화면으로 분리).
// 안전과 직결된 항목(임신·수유, 복용 약, 안전성 체크)은 기본값을 두지 않는다: 건너뛰면
// "해당 없음"으로 읽혀 경고·차단이 빠지므로, 직접 고르기 전에는 다음 단계를 막는다.
// 예외: 성별 "남"이면 임신·수유는 "해당 없음"으로 고정한다(선택 불가).
// 성인 확인은 나이 칸이 맡는다. 19세 미만이면 안내를 띄우고 다음으로 넘어가지 않는다.

export const NONE = "none"; // 다중 선택의 "없음"(다른 항목과 함께 고를 수 없음)
type Multi<T extends string> = (T | typeof NONE)[];
type YesNo = "yes" | "no";
export const ADULT_ONLY = "성인만 사용할 수 있습니다";

export interface Draft {
  age: string;
  sex: string | null;
  pregnancy: string | null;
  diagnoses: Multi<string>;
  domains: string[];
  diet: string[];
  medications: Multi<string>;
  safety: Partial<Record<keyof SafetyChecks, YesNo>>;
}

export const EMPTY_DRAFT: Draft = {
  age: "",
  sex: null,
  pregnancy: null,
  diagnoses: [],
  domains: [],
  diet: [],
  medications: [],
  safety: {},
};

export const INFO_KEYS = ["age", "sex", "pregnancy", "domains"] as const;
/** 최근 대수술(SW-5)은 주의 안내라 "이용 불가" 안전성 체크와 따로 묻는다. */
export const SURGERY = "recent_surgery" satisfies keyof SafetyChecks;
export const HARD_KEYS = SAFETY_KEYS.filter((k) => k !== SURGERY);

export const HEALTH_KEYS = [
  "diet",
  "diagnoses",
  "medications",
  "recent_surgery",
  "safety",
] as const;

function ageNumber(s: string): number | null {
  return /^\d{1,3}$/.test(s.trim()) ? Number(s.trim()) : null;
}

function parseAge(s: string): number | null {
  const n = ageNumber(s);
  return n !== null && n >= AGE_MIN && n <= AGE_MAX ? n : null;
}

/** 숫자는 맞지만 19세 미만(성인 아님). */
export const isMinor = (s: string) => {
  const n = ageNumber(s);
  return n !== null && n < AGE_MIN;
};

/** 아직 고르지 않은 필수 항목의 이름. */
function missing(d: Draft, keys: readonly string[]): string[] {
  const gap: Record<string, boolean> = {
    age: parseAge(d.age) === null,
    sex: d.sex === null,
    pregnancy: d.pregnancy === null,
    domains: d.domains.length === 0,
    diet: false,
    diagnoses: d.diagnoses.length === 0,
    medications: d.medications.length === 0,
    recent_surgery: d.safety[SURGERY] === undefined,
    safety: HARD_KEYS.some((k) => d.safety[k] === undefined),
  };
  return keys.filter((k) => gap[k]);
}

/** 빈 항목이 없을 때만 부른다. 나이 검사를 통과했으므로 성인으로 넘긴다. "없음"은 빈 배열. */
export function toInput(d: Draft): UserInput {
  const strip = (v: string[]) => v.filter((x) => x !== NONE);
  return {
    age_gate: "adult",
    age: parseAge(d.age) as number,
    sex: d.sex as UserInput["sex"],
    pregnancy: d.pregnancy as UserInput["pregnancy"],
    diagnoses: strip(d.diagnoses) as UserInput["diagnoses"],
    // Only the four clinical domains have grading rules. Keep every product topic in the draft.
    domains: DOMAINS.filter((id) => d.domains.includes(id)),
    diet: d.diet as UserInput["diet"],
    medications: strip(d.medications) as UserInput["medications"],
    safety: Object.fromEntries(
      SAFETY_KEYS.map((k) => [k, d.safety[k] === "yes"]),
    ) as SafetyChecks,
  };
}

/** 체크 토글. withNone이면 "없음"과 다른 항목은 서로를 지운다. */
function toggle(list: string[], value: string, withNone: boolean): string[] {
  if (list.includes(value)) return list.filter((x) => x !== value);
  if (!withNone) return [...list, value];
  return value === NONE ? [NONE] : [...list.filter((x) => x !== NONE), value];
}

export type FormProps = {
  kb: Kb;
  draft: Draft;
  setDraft: Dispatch<SetStateAction<Draft>>;
};

export function kit({ kb, draft: d, setDraft }: FormProps) {
  const set = (patch: Partial<Draft>) =>
    setDraft((prev) => ({ ...prev, ...patch }));
  const { setting, ordered } = displaySettings(kb);

  const checks = (
    key: "diagnoses" | "domains" | "diet" | "medications",
    ids: readonly string[],
    withNone: boolean,
  ) => (
    <fieldset>
      <legend>{setting(key).text}</legend>
      <div className={key === "domains" ? "interest-options" : undefined}>
        {ordered([...ids, ...(withNone ? [NONE] : [])], `${key}.`).map((id) => (
          <label key={id} className="opt">
            <input
              type="checkbox"
              name={key}
              value={id}
              checked={d[key].includes(id)}
              onChange={() => set({ [key]: toggle(d[key], id, withNone) })}
            />{" "}
            {setting(`${key}.${id}`).text}
          </label>
        ))}
      </div>
    </fieldset>
  );

  const radios = (
    key: "sex" | "pregnancy",
    ids: readonly string[],
    pick: (id: string) => Partial<Draft>,
    disabled = false,
  ) => (
    <fieldset disabled={disabled}>
      <legend>{setting(key).text}</legend>
      {ordered(ids, `${key}.`).map((id) => (
        <label key={id} className="opt">
          <input
            type="radio"
            name={key}
            value={id}
            checked={d[key] === id}
            onChange={() => set(pick(id))}
          />{" "}
          {setting(`${key}.${id}`).text}
        </label>
      ))}
    </fieldset>
  );
  return { set, setting, ordered, checks, radios };
}

/** 한 단계의 질문 묶음·미입력 안내·다음 버튼(공용). */
export function StepForm({
  props,
  questions,
  keys,
  submitLabel,
  onNext,
}: {
  props: FormProps;
  questions: Record<string, ReactNode>;
  keys: readonly string[];
  submitLabel: string;
  onNext: () => void;
}) {
  const { draft: d, setDraft } = props;
  const { setting, ordered } = displaySettings(props.kb);
  const gaps = missing(d, keys);
  // 최근 대수술 답은 safety 안에 있으므로 safety를 비우는 것으로 지운다(없는 키를 만들지 않음).
  const fields = [...new Set(keys.map((k) => (k === SURGERY ? "safety" : k)))];
  const clear = () =>
    setDraft((prev) => ({
      ...prev,
      ...Object.fromEntries(
        fields.map((k) => [k, EMPTY_DRAFT[k as keyof Draft]]),
      ),
    }));
  return (
    <form
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (missing(d, keys).length === 0) onNext();
      }}
    >
      {ordered(Object.keys(questions)).map((key) => (
        <div key={key} data-question={key}>
          {questions[key]}
        </div>
      ))}
      <p className="muted">입력값은 이 기기 밖으로 전송되지 않습니다.</p>
      {gaps.length > 0 && (
        <p id="input-gaps" data-gaps="">
          아직 고르지 않은 항목:{" "}
          {gaps
            .map((id) =>
              id === "age"
                ? `${setting(id).text}(${AGE_MIN}~${AGE_MAX})`
                : setting(id).text,
            )
            .join(", ")}
        </p>
      )}
      {gaps.length > 0 && (
        <button
          className="secondary"
          type="button"
          onClick={(e) => {
            const group = e.currentTarget.form?.querySelector(
              `[data-question="${gaps[0]}"]`,
            );
            group
              ?.querySelector<HTMLInputElement>(
                gaps[0] === "safety"
                  ? ".yesno:not(:has(:checked)) input"
                  : "input:not(:disabled)",
              )
              ?.focus();
          }}
        >
          첫 미입력 항목으로 이동
        </button>
      )}
      <button
        type="submit"
        disabled={gaps.length > 0}
        aria-describedby={gaps.length > 0 ? "input-gaps" : undefined}
      >
        {submitLabel}
      </button>{" "}
      <button
        type="button"
        className="secondary"
        data-action="clear"
        onClick={clear}
      >
        입력 지우기
      </button>
    </form>
  );
}
