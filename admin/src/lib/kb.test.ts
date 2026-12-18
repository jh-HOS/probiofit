import { describe, expect, it } from "vitest";
import { parseForm, toFormValues } from "./form";
import {
  changedFields,
  editTarget,
  NOTE_FIELD,
  STRAIN_FIELDS,
  saveRequest,
} from "./kb";

const LGG = {
  id: "lgg",
  genus: "Lacticaseibacillus",
  species: "rhamnosus",
  subspecies: null,
  strain_designation: "GG",
  culture_collection_tokens: ["ATCC 53103"],
  former_names: ["Lactobacillus rhamnosus"],
  display_name: "L. rhamnosus GG",
  kb_status: "verified",
  contraindication_flags: [],
};

const draft = (
  id: number,
  author: string,
  status: string,
  payload: object,
) => ({
  id,
  author,
  status,
  action: "upsert",
  payload,
});

describe("editTarget", () => {
  it("고칠 수 있는 같은 작성자 초안이 있으면 그 초안을 이어서 수정", () => {
    const detail = {
      strain: LGG,
      drafts: [
        draft(3, "r3", "draft", { display_name: "남의 초안" }),
        draft(2, "r5", "changes_requested", { display_name: "LGG v2" }),
        draft(1, "r5", "draft", { display_name: "LGG v1" }),
      ],
    };
    expect(editTarget(detail, "r5")).toEqual({
      draftId: 2,
      initial: { display_name: "LGG v2" },
    });
  });

  it("검수 중·끝난 초안만 있으면 현재 KB 값으로 새 초안", () => {
    const detail = {
      strain: LGG,
      drafts: [draft(4, "r5", "in_review", {}), draft(5, "r5", "reviewed", {})],
    };
    expect(editTarget(detail, "r5")).toEqual({ draftId: null, initial: LGG });
  });
});

// 폼이 빈 필드를 뺀 본문도 KB 균주 항목 전체 모양으로 저장된다
const EMPTY = {
  display_name: null,
  genus: null,
  species: null,
  subspecies: null,
  strain_designation: null,
  culture_collection_tokens: [],
  former_names: [],
  kb_status: null,
  contraindication_flags: [],
};

describe("saveRequest", () => {
  it("새 초안은 POST /drafts, id를 payload에 넣고 note는 뺀다", () => {
    expect(
      saveRequest("lgg", null, "r5", { display_name: "X", note: "오타" }),
    ).toEqual({
      method: "POST",
      path: "/drafts",
      body: {
        section: "strains",
        entity_key: "lgg",
        action: "upsert",
        payload: { id: "lgg", ...EMPTY, display_name: "X" },
        author: "r5",
        note: "오타",
      },
    });
  });

  it("이어서 수정은 PUT payload, actor = 작성자", () => {
    expect(saveRequest("lgg", 2, "r5", { display_name: "X" })).toEqual({
      method: "PUT",
      path: "/drafts/2/payload",
      body: {
        payload: { id: "lgg", ...EMPTY, display_name: "X" },
        actor: "r5",
        note: undefined,
      },
    });
  });
});

describe("균주 폼 왕복", () => {
  const fields = [...STRAIN_FIELDS, NOTE_FIELD];

  it("목록 필드는 쉼표 문자열 ↔ 배열, 빈 목록은 []", () => {
    const values = toFormValues(fields, LGG);
    expect(values.culture_collection_tokens).toBe("ATCC 53103");
    values.former_names = " Lactobacillus rhamnosus ,  L. GG ,";
    const r = parseForm(fields, values);
    if (!r.ok) throw new Error(JSON.stringify(r.errors));
    expect(r.body.former_names).toEqual(["Lactobacillus rhamnosus", "L. GG"]);
    expect(r.body.contraindication_flags).toEqual([]);
    expect(r.body).not.toHaveProperty("subspecies");
  });

  it("폼 왕복 → 저장 payload는 KB 균주 항목과 같은 모양(빈 아종은 null)", () => {
    const r = parseForm(fields, toFormValues(fields, LGG));
    if (!r.ok) throw new Error(JSON.stringify(r.errors));
    expect(saveRequest("lgg", null, "r5", r.body).body.payload).toEqual(LGG);
  });

  it("변경 필드 요약은 바뀐 것만", () => {
    expect(changedFields(LGG, { ...LGG, display_name: "LGG" })).toEqual([
      "display_name",
    ]);
    expect(changedFields(null, { display_name: "새 균주" })).toEqual([
      "display_name",
    ]);
  });
});
