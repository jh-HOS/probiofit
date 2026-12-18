// G4 인정 카드 상세 검사(e2e-golden.mjs가 ok 시나리오마다 실행). KB v1: 식약처 인정만(등급·문헌 없음).
// 카드의 균주·종 식별자와 수준 라벨(AC-2.1), 인정 라벨·원문·주의사항·대체 링크(AC-4.1~4.4),
// KB 버전(C.1), 첫 외부 링크 앞 고지와 링크 속성(AC-1.3c)을 본다.
// 기대값은 엔진 기대 JSON(카드의 approval_ids)과 KB에서 직접 계산하고 문구는 PRD에서 옮겨 적는다
// (화면 코드의 상수를 가져오지 않는다). 골든 KB에 없는 분기(원문 없는 개별인정, 주의사항, 기탁번호 없음)는
// variantKb가 인정·균주 필드만 바꿔 채운다(순위에 쓰는 필드는 건드리지 않아 기대 화면은 그대로).

const NOTICE =
  "외부 링크를 열면 해당 사이트가 어떤 제품·인정 정보를 조회했는지 알 수 있습니다.";
/** AC-4.4: 개별인정이 있어야 "개별인정", 고시형만 붙은 균주 카드는 종 수준 인정. */
function levelLabel(kb, c) {
  const types = c.approval_ids.map(
    (id) => kb.approvals.find((a) => a.id === id).type,
  );
  if (types.includes("individual")) return "균주 수준 인정 · 개별인정";
  return c.level === "species"
    ? "종 수준 인정 · 고시형"
    : "균주 · 종 수준 인정(고시형)";
}

/** 골든 KB 변형: 홀수 번째 개별인정은 원문·주의사항을 지워 대체 링크 분기, 나머지는 주의사항을 채우고 첫 균주 기탁번호를 지운다. */
export function variantKb(golden) {
  const kb = structuredClone(golden);
  kb.approvals.forEach((a, i) => {
    if (a.type !== "individual") return;
    if (i % 2 === 1) {
      delete a.function_text_raw;
      delete a.caution_text_raw;
    } else {
      a.caution_text_raw ??= "특정 질환이 있는 경우 섭취 전 상담 (테스트 원문)";
    }
  });
  const tokened = kb.strains.find(
    (s) => s.strain_designation && s.culture_collection_tokens.length,
  );
  if (tokened) tokened.culture_collection_tokens = [];
  return kb;
}

/** 카드 순서대로 화면에 보여야 할 상세. */
export function expectedEvidence(kb, cards) {
  return cards.map((c) => {
    const s = kb.strains.find((x) => x.id === c.strain_id);
    const strainLevel = c.level === "strain";
    const noToken = s.culture_collection_tokens.length === 0;
    return {
      strain: c.strain_id,
      level: levelLabel(kb, c),
      current: [s.genus, s.species, s.subspecies].filter(Boolean).join(" "),
      designation: strainLevel ? s.strain_designation : null,
      accession: strainLevel
        ? s.culture_collection_tokens.join(", ") || "균주 번호 미확인"
        : null,
      former: s.former_names.join(", ") || null,
      badges: strainLevel && noToken ? ["accession"] : [],
      approvals: c.approval_ids.map((id) => {
        const a = kb.approvals.find((x) => x.id === id);
        return {
          label:
            a.type === "notified"
              ? "종 수준 인정"
              : `원료 인정(${a.recognition_no})`,
          text: a.function_text_raw ?? null,
          caution: a.caution_text_raw ?? null,
          fallback: !a.function_text_raw,
        };
      }),
      noticeFirst: true,
      dates: `적용 지식베이스 버전 ${kb.kb_version}`,
    };
  });
}

/** 화면 → expectedEvidence와 같은 모양(페이지에서 실행). */
export const READ_EVIDENCE = `[...document.querySelectorAll("[data-strain]")].map((li) => {
  const d = li.querySelector("details[data-evidence]");
  if (!d) return { strain: li.dataset.strain, missing: true };
  const dd = (label) => [...d.querySelectorAll("dt")]
    .find((dt) => dt.textContent === label)?.nextElementSibling?.textContent ?? null;
  const first = d.querySelector("a");
  const notice = d.querySelector("[data-external-notice]");
  return {
    strain: li.dataset.strain,
    level: li.querySelector("[data-level-label]")?.textContent ?? null,
    current: dd("현행 학명"),
    designation: dd("균주명"),
    accession: dd("기탁번호"),
    former: dd("이전 학명"),
    badges: [...d.querySelectorAll("[data-badge]")].map((b) => b.dataset.badge),
    approvals: [...d.querySelectorAll("[data-approval]")].map((e) => ({
      label: e.querySelector("[data-approval-label]").textContent,
      text: e.querySelector("[data-function-text]")?.textContent ?? null,
      caution: e.querySelector("[data-caution-text]")?.textContent ?? null,
      fallback: Boolean(e.querySelector('a[href^="https://www.foodsafetykorea.go.kr"]')),
    })),
    noticeFirst: notice?.textContent === ${JSON.stringify(NOTICE)} &&
      (!first || Boolean(notice.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING)),
    dates: [...d.querySelectorAll("p")].map((p) => p.textContent)
      .find((t) => t.includes("적용 지식베이스 버전")) ?? null,
  };
})`;

/** 결과 화면에서 새 창·noopener·noreferrer·no-referrer를 하나라도 빠뜨린 외부 링크. */
export const BAD_LINKS = `[...document.querySelectorAll('[data-step="result"] a[href^="http"]')]
  .filter((a) => a.target !== "_blank" || !a.relList.contains("noopener") ||
    !a.relList.contains("noreferrer") || a.referrerPolicy !== "no-referrer")
  .map((a) => a.href)`;
