import { describe, expect, it } from "vitest";
import {
  changeText,
  formFromDraft,
  parseDraft,
  stamp,
  statusPrPlan,
  toForm,
  toStatus,
} from "./statusFile";

const REPO = "https://github.com/o/r";
const NOW = new Date("2026-12-11T09:30:45Z");
const PATH = "web/public/status.json";

describe("toStatus·toForm", () => {
  it("폼은 끄기 전용 세 항목만 만들고 빈 공지는 null", () => {
    expect(
      toStatus({ halted: true, product_match_disabled: false, notice: "  " }),
    ).toEqual({
      schema_version: "0",
      halted: true,
      product_match_disabled: false,
      notice: null,
    });
    expect(
      Object.keys(
        toStatus({ halted: false, product_match_disabled: true, notice: "a" }),
      ),
    ).toEqual(["schema_version", "halted", "product_match_disabled", "notice"]);
  });

  it("발행본을 읽지 못하면 정상 상태 폼", () => {
    expect(toForm(null)).toEqual({
      halted: false,
      product_match_disabled: false,
      notice: "",
    });
    expect(toForm({ halted: true, notice: "점검" }).notice).toBe("점검");
  });
});

describe("formFromDraft", () => {
  it("세 항목 형식이 맞을 때만 폼으로 옮긴다", () => {
    expect(
      formFromDraft({
        halted: true,
        product_match_disabled: false,
        notice: null,
      }),
    ).toEqual({ halted: true, product_match_disabled: false, notice: "" });
    expect(
      formFromDraft({
        halted: "yes",
        product_match_disabled: false,
        notice: null,
      }),
    ).toBeNull();
  });
});

describe("parseDraft", () => {
  it("객체만 받는다", () => {
    expect(parseDraft('{"halted": true}')).toEqual({
      value: { halted: true },
    });
    expect(parseDraft("[1]")).toEqual({ error: "JSON 객체여야 합니다" });
    expect("error" in parseDraft("{")).toBe(true);
  });
});

describe("statusPrPlan", () => {
  const check = {
    path: PATH,
    content: "{}\n",
    changes: [
      { field: "halted", from: false, to: true },
      { field: "notice", from: null, to: "점검 중" },
    ],
  };

  it("바뀐 항목으로 제목·브랜치·명령을 만든다", () => {
    const p = statusPrPlan(check, NOW, REPO, "main");
    expect(stamp(NOW)).toBe("20261211-093045");
    expect(p.branch).toBe("status/20261211-093045");
    expect(p.title).toBe(
      '[상태 파일] halted false → true, notice null → "점검 중"',
    );
    expect(
      p.url.startsWith(`${REPO}/compare/main...status/20261211-093045?`),
    ).toBe(true);
    const q = new URL(p.url).searchParams;
    expect(q.get("title")).toBe(p.title);
    expect(q.get("body")).toContain("publish_config");
    expect(p.commands).toContain(`git add ${PATH}`);
    expect(p.commands).toContain("git push -u origin status/20261211-093045");
  });

  it("바뀐 항목이 없으면 PR을 만들지 않는다", () => {
    expect(() => statusPrPlan({ ...check, changes: [] }, NOW, REPO)).toThrow(
      "바꿀 항목이 없습니다",
    );
  });

  it("커밋 메시지의 공지는 셸에서 실행되지 않게 인용한다", () => {
    const p = statusPrPlan(
      {
        ...check,
        changes: [{ field: "notice", from: null, to: "$(rm -rf /)'" }],
      },
      NOW,
      REPO,
    );
    const commit = p.commands.find((c) => c.startsWith("git commit"));
    expect(commit).toMatch(/^git commit -m '.*'$/);
    expect(changeText(check.changes[0] as never)).toBe("halted false → true");
  });
});
