// 골든 결과 화면 비교 공용(G3 e2e-golden, J5 mobile/test-golden). 엔진 기대 JSON을 화면 모양으로 바꾸고,
// 화면 DOM을 같은 모양으로 읽는다. READ_SCREEN은 자기완결 식이라 실기기 원격 디버깅 콘솔에도 붙여 넣을 수 있다.
import { READ_WARNINGS } from "./warning-checks.mjs";

// 기대 문구는 PRD에서 그대로 옮긴다(엔진 상수를 가져오면 문구가 틀려도 같이 바뀌어 통과한다).
export const EMPTY_TEXTS = {
  no_qualified: [
    "선택하신 관심 영역에서 기준을 충족한 균주가 현재 지식베이스에 없습니다", // AC-2.6
    "증상이 있거나 섭취를 고민 중이면 의사·약사와 상담하세요.", // 상담 안내
  ],
};

/** 기대 JSON → 화면에 보여야 할 것. */
export function expectedView(e, kbVersion) {
  if (e.status !== "ok")
    return {
      result: e.status,
      texts: e.warnings.map((w) => w.text),
      cards: 0,
    };
  if (e.empty)
    return {
      result: "empty",
      reason: e.empty_reason,
      texts: [...EMPTY_TEXTS[e.empty_reason], `지식베이스 버전 ${kbVersion}`],
      cards: 0,
    };
  return {
    result: "ok",
    sections: e.sections.map((s) => ({
      domain: s.domain,
      cards: s.cards.map((c) => [c.strain_id, c.level, c.display_name]),
    })),
    kbVersion,
  };
}

/** 결과 DOM → expectedView와 같은 모양. KB 버전은 화면 문구에서 읽는다. */
export const READ_VIEW = `(() => {
  const root = document.querySelector("[data-result]");
  const result = root?.dataset.result ?? null;
  const shown = document.querySelector('[data-step="result"]')?.textContent ?? "";
  const kb = /지식베이스 버전 ([0-9]+\\.[0-9]+\\.[0-9]+)/.exec(shown)?.[1] ?? null;
  if (result === "ok")
    return { result, sections: [...root.querySelectorAll("[data-domain]")].map((s) => ({
      domain: s.dataset.domain,
      cards: [...s.querySelectorAll("[data-strain]")].map((li) =>
        [li.dataset.strain, li.dataset.level, li.querySelector(".strain-name").textContent]),
    })), kbVersion: kb };
  // 빈 결과·차단: 문구 전체와 카드·섹션 0개
  const texts = [...(root?.querySelectorAll("p") ?? [])].map((p) => p.textContent);
  const cards = document.querySelectorAll("[data-strain],[data-domain]").length;
  if (result === "empty")
    return { result, reason: root.dataset.emptyReason, texts, cards };
  return { result, texts, cards };
})()`;

/** 19세 미만 나이를 넣었을 때 정보 입력 화면에 보여야 할 것(별도 차단 화면 없음). */
export const ADULT_ONLY_VIEW = {
  result: "adult_only",
  alert: "성인만 사용할 수 있습니다",
  submit_disabled: true,
};

/**
 * 시나리오 끝 화면(결과·19세 미만 정보 입력) → { view, warnings, products }.
 * 19세 미만이면 성인 알림이 보이고 다음 버튼이 꺼져 있어야 한다. 경고 위치는 결과 단계에서만 읽는다.
 */
export const READ_SCREEN = `(() => {
  const products = document.querySelectorAll("[data-products],[data-product]").length;
  const info = document.querySelector('[data-step="input"]');
  if (info) return { view: { result: "adult_only",
    alert: info.querySelector("[data-adult-only]")?.textContent ?? null,
    submit_disabled: !!info.querySelector('button[type="submit"]')?.disabled }, warnings: null, products };
  if (!document.querySelector('[data-step="result"]')) return { view: null, warnings: null, products };
  return { view: ${READ_VIEW}, warnings: ${READ_WARNINGS(0)}, products };
})()`;
