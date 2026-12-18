import { describe, expect, test } from "vitest";
import { canonicalJson } from "../src/canonical";
import { compareCodePoints } from "../src/rank";
import { type OkResult, recommend } from "../src/recommend";
import { approval, grant, input, kbWith, strain } from "./fixture";

const ok = (r: ReturnType<typeof recommend>) => {
  expect(r.status).toBe("ok");
  return r as OkResult;
};
const ids = (r: OkResult) => r.cards.map((c) => `${c.domain}:${c.strain_id}`);

describe("섹션 안 정렬(level → display_name → strain_id)", () => {
  test("이름 코드포인트 순, 동명이면 strain_id 순", () => {
    const kb = kbWith({
      strains: [
        strain("z", { display_name: "Beta" }),
        strain("b", { display_name: "Alpha" }),
        strain("a", { display_name: "Alpha" }),
      ],
      approvals: grant(["z", "b", "a"]),
    });
    expect(ids(ok(recommend(kb, input())))).toEqual(["D1:a", "D1:b", "D1:z"]);
  });

  test("종 수준 카드는 이름이 앞서도 균주 카드 뒤", () => {
    const kb = kbWith({
      strains: [
        strain("sp", { display_name: "Aaa species", strain_designation: null }),
        strain("st", { display_name: "Zzz strain" }),
      ],
      approvals: [
        ...grant(["st"]),
        approval("ap-sp", ["sp"], {
          type: "notified",
          level: "species",
          domains: ["D1"],
        }),
      ],
    });
    const r = ok(recommend(kb, input()));
    expect(r.cards.map((c) => [c.strain_id, c.level])).toEqual([
      ["st", "strain"],
      ["sp", "species"],
    ]);
  });

  test("display_name은 UTF-16 코드 단위가 아니라 코드포인트로 비교", () => {
    // U+FF61 < U+1F600 이지만 UTF-16 코드 단위로는 0xD83D < 0xFF61
    expect(compareCodePoints("｡", "😀")).toBeLessThan(0);
    expect("｡" < "😀").toBe(false);
    const kb = kbWith({
      strains: [
        strain("e", { display_name: "😀" }),
        strain("h", { display_name: "｡" }),
      ],
      approvals: grant(["e", "h"]),
    });
    expect(ids(ok(recommend(kb, input())))).toEqual(["D1:h", "D1:e"]);
  });

  test("KB 배열 순서와 무관", () => {
    const strains = ["a", "b", "c", "d"].map((n, i) =>
      strain(n, { display_name: `N${(i * 7) % 4}` }),
    );
    const approvals = grant(["a", "b", "c", "d"]);
    const a = ok(recommend(kbWith({ strains, approvals }), input()));
    const b = ok(
      recommend(
        kbWith({
          strains: [...strains].reverse(),
          approvals: [...approvals].reverse(),
        }),
        input(),
      ),
    );
    expect(canonicalJson(a)).toBe(canonicalJson(b));
  });
});

describe("후보 조건(인정 도메인 일치)", () => {
  test("그 도메인 인정이 있는 균주만, approval_ids는 individual 먼저 → id 순", () => {
    const kb = kbWith({
      strains: [strain("a"), strain("b"), strain("c")],
      approvals: [
        approval("ap-z-ind", ["a"], { type: "individual", domains: ["D1"] }),
        approval("ap-a-not", ["a"], { type: "notified", domains: ["D1"] }),
        approval("ap-b-ind", ["a"], { type: "individual", domains: ["D1"] }),
        approval("ap-other", ["a"], { type: "individual", domains: ["D2"] }),
        approval("ap-b", ["b"], { type: "individual", domains: ["D2"] }),
        approval("ap-c", ["c"], { type: "notified", domains: [] }), // 도메인 없음: 후보 아님
      ],
    });
    const r = ok(recommend(kb, input()));
    expect(ids(r)).toEqual(["D1:a"]);
    expect(r.cards[0]?.approval_ids).toEqual([
      "ap-b-ind",
      "ap-z-ind",
      "ap-a-not",
    ]);
  });

  test("인정 없는 균주는 후보도 제외 목록도 아님", () => {
    const kb = kbWith({ strains: [strain("a")] });
    const r = ok(recommend(kb, input()));
    expect(r.empty).toBe(true);
    expect(r.sections[0]?.excluded).toEqual([]);
  });
});

