// 추천 진입점(PRD §5.3). 순서: 안전 관문(AG·입력 검사·HS) → 도메인별 후보·제외·정렬·절단
// → SW 경고 부착. 같은 (KB, 입력)이면 KB 배열 순서와 무관하게 같은 결과(NFR-7).
// 8단계 제품 섹션은 products.ts(플래그 ON, D1 균주만). 제품 OFF 웹 빌드는 recommendWithoutProducts만
// 써서 products.ts가 번들에서 빠지게 한다(AC-6.4, G6). 두 함수는 products 말고 결과가 같다.

import { DOMAINS, type UserInput } from "./input.ts";
import { type ProductGroup, productSection } from "./products.ts";
import { type Card, cutTotal, type DomainRanking, rankDomain } from "./rank.ts";
import { type BlockedResult, safetyGate } from "./safety.ts";
import { type SoftRule, softWarnings } from "./soft-warnings.ts";
import type { Domain, Kb, Warning } from "./types.ts";

/** 빈 결과 사유(AC-2.6, 오류 아님). 결과가 있으면 null. */
export type EmptyReason = "no_qualified";

/** 빈 결과 고정 문구(PRD AC-2.6). 화면은 여기에 KB 버전과 상담 안내를 붙인다. */
export const EMPTY_MESSAGES: Record<EmptyReason, string> = {
  no_qualified:
    "선택하신 관심 영역에서 기준을 충족한 균주가 현재 지식베이스에 없습니다",
};

export interface OkResult {
  status: "ok";
  kb_version: string;
  rules: SoftRule[];
  banner: Warning | null; // SW-1 고정 배너
  warnings: Warning[]; // SW-2~6
  card_notice: Warning | null; // 모든 카드에 붙는 PREG_NOTICE
  sections: DomainRanking[]; // 고른 도메인마다, D1→D4
  cards: Card[]; // sections의 카드를 순서대로 편 것
  empty: boolean; // 순위 결과 0개(AC-2.6, 오류 아님)
  empty_reason: EmptyReason | null;
  products: ProductGroup[]; // 플래그 ON일 때 D1 균주의 제품(F-6), OFF면 빈 배열
}

export type EngineResult = BlockedResult | OkResult;

function rankAll(kb: Kb, user: UserInput): DomainRanking[] {
  const domains: Domain[] = DOMAINS.filter((d) => user.domains.includes(d));
  return cutTotal(domains.map((d) => rankDomain(kb, user, d)));
}

/** 제품 섹션 없는 추천(products는 항상 빈 배열). products.ts를 참조하지 않는다. */
export function recommendWithoutProducts(kb: Kb, input: unknown): EngineResult {
  const blocked = safetyGate(kb, input);
  if (blocked) return blocked;
  const user = input as UserInput; // safetyGate가 모양을 검증했다
  const sections = rankAll(kb, user);
  const cards = sections.flatMap((s) => s.cards);
  const soft = softWarnings(kb, user);
  return {
    status: "ok",
    kb_version: kb.kb_version,
    rules: soft.rules,
    banner: soft.banner,
    warnings: soft.warnings,
    card_notice: soft.cardNotice,
    sections,
    cards,
    empty: cards.length === 0,
    empty_reason: cards.length === 0 ? "no_qualified" : null,
    products: [],
  };
}

export function recommend(kb: Kb, input: unknown): EngineResult {
  const r = recommendWithoutProducts(kb, input);
  return r.status === "ok"
    ? { ...r, products: productSection(kb, r.cards) }
    : r;
}
