// 지식베이스 화면(D2, 부록 C.2)의 필드 정의와 순수 로직. 경로는 backend kb_read.py·drafts.py와 맞춘다.
// 편집은 strain 테이블을 직접 바꾸지 않고 section=strains 초안으로 저장한다.

import type { Field } from "./form";
import type { Row } from "./resources";

// 제약은 migrations 0002 strain 테이블과 같다. 서버 발행 검증이 최종 기준이다.
export const STRAIN_FIELDS: readonly Field[] = [
  { name: "display_name", label: "표시명", kind: "text", required: true },
  {
    name: "genus",
    label: "속(genus)",
    kind: "text",
    required: true,
    help: "예: Lacticaseibacillus",
  },
  {
    name: "species",
    label: "종(species)",
    kind: "text",
    required: true,
    help: "소문자",
  },
  { name: "subspecies", label: "아종", kind: "text" },
  {
    name: "strain_designation",
    label: "균주 표기",
    kind: "text",
    help: "예: GG",
  },
  {
    name: "culture_collection_tokens",
    label: "기탁 번호",
    kind: "list",
    help: "쉼표로 구분",
  },
  {
    name: "former_names",
    label: "이전 학명·별칭",
    kind: "list",
    help: "쉼표로 구분",
  },
  {
    name: "kb_status",
    label: "KB 상태",
    kind: "select",
    required: true,
    options: ["candidate", "verified"],
  },
  {
    name: "contraindication_flags",
    label: "금기 플래그",
    kind: "list",
    help: "허용: yeast",
  },
];

export const NOTE_FIELD: Field = {
  name: "note",
  label: "변경 메모",
  kind: "textarea",
};

export const EDITABLE_STATUSES = new Set(["draft", "changes_requested"]);

export interface StrainDetail {
  strain: Row | null;
  drafts: Row[]; // 최신 먼저
}

/**
 * 편집 폼의 시작값: 같은 작성자가 고칠 수 있는 최신 초안이 있으면 그 내용, 없으면 현재 KB 값.
 * 초안이 이미 있으면 새로 만들지 않고 그 초안을 이어서 수정한다(같은 균주 초안이 쌓이지 않게).
 */
export function editTarget(detail: StrainDetail, author: string) {
  const open = detail.drafts.find(
    (d) =>
      d.author === author &&
      d.action === "upsert" &&
      EDITABLE_STATUSES.has(String(d.status)),
  );
  const base = (open?.payload as Row | undefined) ?? detail.strain ?? {};
  return { draftId: open ? Number(open.id) : null, initial: base };
}

/**
 * 저장 요청. 이어서 고칠 초안이 있으면 PUT payload, 없으면 새 초안 POST.
 * 초안은 KB 균주 항목을 통째로 바꾸므로 폼이 뺀 빈 필드를 null(목록은 [])로 채운다.
 * KB 스키마는 subspecies·strain_designation을 null로라도 요구한다(D9 E2E에서 발견).
 */
export function saveRequest(
  strainId: string,
  draftId: number | null,
  author: string,
  body: Row,
) {
  const { note, ...payload } = body;
  const blanks = Object.fromEntries(
    STRAIN_FIELDS.map((f) => [f.name, f.kind === "list" ? [] : null]),
  );
  const full = { id: strainId, ...blanks, ...payload };
  if (draftId !== null) {
    return {
      method: "PUT" as const,
      path: `/drafts/${draftId}/payload`,
      body: { payload: full, actor: author, note },
    };
  }
  return {
    method: "POST" as const,
    path: "/drafts",
    body: {
      section: "strains",
      entity_key: strainId,
      action: "upsert",
      payload: full,
      author,
      note,
    },
  };
}

/** 현재 KB 값과 초안 payload에서 달라진 필드 이름(검수자가 볼 변경 요약). */
export function changedFields(before: Row | null, after: Row): string[] {
  return STRAIN_FIELDS.map((f) => f.name).filter(
    (k) =>
      JSON.stringify(before?.[k] ?? null) !== JSON.stringify(after[k] ?? null),
  );
}
