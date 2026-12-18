import { describe, expect, it } from "vitest";
import { errorMessage } from "./api";
import { type Field, parseForm, toFormValues } from "./form";
import { findResource, RESOURCES } from "./resources";

const fields: Field[] = [
  {
    name: "status",
    label: "상태",
    kind: "select",
    required: true,
    options: ["pending", "approved"],
  },
  { name: "reviewer", label: "검수자", kind: "text" },
  { name: "payload", label: "내용", kind: "json" },
  { name: "n", label: "수", kind: "number" },
];

describe("toFormValues", () => {
  it("null·누락은 빈 문자열, 객체는 JSON 문자열", () => {
    const v = toFormValues(fields, {
      status: "pending",
      reviewer: null,
      payload: { a: 1 },
      n: 3,
    });
    expect(v).toEqual({
      status: "pending",
      reviewer: "",
      payload: '{\n  "a": 1\n}',
      n: "3",
    });
    expect(toFormValues(fields)).toEqual({
      status: "",
      reviewer: "",
      payload: "",
      n: "",
    });
  });

  it("왕복하면 같은 본문", () => {
    const row = {
      status: "approved",
      reviewer: "kim",
      payload: { b: [1, 2] },
      n: 2.5,
    };
    expect(parseForm(fields, toFormValues(fields, row))).toEqual({
      ok: true,
      body: row,
    });
  });
});

describe("parseForm", () => {
  it("필수 누락·허용 밖 선택·JSON 오류·숫자 오류를 모두 모은다", () => {
    const r = parseForm(fields, { status: "", payload: "[1]", n: "x" });
    expect(r.ok).toBe(false);
    if (!r.ok)
      expect(Object.keys(r.errors).sort()).toEqual(["n", "payload", "status"]);
    const bad = parseForm(fields, { status: "deleted", payload: "{oops" });
    expect(bad.ok ? {} : bad.errors).toMatchObject({
      status: expect.any(String),
      payload: "JSON 형식 오류",
    });
  });

  it("빈 선택 필드는 본문에서 뺀다(서버 기본값), 문자열은 trim", () => {
    expect(parseForm(fields, { status: " pending ", reviewer: "  " })).toEqual({
      ok: true,
      body: { status: "pending" },
    });
  });
});

describe("RESOURCES", () => {
  it("키는 유일하고 행 동작 경로에 id가 들어간다", () => {
    expect(new Set(RESOURCES.map((r) => r.key)).size).toBe(RESOURCES.length);
    const patch = findResource("evidence_link")?.actions[0];
    expect(patch?.path({ id: 7 })).toBe("/candidates/evidence_link/7");
    expect(
      findResource("drafts")?.actions.map((a) => a.path({ id: 3 })),
    ).toEqual(["/drafts", "/drafts/3/payload", "/drafts/3/transitions"]);
  });

  it("승인·발행 경로는 없다(부록 C.2: 초안 저장만)", () => {
    const paths = RESOURCES.flatMap((r) => [
      r.listPath,
      ...r.actions.map((a) => a.path({ id: 1 })),
    ]);
    expect(paths.filter((p) => /publish|release|approve/.test(p))).toEqual([]);
  });
});

describe("errorMessage", () => {
  it("FastAPI detail 문자열과 검증 오류 배열을 한 줄로", () => {
    expect(
      errorMessage(409, {
        detail: "draft → reviewed 전이는 허용되지 않습니다",
      }),
    ).toBe("409: draft → reviewed 전이는 허용되지 않습니다");
    expect(
      errorMessage(422, {
        detail: [{ loc: ["body", "reviewer"], msg: "Value error" }],
      }),
    ).toBe("422: reviewer Value error");
    expect(errorMessage(500, null)).toBe("500: 요청 실패");
  });
});
