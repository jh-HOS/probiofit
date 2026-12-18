// G5 경고 위치·문구 검사(e2e-golden.mjs가 결과 단계 시나리오마다 실행, PRD F-5).
// 결과 상단 면책(AC-5.4), SW-1 고정 배너, SW-2~6 경고와 출처(A-S3), 카드마다 PREG_NOTICE(P3: 카드 수 = 문구 수),
// HS 차단이면 배너·SW·카드 0. 위치는 문서 순서로 본다: 면책 → 배너 → SW 경고 → 결과 본문.
// PRD가 문구를 고정한 경고는 PRD 문자열과도 대조한다(화면 코드의 상수를 가져오지 않는다).

const DISCLAIMER = "이 정보는 진단·치료를 대신하지 않습니다"; // AC-5.4
const PRD_TEXTS = {
  "SW-2": "항생제를 복용 중이면 섭취 시점을 약사와 상담하세요.",
  "SW-3": "항진균제를 복용 중이면 효모 균주 섭취를 약사와 상담하세요.",
  "SW-4":
    "복용 중인 약을 임의로 바꾸거나 중단하지 마세요. 의사·약사와 상담하세요.",
  PREG_NOTICE:
    "식약처 인정은 임신·수유 중 안전성을 확인한 것이 아닙니다. 섭취 전 의사와 상담하세요.",
};

/**
 * 골든 expected에 없는 경우를 채우는 화면 전용 시나리오(순위 비교는 하지 않음, 카드 1개 이상 전제):
 * SW-2·3·5, 그리고 배너와 SW 경고가 함께 나올 때의 순서, 두 도메인 여러 카드의 카드별 PREG_NOTICE.
 */
export const EXTRA_SCENARIOS = [
  {
    id: "web-sw-2-3-5-6",
    input: {
      age_gate: "adult",
      age: 45,
      sex: "male",
      pregnancy: "none",
      diagnoses: [],
      domains: ["D1"],
      diet: ["vegan"],
      medications: ["antibiotic", "antifungal"],
      safety: {
        immunocompromised: false,
        central_line: false,
        hospitalized_or_acute: false,
        short_bowel: false,
        heart_valve: false,
        recent_surgery: true,
      },
    },
    rules: ["SW-2", "SW-3", "SW-5", "SW-6"],
    minCards: 1,
  },
  {
    id: "web-sw-1-2",
    input: {
      age_gate: "adult",
      age: 31,
      sex: "female",
      pregnancy: "pregnant",
      diagnoses: [],
      domains: ["D1", "D2"],
      diet: ["general"],
      medications: ["antibiotic"],
      safety: {
        immunocompromised: false,
        central_line: false,
        hospitalized_or_acute: false,
        short_bowel: false,
        heart_valve: false,
        recent_surgery: false,
      },
    },
    rules: ["SW-1", "SW-2"],
    minCards: 2, // 임신 입력도 같은 카드를 보여 주므로 2장 이상(골든 KB 기준)
  },
];

/** 규칙의 KB 경고 전부를 [문구, 출처 제목]으로(엔진처럼 같은 rule_id는 모두). PRD 고정 문구도 대조. */
const textsOf = (kb, rule) =>
  kb.warnings
    .filter((w) => w.rule_id === rule)
    .map((w) => {
      if (PRD_TEXTS[rule] && w.text !== PRD_TEXTS[rule])
        throw new Error(`KB ${rule} 문구가 PRD와 다름: ${w.text}`);
      return [w.text, w.citation.title];
    });

/** 변형: 경고마다 출처 제목을 다르게 해 출처를 엉뚱한 경고에 붙이거나 고정 문자열로 쓰면 걸리게 한다. */
export function variantWarnings(src) {
  const kb = structuredClone(src);
  for (const w of kb.warnings) w.citation.title += ` [${w.id}]`;
  return kb;
}

/**
 * 화면에 보여야 할 경고. e는 골든 expected(엔진 출력 고정본, 출처 제목은 실행 KB에서 id로),
 * 없으면 extra.rules로 KB에서 계산. 배너는 [문구, 출처, sticky 여부].
 * notices: 카드마다 PREG_NOTICE 목록(카드 수 = 문구 수). extra는 카드 수 대신 서로 다른 목록 모음과
 * 카드가 minCards장 이상인지.
 */
export function expectedWarnings(kb, e, extra) {
  const base = { disclaimer: true, ordered: true };
  if (e && e.status !== "ok")
    return { ...base, banner: null, warnings: [], notices: [] };
  if (!e) {
    const preg = extra.rules.includes("SW-1");
    const each = preg ? textsOf(kb, "PREG_NOTICE").map(([t]) => t) : [];
    return {
      ...base,
      banner: preg ? [...textsOf(kb, "SW-1")[0], true] : null,
      warnings: extra.rules
        .filter((r) => r !== "SW-1")
        .flatMap((r) => textsOf(kb, r)),
      notices: { each: [JSON.stringify(each)], enough: true },
    };
  }
  const pair = (w) => {
    textsOf(kb, w.rule_id); // PRD 고정 문구 대조
    return [w.text, kb.warnings.find((x) => x.id === w.id).citation.title];
  };
  const notice = e.card_notice ? [e.card_notice.text] : [];
  if (e.card_notice) textsOf(kb, "PREG_NOTICE");
  return {
    ...base,
    banner: e.banner ? [...pair(e.banner), true] : null,
    warnings: e.warnings.map(pair),
    notices: (e.cards ?? []).map(() => notice),
  };
}

/** 결과 단계 DOM → expectedWarnings와 같은 모양. minCards > 0이면 화면 전용 시나리오. */
export const READ_WARNINGS = (minCards) => `(() => {
  const step = document.querySelector('[data-step="result"]');
  const root = step.querySelector("[data-result]");
  const pair = (el) => [el.querySelector("[data-warning-text]").textContent,
    (el.querySelector("[data-warning-source]")?.textContent ?? "").replace(/^\\s*출처: /, "")];
  const banner = root.querySelector("[data-banner]");
  const sw = [...root.querySelectorAll("[data-soft-warnings] [data-warning]")];
  const disc = step.querySelector("[data-disclaimer]");
  // 문서 순서: 면책 → 결과 루트, 배너 → SW → 본문(섹션·빈 문구·차단 문구) 첫 요소
  const body = root.querySelector("[data-domain],[data-empty-message]") ??
    (root.dataset.result === "ok" ? null : root.querySelector("p"));
  const before = (a, b) => !a || !b || !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  const ordered = before(disc, root) && before(banner, sw[0]) && before(banner, body) &&
    sw.every((w) => before(w, body));
  const lists = [...root.querySelectorAll("[data-strain]")].map((li) =>
    [...li.querySelectorAll("[data-card-notice]")].map((p) => p.textContent));
  return {
    disclaimer: !!disc && disc.textContent.includes(${JSON.stringify(DISCLAIMER)}),
    ordered,
    banner: banner ? [...pair(banner), getComputedStyle(banner).position === "sticky"] : null,
    warnings: sw.map(pair),
    notices: ${minCards} > 0
      ? { each: [...new Set(lists.map((l) => JSON.stringify(l)))], enough: lists.length >= ${minCards} }
      : lists,
  };
})()`;
