import type { MatchBasis, ProductGroup } from "@probiofit/engine";
import { EXTERNAL_NOTICE, ExternalLink, FOODSAFETY_URL } from "./evidence-card";

// 제품 섹션(SESSION_PLAN G6, PRD F-6). 제품 매칭 ON 빌드에서만 import된다(src/generated/features.ts).
// 엔진 productSection 결과(D1 카드 균주만, 정렬·배지·L2 문구 포함)를 그대로 그린다. 화면은 다시 고르거나 정렬하지 않는다.
// 균주 이름으로만 묶고 관심 영역·질환 라벨을 넣지 않는다(AC-6.5). 원재료 문자열·구매 링크·가격 없음(OQ-04 대체안, AC-6.2).
// 식품안전나라 링크는 상세 조회 딥링크가 UNVERIFIED라 첫 화면으로 둔다(G4와 같음). 상태 파일로 끄기는 G8.

const LEVEL_LABELS = { L1: "L1 균주 일치", L2: "L2 종 일치" } as const;
const BASIS_LABELS: Record<MatchBasis, string> = {
  strain_id_token: "균주 ID 일치",
  manual: "수작업 확인",
  species: "종 일치",
};

export function ProductSection({
  groups,
  lookup = false,
}: {
  groups: ProductGroup[];
  lookup?: boolean;
}) {
  if (groups.length === 0) return null;
  return (
    <section
      data-products
      aria-labelledby={lookup ? "lookup-products-title" : "products-title"}
    >
      <h3 id={lookup ? "lookup-products-title" : "products-title"}>
        균주별 제품 정보
      </h3>
      <p className="muted">
        {" "}
        {lookup
          ? "신고 원료에 균주 표기가 일치하는 제품입니다."
          : "결과에 나온 균주가 들어 있을 수 있는 제품의 신고 정보입니다."}{" "}
        구매 안내가 아닙니다.
      </p>
      <p className="muted" data-external-notice>
        {EXTERNAL_NOTICE}
      </p>
      {groups.map((g) => (
        <div key={g.strain_id} data-product-strain={g.strain_id}>
          <h4>{g.display_name}</h4>
          <ul>
            {g.products.map((p) => (
              <li
                key={p.report_no}
                data-product={p.report_no}
                data-level={p.match_level}
              >
                {/* ids_links_only 발행이면 제품명·업체명 없음(B12) */}
                {p.name !== undefined && (
                  <span data-product-name>{p.name}</span>
                )}
                {p.name !== undefined && p.company !== undefined && " · "}
                {p.company !== undefined && (
                  <span data-product-company>{p.company}</span>
                )}
                {(p.name !== undefined || p.company !== undefined) && <br />}
                품목제조신고번호 {p.report_no} ·{" "}
                <span className="badge" data-match-level>
                  {LEVEL_LABELS[p.match_level]}
                </span>{" "}
                <span data-basis>{BASIS_LABELS[p.basis]}</span>
                {p.notice && <p data-l2-notice>{p.notice}</p>}
                {p.badge && (
                  <p>
                    <span className="badge" data-no-token-badge>
                      {p.badge}
                    </span>
                  </p>
                )}
                <p className="muted">
                  {p.manual_source_url && (
                    <>
                      <ExternalLink href={p.manual_source_url}>
                        수작업 확인 출처
                      </ExternalLink>{" "}
                      ·{" "}
                    </>
                  )}
                  <ExternalLink href={FOODSAFETY_URL}>
                    식품안전나라에서 제품 조회
                  </ExternalLink>
                  {p.chng_dt !== undefined && ` · 데이터 기준일 ${p.chng_dt}`}
                </p>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}
