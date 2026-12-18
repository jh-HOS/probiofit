// 결정성 속성 테스트(NFR-7, §5.3 A-M4). 시드 고정 난수로 KB·입력을 만들어
// ① KB 배열 순서와 무관 ② 반복 호출·입력 불변 ③ 절단·정렬·제외 불변식을 확인한다.
// J1에서 같은 시드로 Chromium·WebKit·Firefox에서도 실행한다.
import { expect, test } from "vitest";
import { canonicalJson } from "../src/canonical";
import { DIETS, DOMAINS, MEDICATIONS, type UserInput } from "../src/input";
import { compareCards, PER_DOMAIN_MAX, TOTAL_MAX } from "../src/rank";
import { type OkResult, recommend } from "../src/recommend";
import type { Domain, Kb } from "../src/types";
import { approval, input, kbWith, strain } from "./fixture";

const RUNS = 1000;

function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type R = () => number;
const pick = <T>(r: R, xs: readonly T[]): T =>
  xs[Math.floor(r() * xs.length)] as T;
const some = <T>(r: R, xs: readonly T[], p = 0.3): T[] =>
  xs.filter(() => r() < p);
const shuffle = <T>(r: R, xs: readonly T[]): T[] => {
  const out = [...xs];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(r() * (i + 1));
    [out[i], out[j]] = [out[j] as T, out[i] as T];
  }
  return out;
};

// 일부러 비슷한 이름(대소문자·비BMP·동명)을 섞어 동률 처리를 시험한다
const NAMES = [
  "Alpha",
  "alpha",
  "Beta",
  "😀 Gamma",
  "｡Delta",
  "Alpha",
  "Ω",
  "Lactobacillus",
];

function randomKb(r: R): Kb {
  const ids = Array.from(
    { length: 2 + Math.floor(r() * 9) },
    (_, i) => `s${i}`,
  );
  return kbWith({
    strains: ids.map((id) =>
      strain(id, {
        display_name: pick(r, NAMES),
        kb_status: r() < 0.85 ? "verified" : "candidate",
        strain_designation: r() < 0.7 ? "X1" : null, // null이면 종 수준(species) 카드
        contraindication_flags: r() < 0.2 ? ["yeast"] : [],
      }),
    ),
    approvals: some(r, ids, 0.8).map((id, i) =>
      approval(`ap-${i}`, [id], {
        type: pick(r, ["notified", "individual"] as const),
        domains: some(r, DOMAINS, 0.5),
      }),
    ),
  });
}

function randomInput(r: R): UserInput {
  const domains = some(r, DOMAINS, 0.5);
  return input({
    age: 19 + Math.floor(r() * 82),
    sex: pick(r, ["female", "male", "undisclosed"] as const),
    pregnancy: pick(r, ["none", "none", "pregnant", "lactating"] as const),
    domains: shuffle(r, domains.length ? domains : ["D1"]) as Domain[],
    diet: some(r, DIETS, 0.2),
    medications: some(
      r,
      MEDICATIONS.filter((m) => m !== "immunosuppressant"),
      0.2,
    ),
  });
}

function shuffledKb(r: R, kb: Kb): Kb {
  return {
    ...kb,
    strains: shuffle(r, kb.strains),
    approvals: shuffle(r, kb.approvals),
    warnings: kb.warnings, // 같은 rule_id 안의 경고 순서는 KB가 정한다
  } as Kb;
}

function deepFreeze<T>(v: T): T {
  if (typeof v === "object" && v !== null) {
    for (const x of Object.values(v)) deepFreeze(x);
    Object.freeze(v);
  }
  return v;
}

test(`${RUNS}개 난수 (KB, 입력): 순서 무관·반복 동일·불변식`, () => {
  let nonEmpty = 0;
  for (let seed = 1; seed <= RUNS; seed++) {
    const r = rng(seed);
    const kb = deepFreeze(randomKb(r));
    const user = deepFreeze(randomInput(r));
    const first = recommend(kb, user) as OkResult; // 얼린 입력을 바꾸면 여기서 던진다
    const json = canonicalJson(first);
    expect(canonicalJson(recommend(kb, user)), `seed ${seed} 반복`).toBe(json);
    expect(
      canonicalJson(recommend(shuffledKb(r, kb), user)),
      `seed ${seed} 순서`,
    ).toBe(json);

    expect(first.status).toBe("ok");
    expect(first.cards.length).toBeLessThanOrEqual(TOTAL_MAX);
    const strains = new Map(kb.strains.map((s) => [s.id, s]));
    for (const sec of first.sections) {
      expect(sec.cards.length).toBeLessThanOrEqual(PER_DOMAIN_MAX);
      sec.cards.slice(1).forEach((c, i) => {
        expect(
          compareCards(sec.cards[i] as (typeof sec.cards)[number], c),
          `seed ${seed}`,
        ).toBeLessThan(0);
      });
      for (const c of sec.cards) {
        const s = strains.get(c.strain_id);
        expect(s?.kb_status).toBe("verified");
        if (user.medications.includes("antifungal"))
          expect(s?.contraindication_flags).not.toContain("yeast");
        expect(c.level).toBe(
          s?.strain_designation === null ? "species" : "strain",
        );
        // 카드의 approval_ids는 모두 이 도메인 인정을 가진 이 균주의 approval
        for (const id of c.approval_ids) {
          const a = kb.approvals.find((x) => x.id === id);
          expect(a?.strain_ids).toContain(c.strain_id);
          expect(a?.domains).toContain(c.domain);
        }
      }
    }
    expect(first.empty).toBe(first.cards.length === 0);
    expect(first.empty_reason === null).toBe(!first.empty);
    if (!first.empty) nonEmpty++;
  }
  expect(nonEmpty, "빈 결과만 보면 속성 테스트가 무의미").toBeGreaterThan(
    RUNS / 2,
  );
});
