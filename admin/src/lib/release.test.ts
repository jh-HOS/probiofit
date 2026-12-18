import { describe, expect, it } from "vitest";
import {
  allowedTransitions,
  mergedPrsUrl,
  prPlan,
  shellQuote,
  splitDrafts,
  transitionRequest,
} from "./release";

const REPO = "https://github.com/o/r";
const d = (
  id: number,
  status: string,
  extra: Record<string, unknown> = {},
) => ({
  id,
  section: "strains",
  entity_key: `s${id}`,
  action: "upsert",
  payload: { id: `s${id}`, kb_status: "verified" },
  author: "kim",
  reviewer: status === "reviewed" ? "lee" : null,
  status,
  ...extra,
});

describe("allowedTransitions", () => {
  it("작성자는 draft에서 승인 요청·철회만 한다", () => {
    expect(allowedTransitions(d(1, "draft"), "kim")).toEqual([
      "in_review",
      "withdrawn",
    ]);
    expect(allowedTransitions(d(1, "draft"), "lee")).toEqual([]);
  });

  it("in_review 검수는 작성자가 아닌 사람만 한다", () => {
    expect(allowedTransitions(d(1, "in_review"), "lee")).toEqual([
      "reviewed",
      "changes_requested",
    ]);
    expect(allowedTransitions(d(1, "in_review"), " kim ")).toEqual([
      "withdrawn",
    ]);
  });

  it("행위자가 비었거나 끝 상태면 버튼이 없다", () => {
    expect(allowedTransitions(d(1, "draft"), "  ")).toEqual([]);
    expect(allowedTransitions(d(1, "reviewed"), "lee")).toEqual([]);
  });
});

it("transitionRequest는 drafts.py 전이 API 본문을 만든다", () => {
  expect(transitionRequest(7, "in_review", " kim ", " ")).toEqual({
    method: "POST",
    path: "/drafts/7/transitions",
    body: { to: "in_review", actor: "kim", note: undefined },
  });
});

it("splitDrafts는 진행 중·검수 완료·끝난 초안으로 나눈다", () => {
  const s = splitDrafts([
    d(1, "draft"),
    d(2, "in_review"),
    d(3, "changes_requested"),
    d(4, "reviewed"),
    d(5, "withdrawn"),
  ]);
  expect(s.active.map((r) => r.id)).toEqual([1, 2, 3]);
  expect(s.reviewed.map((r) => r.id)).toEqual([4]);
  expect(s.closed.map((r) => r.id)).toEqual([4, 5]);
});

describe("prPlan", () => {
  it("검수 완료 초안 → compare 링크(quick_pull, 제목·본문)와 변경 묶음", () => {
    const p = prPlan([d(9, "reviewed"), d(3, "reviewed")], REPO, "main");
    expect(p.branch).toBe("kb/drafts-3-9");
    expect(p.changesPath).toBe("kb/changes/drafts-3-9.json");
    expect(p.title).toBe("[KB 초안] #3 strains:s3 외 1건");

    const url = new URL(p.url);
    expect(url.origin + url.pathname).toBe(
      `${REPO}/compare/main...kb/drafts-3-9`,
    );
    expect(url.searchParams.get("quick_pull")).toBe("1");
    expect(url.searchParams.get("title")).toBe(p.title);
    const body = url.searchParams.get("body") ?? "";
    expect(body).toContain("| #3 | strains | s3 | upsert | kim | lee |");
    expect(body).toContain("REVIEWERS.yml");

    const changes = JSON.parse(p.changes);
    expect(changes.map((c: { draft_id: number }) => c.draft_id)).toEqual([
      3, 9,
    ]);
    expect(changes[0]).toMatchObject({
      section: "strains",
      entity_key: "s3",
      action: "upsert",
      payload: { id: "s3" },
      author: "kim",
      reviewer: "lee",
    });
    expect(p.commands).toContain("git switch -c kb/drafts-3-9 origin/main");
  });

  it("delete 초안은 payload null로 묶는다", () => {
    const p = prPlan(
      [d(2, "reviewed", { action: "delete", payload: null })],
      REPO,
    );
    expect(JSON.parse(p.changes)[0].payload).toBeNull();
    expect(p.title).toBe("[KB 초안] #2 strains:s2");
  });

  it("비었거나, 검수 완료가 아니거나, 같은 대상이 둘이면 거절한다", () => {
    expect(() => prPlan([], REPO)).toThrow("고르세요");
    expect(() => prPlan([d(1, "reviewed"), d(2, "in_review")], REPO)).toThrow(
      "#2",
    );
    expect(() =>
      prPlan([d(1, "reviewed"), d(2, "reviewed", { entity_key: "s1" })], REPO),
    ).toThrow("strains:s1");
  });
});

it("mergedPrsUrl은 이 화면이 만든 PR 중 머지된 것을 찾는다", () => {
  const url = new URL(mergedPrsUrl(REPO));
  expect(url.pathname).toBe("/o/r/pulls");
  expect(url.searchParams.get("q")).toBe(
    'is:pr is:merged in:title "[KB 초안]"',
  );
});

it("커밋 명령은 entity_key의 따옴표·$()를 실행하지 않게 인용한다", () => {
  expect(shellQuote(`a'b"$(x)`)).toBe(`'a'\\''b"$(x)'`);
  const p = prPlan([d(4, "reviewed", { entity_key: "x$(rm)'" })], REPO);
  expect(p.commands).toContain(
    `git commit -m '[KB 초안] #4 strains:x$(rm)'\\'''`,
  );
});
