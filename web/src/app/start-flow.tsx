"use client";

import {
  type Kb,
  recommendWithoutProducts,
  type UserInput,
} from "@probiofit/engine";
import { useEffect, useState } from "react";
import { recommend } from "../generated/features";
import { useBack } from "./back-nav";
import { type Draft, EMPTY_DRAFT, HealthForm, InfoForm } from "./input-form";
import { ResultView } from "./result-view";
import { RESULT_DISCLAIMER } from "./warning-notes";

// 시작 → 정보 입력 → 현재 건강 상태 → 결과 흐름(SESSION_PLAN G1, PRD F-1 AC-1.1, 부록 C.1 P0).
// 성인 확인은 정보 입력의 나이 칸이 맡는다(19세 미만이면 안내만, 다음으로 못 감).
// 입력은 이 컴포넌트의 React 상태에만 둔다. URL·storage·cookie에 쓰지 않는다(AC-1.2, NFR-1).
// 새로 시작하면 Session을 key로 다시 만들어 안쪽 상태를 통째로 버린다(C.1 세션 초기화).
// KbGate가 현재 운영 제한을 적용한 KB를 넘긴다. 결과는 엔진 recommend를 그대로 그린다(G3).
// recommend는 빌드 플래그에 따라 생성 파일이 고른다(OFF면 제품 없는 버전, G6).

type FlowProps = { kb: Kb | null; productMatch: boolean };

export function StartFlow({ kb, productMatch }: FlowProps) {
  const [session, setSession] = useState(0);
  return (
    <Session
      key={session}
      kb={kb}
      productMatch={productMatch}
      onReset={() => setSession((n) => n + 1)}
    />
  );
}

type Step = "start" | "input" | "health" | "result";

function Friends() {
  return (
    <svg
      aria-hidden="true"
      className="friends"
      viewBox="0 0 340 236"
      width="340"
      height="236"
      fill="#242449"
    >
      <ellipse cx="170" cy="207" rx="122" ry="11" fill="#E3E6FA" />
      <path
        fill="#FFCF55"
        d="M55 37Q58 56 74 57Q58 60 55 77Q52 60 36 57Q52 55 55 37M290 74Q293 86 303 88Q293 90 290 102Q288 90 277 88Q287 86 290 74"
      />
      <circle cx="89" cy="24" r="5" fill="#FFB9AB" />
      <circle cx="306" cy="137" r="6" fill="#94E7CD" />
      <path
        fill="#4645BC"
        d="M236 43C215 31 225 16 237 26C249 12 263 30 236 43"
      />
      <g transform="translate(170 124) rotate(12) scale(1.15)">
        <rect x="-58" y="-73" width="116" height="146" rx="58" fill="#94E7CD" />
        <path
          d="M-39 -34Q-34 -48 -21 -52"
          stroke="white"
          strokeWidth="8"
          strokeLinecap="round"
          opacity=".7"
        />
        <ellipse cx="-19" cy="-6" rx="5" ry="7" />
        <ellipse cx="19" cy="-6" rx="5" ry="7" />
        <path
          d="M-7 2Q0 13 7 2"
          fill="none"
          stroke="#242449"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <ellipse cx="-33" cy="6" rx="9" ry="5" fill="#FF909A" />
        <ellipse cx="33" cy="6" rx="9" ry="5" fill="#FF909A" />
      </g>
      <g transform="translate(88 161) rotate(-17) scale(0.68)">
        <rect x="-58" y="-73" width="116" height="146" rx="58" fill="#FFB9AB" />
        <path
          d="M-39 -34Q-34 -48 -21 -52"
          stroke="white"
          strokeWidth="8"
          strokeLinecap="round"
          opacity=".7"
        />
        <ellipse cx="-19" cy="-6" rx="5" ry="7" />
        <ellipse cx="19" cy="-6" rx="5" ry="7" />
        <path
          d="M-7 2Q0 13 7 2"
          fill="none"
          stroke="#242449"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <ellipse cx="-33" cy="6" rx="9" ry="5" fill="#FF909A" />
        <ellipse cx="33" cy="6" rx="9" ry="5" fill="#FF909A" />
      </g>
      <g transform="translate(251 169) rotate(15) scale(0.56)">
        <rect x="-58" y="-73" width="116" height="146" rx="58" fill="#BCB7FF" />
        <path
          d="M-39 -34Q-34 -48 -21 -52"
          stroke="white"
          strokeWidth="8"
          strokeLinecap="round"
          opacity=".7"
        />
        <ellipse cx="-19" cy="-6" rx="5" ry="7" />
        <ellipse cx="19" cy="-6" rx="5" ry="7" />
        <path
          d="M-7 2Q0 13 7 2"
          fill="none"
          stroke="#242449"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <ellipse cx="-33" cy="6" rx="9" ry="5" fill="#FF909A" />
        <ellipse cx="33" cy="6" rx="9" ry="5" fill="#FF909A" />
      </g>
    </svg>
  );
}

