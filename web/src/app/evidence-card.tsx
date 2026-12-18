"use client";

import type { Approval, Card, Kb } from "@probiofit/engine";
import { displaySettings } from "./display";

// 인정 카드 상세(PRD F-2·F-4, KB v1: 식약처 인정만). 카드의 approval_ids에 해당하는 인정의
// 인정번호·원료명·기능성 원문·주의사항을 KB에서만 읽어 보여 준다. 등급·문헌은 없다.
// 외부 링크는 사용자가 직접 열고, 첫 링크 앞에 고지(AC-1.3c).

export const EXTERNAL_NOTICE =
  "외부 링크를 열면 해당 사이트가 어떤 제품·인정 정보를 조회했는지 알 수 있습니다.";
/** 원문 필드 없음(ids_links_only)일 때 인정번호 확인처. 상세 조회 딥링크는 UNVERIFIED라 첫 화면으로 둔다. */
export const FOODSAFETY_URL = "https://www.foodsafetykorea.go.kr/";

/**
 * 수준 라벨(AC-4.4: 고시형·개별인정을 바꿔 쓰지 않는다). 개별인정이 하나라도 있어야 "개별인정",
 * 고시형만 붙은 균주는 균주 카드여도 종 수준 인정이다.
 */
export function levelLabel(kb: Kb, card: Card): string {
  const individual = card.approval_ids.some(
    (id) => kb.approvals.find((a) => a.id === id)?.type === "individual",
  );
  if (individual) return "균주 수준 인정 · 개별인정";
  return card.level === "species"
    ? "종 수준 인정 · 고시형"
    : "균주 · 종 수준 인정(고시형)";
}

export function ExternalLink({
  href,
  children,
}: {
  href: string;
  children: string;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      referrerPolicy="no-referrer"
    >
      {children}
    </a>
  );
}

export function EvidenceDetail({ kb, card }: { kb: Kb; card: Card }) {
  const strain = kb.strains.find((s) => s.id === card.strain_id);
  const byId = new Map(kb.approvals.map((a) => [a.id, a]));
  const approvals = card.approval_ids.flatMap((id) => byId.get(id) ?? []);
  const detail = displaySettings(kb).setting("card.detail");
  if (!strain) return null;

  const current = [strain.genus, strain.species, strain.subspecies]
    .filter(Boolean)
    .join(" ");

  return (
    <details
      open={detail.expanded}
      className="evidence"
      data-evidence={card.strain_id}
    >
      <summary>{detail.text}</summary>
      <p className="muted" data-external-notice>
        {EXTERNAL_NOTICE}
      </p>
      <dl>
        <dt>현행 학명</dt>
        <dd>
          <i>{current}</i>
        </dd>
        {card.level === "strain" && (
          <>
            <dt>균주명</dt>
            <dd>{strain.strain_designation}</dd>
            <dt>기탁번호</dt>
            <dd>
              {strain.culture_collection_tokens.length > 0 ? (
                strain.culture_collection_tokens.join(", ")
              ) : (
                <span className="badge" data-badge="accession">
                  균주 번호 미확인
                </span>
              )}
            </dd>
          </>
        )}
        {strain.former_names.length > 0 && (
          <>
            <dt>이전 학명</dt>
            <dd>{strain.former_names.join(", ")}</dd>
          </>
        )}
      </dl>

      <h4>식약처 기능성 인정</h4>
      {approvals.map((a) => (
        <ApprovalItem key={a.id} approval={a} />
      ))}
      <p className="muted">적용 지식베이스 버전 {kb.kb_version}</p>
    </details>
  );
}

function ApprovalItem({ approval: a }: { approval: Approval }) {
  const label =
    a.type === "notified"
      ? "종 수준 인정"
      : `원료 인정(${a.recognition_no ?? "인정번호 미상"})`;
  const source =
    a.source === "i0040" ? "식품안전나라 I-0040" : "건강기능식품 공전";
  return (
    <div data-approval={a.type}>
      <p>
        <strong data-approval-label>{label}</strong>
        {/* ids_links_only 발행이면 원료명 없음(B12) */}
        {a.ingredient_name !== undefined && ` ${a.ingredient_name}`}
        {a.type === "notified" &&
          " (해당 종 전체에 적용되는 공전 기능성이며 이 균주의 개별 인정이 아닙니다)"}
      </p>
      {a.function_text_raw !== undefined ? (
        <p>
          <q data-function-text>{a.function_text_raw}</q> (출처: {source})
        </p>
      ) : (
        <p data-fallback>
          인정 문구와 섭취 시 주의사항은{" "}
          <ExternalLink href={FOODSAFETY_URL}>식품안전나라</ExternalLink>에서{" "}
          {a.type === "individual" ? "인정번호로" : "건강기능식품 공전으로"}{" "}
          확인하세요.
        </p>
      )}
      {a.caution_text_raw !== undefined && (
        <p>
          섭취 시 주의사항: <q data-caution-text>{a.caution_text_raw}</q> (출처:{" "}
          {source})
        </p>
      )}
    </div>
  );
}
