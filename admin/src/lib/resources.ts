// 대시보드가 다루는 테이블 정의(D1). 새 화면은 여기에 리소스 하나를 더하면 공통 표·폼을 그대로 쓴다.
// 경로·필드는 backend/src/probiofit_backend의 API(api.py·drafts.py·grades.py)와 맞춘다.
// 승인·발행 동작은 없다(부록 C.2 관리자 접근: 초안 저장만, 발행은 PR 머지).

import type { Field } from "./form";

export type Row = Record<string, unknown>;

export interface Action {
  label: string;
  method: "POST" | "PUT" | "PATCH";
  /** row가 null이면 새로 만들기 동작(행 선택 없이 실행). */
  path: (row: Row | null) => string;
  fields: readonly Field[];
  needsRow: boolean;
}

export interface Resource {
  key: string;
  label: string;
  listPath: string;
  columns: readonly string[];
  actions: readonly Action[];
  csv?: string; // GET/POST /csv/{table}
}

const CANDIDATE_STATUS = ["pending", "approved", "rejected"] as const;
const DRAFT_SECTIONS = [
  "strains",
  "approvals",
  "warnings",
  "display",
  "products",
  "product_strain_links",
] as const;
const DRAFT_NEXT = [
  "in_review",
  "reviewed",
  "changes_requested",
  "withdrawn",
] as const;
const DOMAINS = ["D1", "D2", "D3", "D4"] as const;

const actor: Field = {
  name: "actor",
  label: "행위자",
  kind: "text",
  required: true,
};
const note: Field = { name: "note", label: "메모", kind: "textarea" };

function candidate(
  key: string,
  label: string,
  columns: readonly string[],
): Resource {
  return {
    key,
    label,
    listPath: `/candidates/${key}`,
    columns,
    csv: key,
    actions: [
      {
        label: "상태 변경",
        method: "PATCH",
        needsRow: true,
        path: (r) => `/candidates/${key}/${r?.id}`,
        fields: [
          {
            name: "status",
            label: "상태",
            kind: "select",
            required: true,
            options: CANDIDATE_STATUS,
          },
          {
            name: "reviewer",
            label: "검수자",
            kind: "text",
            help: "approved·rejected면 필수",
          },
        ],
      },
    ],
  };
}

export const RESOURCES: readonly Resource[] = [
  {
    key: "drafts",
    label: "초안",
    listPath: "/drafts",
    columns: [
      "id",
      "section",
      "entity_key",
      "action",
      "author",
      "status",
      "reviewer",
      "updated_at",
    ],
    actions: [
      {
        label: "새 초안",
        method: "POST",
        needsRow: false,
        path: () => "/drafts",
        fields: [
          {
            name: "section",
            label: "섹션",
            kind: "select",
            required: true,
            options: DRAFT_SECTIONS,
          },
          {
            name: "entity_key",
            label: "대상 키",
            kind: "text",
            required: true,
          },
          {
            name: "action",
            label: "동작",
            kind: "select",
            required: true,
            options: ["upsert", "delete"],
          },
          {
            name: "payload",
            label: "내용(JSON)",
            kind: "json",
            help: "delete면 비움",
          },
          { name: "author", label: "작성자", kind: "text", required: true },
          note,
        ],
      },
      {
        label: "내용 수정",
        method: "PUT",
        needsRow: true,
        path: (r) => `/drafts/${r?.id}/payload`,
        fields: [
          {
            name: "payload",
            label: "내용(JSON)",
            kind: "json",
            required: true,
          },
          actor,
          note,
        ],
      },
      {
        label: "상태 전이",
        method: "POST",
        needsRow: true,
        path: (r) => `/drafts/${r?.id}/transitions`,
        fields: [
          {
            name: "to",
            label: "다음 상태",
            kind: "select",
            required: true,
            options: DRAFT_NEXT,
          },
          actor,
          note,
        ],
      },
    ],
  },
  candidate("evidence_link", "근거 후보", [
    "id",
    "strain_id",
    "pmid",
    "domain",
    "strain_specificity",
    "direction",
    "outcome_level",
    "provenance",
    "status",
  ]),
  candidate("product_strain_link", "제품-균주 후보", [
    "id",
    "product_id",
    "strain_id",
    "match_level",
    "publishable",
    "source",
    "matched_source_string",
    "candidate_score",
    "status",
    "reviewer",
    "reviewed_at",
  ]),
  candidate("wgo_seed_row", "WGO 시드", [
    "id",
    "strain_text",
    "normalized_strain_id",
    "mapped_domain",
    "cited_pmids",
    "status",
    "reviewer",
  ]),
  {
    key: "assessments",
    label: "등급 평가(1인)",
    listPath: "/grades/assessments",
    columns: [
      "id",
      "strain_id",
      "domain",
      "grader_id",
      "criterion_grades",
      "assessed_at",
      "grade_id",
    ],
    actions: [
      {
        label: "새 평가",
        method: "POST",
        needsRow: false,
        path: () => "/grades/assessments",
        fields: [
          { name: "strain_id", label: "균주 ID", kind: "text", required: true },
          {
            name: "domain",
            label: "영역",
            kind: "select",
            required: true,
            options: DOMAINS,
          },
          { name: "grader_id", label: "평가자", kind: "text", required: true },
          {
            name: "criterion_grades",
            label: "기준별 등급(JSON)",
            kind: "json",
            required: true,
            help: "design·sample_size·consistency·relevance·specificity·population → A|B|C|insufficient",
          },
          note,
        ],
      },
    ],
  },
  {
    key: "grades",
    label: "등급(조정 결과)",
    listPath: "/grades",
    columns: [
      "id",
      "strain_id",
      "domain",
      "final_grade",
      "caps_applied",
      "grader_ids",
      "adjudicator_id",
      "kb_version",
      "is_current",
    ],
    actions: [],
  },
];

export function findResource(key: string): Resource | undefined {
  return RESOURCES.find((r) => r.key === key);
}
