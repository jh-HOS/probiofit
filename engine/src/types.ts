// 공개 kb.json 타입(PRD 부록 A, kb/schema/kb.schema.json · kb-defs.schema.json v1 미러).
// v1: 근거는 식약처 인정(개별인정·고시형)만. 문헌·등급 구간 없음(2026-12-17 결정).
// 스키마 전체 검증은 발행 잡(backend kb_validate)이 맡고, 엔진 로더는 해시·호환성만 확인한다.

export type Domain = "D1" | "D2" | "D3" | "D4";

export interface Strain {
  id: string;
  genus: string;
  species: string;
  subspecies: string | null;
  strain_designation: string | null;
  culture_collection_tokens: string[];
  former_names: string[];
  display_name: string;
  kb_status: "candidate" | "verified";
  contraindication_flags: "yeast"[];
}

export interface Approval {
  id: string;
  type: "notified" | "individual";
  recognition_no: string | null;
  ingredient_name?: string; // ids_links_only 발행이면 없음(B12)
  function_text_raw?: string;
  caution_text_raw?: string;
  level: "species" | "ingredient";
  source: "i0040" | "mfds_code";
  domains?: Domain[]; // 인정 기능성 관련 관심 영역. 카드 후보 조건(§5.3), 고시형은 D1
  strain_ids: string[];
}

export type RuleId =
  | "AG"
  | `HS-${1 | 2 | 3 | 4 | 5}`
  | `SW-${1 | 2 | 3 | 4 | 5 | 6}`
  | "PREG_NOTICE";

export interface Warning {
  id: string;
  rule_id: RuleId;
  text: string;
  version: number;
  citation: {
    type: "pubmed" | "mfds_code" | "i0040" | "nih_ods" | "team_policy";
    title: string;
    url: string | null;
    checked_at: string;
    attribution: string;
  };
}

export interface Product {
  report_no: string;
  name?: string; // ids_links_only 발행이면 없음(B12)
  company?: string;
  raw_material_text?: string;
  chng_dt?: string; // 데이터 기준일, ids_links_only면 없음
  strain_id_token_present: boolean;
}

export interface ProductStrainLink {
  product_id: string;
  strain_id: string;
  match_level: "L1" | "L2";
  publishable: true;
  manual_source_url?: string;
  matched_source_string?: string;
  source: "C003_token" | "C003_species" | "manual" | "trgm_candidate";
  status: "approved";
}

interface KbBase {
  schema_version: "1";
  kb_version: string;
  published_at: string;
  strains: Strain[];
  approvals: Approval[];
  display?: { id: string; text?: string; order?: number; expanded?: boolean }[];
  warnings: Warning[];
}

/** 플래그 OFF면 제품 키 자체가 없다(F-6, AC-6.4). */
export type Kb =
  | (KbBase & { feature_product_match: false })
  | (KbBase & {
      feature_product_match: true;
      products: Product[];
      product_strain_links: ProductStrainLink[];
    });
