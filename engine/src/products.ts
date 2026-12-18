// 제품 섹션(SESSION_PLAN F7, PRD F-6·§5.3 8단계). 플래그 ON KB에서만 쓴다.
// 범위: D1 결과 카드의 균주만(AR-S1). 균주 이름으로만 묶고 관심 영역·질환 라벨을 넣지 않는다.
// 원재료 문자열은 내보내지 않는다(OQ-04 대체안 names_ids_links). OFF 빌드에서 빼기 쉽게 파일을 나눈다(AC-6.4, G6).

import { type Card, compareCodePoints } from "./rank.ts";
import type { Kb, Product, ProductStrainLink } from "./types.ts";

/** AC-6.3 단일 문자열 상수(§4.5 D-2와 같은 문자열). */
export const L2_NOTICE =
  "같은 종이지만 연구된 균주와 같은지 확인되지 않았습니다";
/** AC-6.7 배지(실물 라벨에 대한 주장이 아님, §4.5 D-4). */
export const NO_TOKEN_BADGE = "신고 원재료에서 균주 번호 확인 안 됨";

/** 매칭 근거 유형: "균주 ID 일치" / "수작업 확인" / "종 일치". */
export type MatchBasis = "strain_id_token" | "manual" | "species";

export interface ProductCard {
  report_no: string;
  // C003 fallback_mode가 ids_links_only면 제품명·업체명·데이터 기준일 없음(B12 발행 필터)
  name?: string;
  company?: string;
  chng_dt?: string; // 데이터 기준일
  match_level: "L1" | "L2";
  basis: MatchBasis;
  manual_source_url: string | null;
  notice: string | null; // L2면 L2_NOTICE
  badge: string | null; // AC-6.7
}

export interface ProductGroup {
  strain_id: string;
  display_name: string;
  products: ProductCard[];
}

/**
 * AC-6.6: L1은 정확 토큰 일치나 수작업 기록만. 그 밖의 L1은 보이지 않는다(fail-closed).
 * 백엔드 DB 제약이 수작업 L1에 출처 URL을 강제하므로 URL 검사는 KB 오류 대비 이중 방어다.
 */
function basisOf(l: ProductStrainLink): MatchBasis | null {
  if (l.match_level === "L2") return "species";
  if (l.source === "C003_token") return "strain_id_token";
  if (l.source === "manual" && l.manual_source_url) return "manual";
  return null;
}

const BASIS_ORDER: Record<MatchBasis, number> = {
  strain_id_token: 0,
  manual: 1,
  species: 2,
};
const LEVEL_ORDER = { L1: 0, L2: 1 } as const;

/** 강한 근거 먼저, 같으면 출처 URL 코드포인트 순(KB 배열 순서와 무관, NFR-7). */
function compareLinks(a: ProductStrainLink, b: ProductStrainLink): number {
  return (
    BASIS_ORDER[basisOf(a) ?? "species"] -
      BASIS_ORDER[basisOf(b) ?? "species"] ||
    compareCodePoints(a.manual_source_url ?? "", b.manual_source_url ?? "")
  );
}

export function productSection(kb: Kb, cards: Card[]): ProductGroup[] {
  if (!kb.feature_product_match) return [];
  const products = new Map<string, Product>(
    kb.products.map((p) => [p.report_no, p]),
  );
  const shown = kb.product_strain_links.filter(
    (l) =>
      l.status === "approved" &&
      l.publishable &&
      products.has(l.product_id) &&
      basisOf(l) !== null,
  );
  const manualL1 = new Set(
    shown.filter((l) => basisOf(l) === "manual").map((l) => l.product_id),
  );

  const groups: ProductGroup[] = [];
  const seen = new Set<string>();
  for (const c of cards) {
    if (c.domain !== "D1" || seen.has(c.strain_id)) continue;
    seen.add(c.strain_id);
    // (제품, 균주)마다 가장 강한 근거 하나
    const best = new Map<string, ProductStrainLink>();
    for (const l of shown) {
      if (l.strain_id !== c.strain_id) continue;
      const cur = best.get(l.product_id);
      if (!cur || compareLinks(l, cur) < 0) best.set(l.product_id, l);
    }
    const items = [...best.values()].map((l): ProductCard => {
      const p = products.get(l.product_id) as Product;
      const basis = basisOf(l) as MatchBasis;
      return {
        report_no: p.report_no,
        name: p.name,
        company: p.company,
        chng_dt: p.chng_dt,
        match_level: l.match_level,
        basis,
        manual_source_url:
          basis === "manual" ? (l.manual_source_url ?? null) : null,
        notice: l.match_level === "L2" ? L2_NOTICE : null,
        badge:
          p.strain_id_token_present || manualL1.has(p.report_no)
            ? null
            : NO_TOKEN_BADGE,
      };
    });
    if (items.length === 0) continue;
    items.sort(
      (a, b) =>
        LEVEL_ORDER[a.match_level] - LEVEL_ORDER[b.match_level] ||
        compareCodePoints(a.name ?? "", b.name ?? "") ||
        compareCodePoints(a.report_no, b.report_no),
    );
    groups.push({
      strain_id: c.strain_id,
      display_name: c.display_name,
      products: items,
    });
  }
  return groups;
}
