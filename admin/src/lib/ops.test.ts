import { describe, expect, it } from "vitest";
import {
  buildSummary,
  type ChannelStatus,
  consistencyText,
  publicVersion,
  storeRequest,
  storeSummary,
} from "./ops";

const ch = (over: Partial<ChannelStatus> = {}): ChannelStatus => ({
  channel: "ios",
  public: null,
  build: null,
  store: null,
  checks: [],
  ...over,
});

describe("채널 표시", () => {
  it("공개 버전은 태그 버전, 없으면 미배포", () => {
    expect(publicVersion(ch())).toBe("미배포");
    expect(
      publicVersion(
        ch({
          public: {
            tag: "deploy/ios/v0.2.0",
            version: "0.2.0",
            commit: "c".repeat(40),
            tagged_at: "2026-12-10T00:00:00+09:00",
          },
        }),
      ),
    ).toBe("v0.2.0");
  });

  it("빌드 기록은 dev·release·오류를 구분한다", () => {
    expect(buildSummary(null)).toBe("빌드 기록 없음");
    expect(buildSummary({ error: "읽기 실패" })).toBe("읽기 실패");
    expect(
      buildSummary({
        kb_version: "0.1.0",
        mode: "release",
        source_commit: "abcdef0123456789",
        feature_product_match: false,
      }),
    ).toBe("KB 0.1.0 · 커밋 abcdef012345 · 제품 OFF");
    expect(
      buildSummary({ kb_version: "0.1.0", mode: "dev", source_commit: null }),
    ).toBe("KB 0.1.0 · dev · 제품 OFF");
  });

  it("스토어 상태는 앱 채널만, 웹은 해당 없음", () => {
    expect(storeSummary(ch({ channel: "web" }))).toBe("해당 없음(공개 URL)");
    expect(storeSummary(ch())).toBe("기록 없음");
    expect(
      storeSummary(
        ch({
          store: {
            app_version: "0.1.0",
            status: "in_review",
            actor: "r1",
            note: null,
            at: "",
          },
        }),
      ),
    ).toBe("심사 중 · 앱 0.1.0");
  });

  it("세 채널 해시 일치 문구", () => {
    expect(consistencyText(true)).toBe("세 채널 빌드의 KB·번들 해시 일치");
    expect(consistencyText(false)).toBe("세 채널 빌드의 KB·번들 해시 불일치");
    expect(consistencyText(null)).toContain("비교하지 못함");
  });
});

describe("storeRequest", () => {
  const ok = {
    app_version: " 0.1.0 ",
    status: "approved",
    actor: " r1 ",
    note: "",
  };
  it("다듬은 본문을 만들고 빈 메모는 뺀다", () => {
    expect(storeRequest(ok)).toEqual({
      body: { app_version: "0.1.0", status: "approved", actor: "r1" },
    });
  });
  it("버전 형식·상태·행위자를 확인한다", () => {
    expect(storeRequest({ ...ok, app_version: "v1" })).toHaveProperty("error");
    expect(storeRequest({ ...ok, status: "live" })).toHaveProperty("error");
    expect(storeRequest({ ...ok, actor: " " })).toHaveProperty("error");
    expect(storeRequest({ ...ok, actor: "a".repeat(65) })).toHaveProperty(
      "error",
    );
    expect(storeRequest({ ...ok, note: "a".repeat(2001) })).toHaveProperty(
      "error",
    );
  });
});
