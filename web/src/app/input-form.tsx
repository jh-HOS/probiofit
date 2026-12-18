"use client";

import {
  AGE_MAX,
  AGE_MIN,
  DIAGNOSES,
  DIETS,
  DOMAINS,
  MEDICATIONS,
  PREGNANCIES,
  type SAFETY_KEYS,
  SEXES,
  type UserInput,
} from "@probiofit/engine";
import {
  ADULT_ONLY,
  type FormProps,
  HARD_KEYS,
  HEALTH_KEYS,
  INFO_KEYS,
  isMinor,
  kit,
  NONE,
  StepForm,
  SURGERY,
  toInput,
} from "./input-kit";

export { type Draft, EMPTY_DRAFT } from "./input-kit";

// 두 입력 화면(정보 입력 · 현재 건강 상태). 공용 상태·검사·질문 틀은 input-kit.tsx.

/** 정보 입력: 나이·성별·임신/수유·관심 영역. 초안은 부모(Session)가 들고 있다(H3). */
export function InfoForm(props: FormProps & { onNext: () => void }) {
  const { draft: d } = props;
  const { setting, checks, radios, set } = kit(props);
  const male = d.sex === "male";
  const questions = {
    age: (
      <>
        {/* 안내는 label 밖에 두고 aria-describedby로만 잇는다(스크린 리더 중복 낭독 방지). */}
        <div className="age-row">
          <label className="field">
            {setting("age").text}{" "}
            <input
              type="number"
              name="age"
              inputMode="numeric"
              placeholder={`${AGE_MIN}~${AGE_MAX}`}
              min={AGE_MIN}
              max={AGE_MAX}
              step={1}
              value={d.age}
              aria-describedby="age-adult-only"
              onChange={(e) => set({ age: e.target.value })}
            />
          </label>
          <span id="age-adult-only" className="muted age-note">
            {ADULT_ONLY}
          </span>
        </div>
        {isMinor(d.age) && (
          <p role="alert" data-adult-only="">
            {ADULT_ONLY}
          </p>
        )}
      </>
    ),
    // 남 → 임신·수유 "해당 없음" 고정. 남에서 다른 값으로 바꾸면 다시 직접 고르게 비운다.
    sex: radios("sex", SEXES, (id) => ({
      sex: id,
      pregnancy: id === "male" ? NONE : male ? null : d.pregnancy,
    })),
    pregnancy: radios(
      "pregnancy",
      PREGNANCIES,
      (id) => ({ pregnancy: id }),
      male,
    ),
    domains: (
      <>
        {checks("domains", DOMAINS, false)}
        <p className="muted" role="status">
          관심 영역 {d.domains.length}개 선택
        </p>
      </>
    ),
  };
  return (
    <StepForm
      props={props}
      questions={questions}
      keys={INFO_KEYS}
      submitLabel="다음"
      onNext={props.onNext}
    />
  );
}

/** 현재 건강 상태: 1 섭취 식단 · 2 진단 질환 · 3 복용 약 · 4 최근 대수술 · 안전성 체크. */
export function HealthForm(
  props: FormProps & { onSubmit: (input: UserInput) => void },
) {
  const { draft: d } = props;
  const { setting, ordered, checks, set } = kit(props);
  /** 예·아니오 한 줄(항목·예·아니오). 값은 엔진 safety 키로 둔다. */
  const yesNo = (k: (typeof SAFETY_KEYS)[number], label: string) => (
    <fieldset key={k} className="yesno">
      <legend>{label}</legend>
      {ordered(["yes", "no"] as const, "answer.").map((v) => (
        <label key={v} className="opt">
          <input
            type="radio"
            name={`safety_${k}`}
            value={v}
            checked={d.safety[k] === v}
            onChange={() => set({ safety: { ...d.safety, [k]: v } })}
          />{" "}
          {setting(`answer.${v}`).text}
        </label>
      ))}
    </fieldset>
  );
  const questions = {
    diet: checks("diet", DIETS, false),
    diagnoses: checks("diagnoses", DIAGNOSES, true),
    medications: checks("medications", MEDICATIONS, true),
    // 최근 대수술: 주의 안내(SW-5)라 안전성 체크(이용 불가)와 분리한 독립 질문.
    recent_surgery: yesNo(SURGERY, setting(SURGERY).text),
    safety: (
      <fieldset>
        <legend className="safety-legend">
          <span>{setting("safety").text}</span>
          <span className="muted">{setting("safety.note").text}</span>
        </legend>
        {ordered(HARD_KEYS, "safety.").map((k) =>
          yesNo(k, setting(`safety.${k}`).text),
        )}
      </fieldset>
    ),
  };
  return (
    <StepForm
      props={props}
      questions={questions}
      keys={HEALTH_KEYS}
      submitLabel="결과 보기"
      onNext={() => props.onSubmit(toInput(d))}
    />
  );
}