function Progress({ current }: { current: string }) {
  return (
    <div className="journey">
      {["정보 입력", "현재 건강 상태", "결과"].map((label) => (
        <span key={label} aria-current={label === current ? "step" : undefined}>
          {label}
        </span>
      ))}
    </div>
  );
}

function Session({
  kb,
  productMatch,
  onReset,
}: FlowProps & { onReset: () => void }) {
  const [step, setStep] = useState<Step>("start");
  const [input, setInput] = useState<UserInput | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  useEffect(() => {
    if (step !== "start") {
      document
        .querySelector<HTMLElement>("[data-step] h2")
        ?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }, [step]);
  // 뒤로 가기(H3): 결과 → 건강 상태 → 정보 입력(초안 유지) → 시작.
  useBack(step !== "start" && kb !== null, () => {
    const prev =
      step === "result" ? "health" : step === "health" ? "input" : "start";
    setStep(prev);
    return prev !== "start";
  });

  if (step === "start" || kb === null) {
    return (
      <section data-step="start">
        <Friends />
        <h2>나에게 맞는 균주 찾기</h2>
        <p>
          관심 있는 건강 주제를 고르면
          <br />
          관련 균주와 연구 근거를 보여드려요.
        </p>
        <button
          type="button"
          disabled={kb === null}
          onClick={() => setStep("input")}
        >
          시작하기 <span aria-hidden="true">　→</span>
        </button>
        <p className="muted">
          19세 이상 이용 가능 · 입력값은 이 기기에만 남아요.
        </p>
        <p className="muted">의료 진단이나 처방을 대신하지 않습니다.</p>
      </section>
    );
  }

  const reset = (
    <button
      type="button"
      className="secondary"
      data-action="reset"
      onClick={onReset}
    >
      처음으로
    </button>
  );

  if (step === "input" || step === "health") {
    const info = step === "input";
    const title = info ? "정보 입력" : "현재 건강 상태";
    return (
      <section data-step={step} aria-labelledby="input-title">
        <Progress current={title} />
        <div className="step-heading">
          <h2 tabIndex={-1} id="input-title">
            {title}
          </h2>
          <Friends />
        </div>
        {info ? (
          <InfoForm
            kb={kb}
            draft={draft}
            setDraft={setDraft}
            onNext={() => setStep("health")}
          />
        ) : (
          <HealthForm
            kb={kb}
            draft={draft}
            setDraft={setDraft}
            onSubmit={(v) => {
              setInput(v);
              setStep("result");
            }}
          />
        )}
        <p>{reset}</p>
      </section>
    );
  }

  if (step === "result" && input !== null) {
    // 입력은 메모리에만 있다. 결과는 렌더마다 다시 계산한다(순수·결정적, NFR-7).
    const calculate = productMatch ? recommend : recommendWithoutProducts;
    const result = calculate(kb, input);
    return (
      <section data-step="result" aria-labelledby="result-title">
        <Progress current="결과" />
        <div className="step-heading">
          <h2 tabIndex={-1} id="result-title">
            결과
          </h2>
          <Friends />
        </div>
        <div className="result-tools">
          <button
            type="button"
            className="secondary"
            onClick={() => setStep("input")}
          >
            조건 수정
          </button>
        </div>
        <p data-disclaimer>{RESULT_DISCLAIMER}</p>
        <ResultView kb={kb} result={result} />
        <p>{reset}</p>
      </section>
    );
  }

  // 결과 단계는 입력을 넣은 뒤에만 열린다(input === null인 결과는 도달 불가).
  return null;
}
