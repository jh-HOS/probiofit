"use client";

import type {
  DomainRanking,
  EngineResult,
  Kb,
  Warning,
} from "@probiofit/engine";
import { ProductSection } from "../generated/features";
import { displaySettings } from "./display";
import { EvidenceDetail, levelLabel } from "./evidence-card";
import { CardNotice, SoftWarnings } from "./warning-notes";

// 결과 화면(SESSION_PLAN G3, PRD F-2 AC-2.6, 부록 C.1 P0 "안전 분기와 결과").
// 엔진 recommend 결과를 그대로 그린다(KB v1: 식약처 인정 카드). 순서·절단·빈 결과 판정은 엔진 몫이고 화면은 다시 정렬하지 않는다.
// 차단(HS·입력 오류)이면 카드 0개와 KB 경고 문구만(배너·SW 없음). SW-1 배너·SW 경고·PREG_NOTICE는
// warning-notes.tsx(G5)로 빈 결과에도 붙인다. 근거 카드 상세는 evidence-card.tsx(G4), 제품 섹션은 결과 아래 별도 섹션(G6, ON 빌드만).

/** input_invalid는 UI가 만든 입력이 엔진 검사에 걸린 경우다(정상 흐름에서는 생기지 않음). */
const INVALID_TEXT =
  "입력값을 확인할 수 없어 결과를 보여 드릴 수 없습니다. 처음부터 다시 입력해 주세요.";
const CONSULT_TEXT = "증상이 있거나 섭취를 고민 중이면 의사·약사와 상담하세요.";

export function ResultView({ kb, result }: { kb: Kb; result: EngineResult }) {
  if (result.status !== "ok") {
    const items =
      result.status === "input_invalid"
        ? [{ id: "input-invalid", text: INVALID_TEXT }]
        : result.warnings;
    return (
      <div data-result={result.status} role="alert">
        {items.map((w) => (
          <p key={w.id}>{w.text}</p>
        ))}
      </div>
    );
  }

  if (result.sections.length === 0) {
    return (
      <div data-result="product-only">
        <SoftWarnings result={result} />
      </div>
    );
  }
  if (result.empty) {
    const reason = result.empty_reason ?? "no_qualified";
    return (
      <div data-result="empty" data-empty-reason={reason}>
        <SoftWarnings result={result} />
        <p data-empty-message>
          {displaySettings(kb).setting(`empty.${reason}`).text}
        </p>
        <p>{CONSULT_TEXT}</p>
        <p className="muted">지식베이스 버전 {result.kb_version}</p>
      </div>
    );
  }

  return (
    <div data-result="ok">
      <SoftWarnings result={result} />
      {result.sections.map((s) => (
        <DomainSection
          key={s.domain}
          kb={kb}
          section={s}
          notice={result.card_notice}
        />
      ))}
      <p className="muted">
        식약처가 인정한 기능성이 선택한 관심 영역과 맞는 균주·종을 균주 먼저,
        같은 단계 안에서는 이름 순으로 보여 줍니다. 개인의 건강 결과를 약속하지
        않습니다. 지식베이스 버전 {result.kb_version}
      </p>
      <ProductSection groups={result.products} />
    </div>
  );
}

function DomainSection({
  kb,
  section,
  notice,
}: {
  kb: Kb;
  section: DomainRanking;
  notice: Warning | null;
}) {
  const id = `domain-${section.domain}`;
  return (
    <section data-domain={section.domain} aria-labelledby={id}>
      <h3 id={id}>
        {displaySettings(kb).setting(`domains.${section.domain}`).text}
      </h3>
      {section.cards.length === 0 ? (
        <p data-empty-message>
          {displaySettings(kb).setting("empty.no_qualified").text}
        </p>
      ) : (
        <ol className="cards">
          {section.cards.map((c) => (
            <li
              key={c.strain_id}
              data-strain={c.strain_id}
              data-level={c.level}
            >
              <span className="strain-name">{c.display_name}</span>{" "}
              <span className="level" data-level-label>
                {levelLabel(kb, c)}
              </span>
              <CardNotice notice={notice} />
              <EvidenceDetail kb={kb} card={c} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
