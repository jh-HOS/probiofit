// 도메인 매칭·제외·정렬·절단(SESSION_PLAN F4, PRD §5.3 3~6단계, F-2, NFR-7). v1: 식약처 인정 기준.
// 결정성(A-M4): Date·난수·로캘 API를 쓰지 않고, 문자열은 유니코드 코드포인트로 비교한다.
// KB 배열 순서와 무관하게 같은 결과를 낸다(모든 목록을 전순서로 정렬).

import type { UserInput } from "./input.ts";
import { type SoftExclusion, softExclusions } from "./soft-warnings.ts";
import type { Domain, Kb } from "./types.ts";

export const PER_DOMAIN_MAX = 3;
export const TOTAL_MAX = 6;

export interface Card {
  domain: Domain;
  strain_id: string;
  display_name: string;
  level: "strain" | "species"; // strain_designation이 null이면 species(고시형 종 카드)
  approval_ids: string[]; // 이 도메인과 맞는 approval id. individual 먼저, 그다음 id 코드포인트 순
}

export type Exclusion = SoftExclusion | "not_verified";

export interface DomainRanking {
  domain: Domain;
  cards: Card[]; // 정렬 후 도메인 상한까지
  excluded: { strain_id: string; reasons: Exclusion[] }[];
}

/** 유니코드 코드포인트 순 비교(UTF-16 코드 단위·localeCompare 아님). */
export function compareCodePoints(a: string, b: string): number {
  const x = Array.from(a, (c) => c.codePointAt(0) ?? 0);
  const y = Array.from(b, (c) => c.codePointAt(0) ?? 0);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = (x[i] ?? 0) - (y[i] ?? 0);
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

/** 섹션 안 순서: level(strain 먼저) → display_name → strain_id(코드포인트). */
export function compareCards(a: Card, b: Card): number {
  return (
    Number(a.level === "species") - Number(b.level === "species") ||
    compareCodePoints(a.display_name, b.display_name) ||
    compareCodePoints(a.strain_id, b.strain_id)
  );
}

export function rankDomain(
  kb: Kb,
  input: UserInput,
  domain: Domain,
): DomainRanking {
  // 균주별 도메인 일치 인정 색인은 한 번만 만든다(F9 측정)
  const matched = new Map<string, Kb["approvals"]>();
  for (const a of kb.approvals) {
    if (!(a.domains ?? []).includes(domain)) continue;
    for (const id of a.strain_ids) {
      const list = matched.get(id);
      if (list) list.push(a);
      else matched.set(id, [a]);
    }
  }
  const cards: Card[] = [];
  const excluded: DomainRanking["excluded"] = [];

  for (const strain of kb.strains) {
    const approvals = matched.get(strain.id);
    if (!approvals) continue; // 이 도메인 인정이 없으면 후보가 아니다
    const reasons: Exclusion[] = [
      ...(strain.kb_status === "verified" ? [] : (["not_verified"] as const)),
      ...softExclusions(strain, input),
    ];
    if (reasons.length > 0) {
      excluded.push({ strain_id: strain.id, reasons });
      continue;
    }
    const ordered = [...approvals].sort(
      (x, y) =>
        Number(x.type !== "individual") - Number(y.type !== "individual") ||
        compareCodePoints(x.id, y.id),
    );
    cards.push({
      domain,
      strain_id: strain.id,
      display_name: strain.display_name,
      level: strain.strain_designation === null ? "species" : "strain",
      approval_ids: ordered.map((a) => a.id),
    });
  }

  return {
    domain,
    cards: cards.sort(compareCards).slice(0, PER_DOMAIN_MAX),
    excluded: excluded.sort((x, y) =>
      compareCodePoints(x.strain_id, y.strain_id),
    ),
  };
}

/**
 * 전체 상한: 도메인 순(D1→D4)으로 1위씩, 다음 2위씩 돌아가며 TOTAL_MAX까지 고른다
 * (한 도메인이 자리를 독점하지 않게). 반환은 도메인 순·도메인 안 순위 순.
 */
export function cutTotal(rankings: DomainRanking[]): DomainRanking[] {
  const keep = rankings.map(() => 0);
  let left = TOTAL_MAX;
  for (let rank = 0; rank < PER_DOMAIN_MAX && left > 0; rank++) {
    rankings.forEach((r, i) => {
      if (left > 0 && rank < r.cards.length) {
        keep[i] = rank + 1;
        left--;
      }
    });
  }
  return rankings.map((r, i) => ({ ...r, cards: r.cards.slice(0, keep[i]) }));
}