describe("제외·절단", () => {
  test("미검증·효모(항진균제)만 제외 사유", () => {
    const kb = kbWith({
      strains: [
        strain("ok"),
        strain("cand", { kb_status: "candidate" }),
        strain("yst", { contraindication_flags: ["yeast"] }),
      ],
      approvals: grant(["ok", "cand", "yst"]),
    });
    const r = ok(recommend(kb, input({ medications: ["antifungal"] })));
    expect(ids(r)).toEqual(["D1:ok"]);
    expect(r.sections[0]).not.toHaveProperty("insufficient");
    expect(r.sections[0]?.excluded).toEqual([
      { strain_id: "cand", reasons: ["not_verified"] },
      { strain_id: "yst", reasons: ["contraindication"] },
    ]);
  });

  test("항진균제가 아니면 효모 균주도 카드", () => {
    const kb = kbWith({
      strains: [strain("yst", { contraindication_flags: ["yeast"] })],
      approvals: grant(["yst"]),
    });
    expect(ids(ok(recommend(kb, input())))).toEqual(["D1:yst"]);
  });

  test("도메인별 3개, 전체 6개(도메인 순으로 돌아가며)", () => {
    const names = ["a", "b", "c", "d"];
    const kb = kbWith({
      strains: names.map((n) => strain(n)),
      approvals: grant(names, ["D1", "D2", "D3", "D4"]),
    });
    const r = ok(recommend(kb, input({ domains: ["D4", "D1", "D3", "D2"] })));
    expect(ids(r)).toEqual(["D1:a", "D1:b", "D2:a", "D2:b", "D3:a", "D4:a"]);
    const one = ok(recommend(kb, input({ domains: ["D2"] })));
    expect(ids(one)).toEqual(["D2:a", "D2:b", "D2:c"]);
  });

  test("순위 결과 0개는 empty(오류 아님)", () => {
    const r = ok(recommend(kbWith({}), input()));
    expect(r).toMatchObject({ empty: true, cards: [], products: [] });
  });

  test("HS면 정렬 전에 카드 0개", () => {
    const kb = kbWith({ strains: [strain("a")], approvals: grant(["a"]) });
    const i = input();
    expect(
      recommend(kb, { ...i, safety: { ...i.safety, short_bowel: true } }),
    ).toMatchObject({
      status: "hard_stop",
      cards: [],
    });
  });
});

describe("임신·수유는 필터가 아니라 카드 안내", () => {
  const kb = kbWith({ strains: [strain("a")], approvals: grant(["a"]) });
  test.each(["pregnant", "lactating"] as const)("%s", (pregnancy) => {
    const r = ok(recommend(kb, input({ pregnancy })));
    expect(r.cards.map((c) => c.strain_id)).toEqual(["a"]);
    expect(r.card_notice?.rule_id).toBe("PREG_NOTICE");
    expect(r.banner?.rule_id).toBe("SW-1");
    expect(r.sections[0]?.excluded).toEqual([]);
  });

  test("임신이 아니면 카드 안내 없음", () => {
    expect(ok(recommend(kb, input())).card_notice).toBeNull();
  });
});

test("정규 JSON: 키 코드포인트 정렬, undefined 생략, 비유한 숫자 거절", () => {
  expect(canonicalJson({ b: 1, a: [true, null, "x"], c: undefined })).toBe(
    '{"a":[true,null,"x"],"b":1}',
  );
  expect(() => canonicalJson({ n: Number.NaN })).toThrow();
  expect(() => canonicalJson({ m: new Map() })).toThrow();
});
