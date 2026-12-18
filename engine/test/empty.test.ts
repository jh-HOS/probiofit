import { describe, expect, test } from "vitest";
import { EMPTY_MESSAGES, type OkResult, recommend } from "../src/recommend";
import { grant, input, kbWith, strain } from "./fixture";

const ok = (r: ReturnType<typeof recommend>) => {
  expect(r.status).toBe("ok");
  return r as OkResult;
};

describe("빈 결과 사유(AC-2.6)", () => {
  test("후보가 없으면 no_qualified, 오류 아님", () => {
    const r = ok(recommend(kbWith({}), input()));
    expect(r).toMatchObject({
      empty: true,
      empty_reason: "no_qualified",
      cards: [],
    });
    expect(r.kb_version).toBeTruthy();
  });

  test("결과가 있으면 empty_reason null", () => {
    const kb = kbWith({ strains: [strain("a")], approvals: grant(["a"]) });
    expect(ok(recommend(kb, input())).empty_reason).toBeNull();
  });

  test("임신이어도 후보가 없을 때만 빈 결과(no_qualified)", () => {
    const pregnant = input({ pregnancy: "pregnant" });
    expect(ok(recommend(kbWith({}), pregnant)).empty_reason).toBe(
      "no_qualified",
    );
    const kb = kbWith({
      strains: [strain("a", { kb_status: "candidate" })],
      approvals: grant(["a"]),
    });
    expect(ok(recommend(kb, pregnant)).empty_reason).toBe("no_qualified");
    const live = kbWith({ strains: [strain("a")], approvals: grant(["a"]) });
    expect(ok(recommend(live, pregnant)).empty).toBe(false);
  });

  test("고정 문구", () => {
    expect(Object.keys(EMPTY_MESSAGES)).toEqual(["no_qualified"]);
    expect(EMPTY_MESSAGES.no_qualified).toBe(
      "선택하신 관심 영역에서 기준을 충족한 균주가 현재 지식베이스에 없습니다",
    );
  });
});
