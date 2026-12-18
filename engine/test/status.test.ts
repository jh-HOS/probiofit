// 상태 파일 적용(E4, NFR-9 3경우: 정상·중지·조회 실패) + 끄기 전용.
import { describe, expect, test } from "vitest";
import emptyNotice from "../../kb/examples/status/invalid/empty-notice.status.json";
import enableKey from "../../kb/examples/status/invalid/enable-key.status.json";
import featureFlag from "../../kb/examples/status/invalid/feature-flag.status.json";
import missingKey from "../../kb/examples/status/invalid/missing-key.status.json";
import stringBool from "../../kb/examples/status/invalid/string-bool.status.json";
import halted from "../../kb/examples/status/valid/halted.status.json";
import normal from "../../kb/examples/status/valid/normal.status.json";
import {
  applyStatus,
  type BuildLimits,
  parseStatus,
  type StatusFile,
} from "../src/status";

const ok = parseStatus(normal) as StatusFile;
const stop = parseStatus(halted) as StatusFile;
const ON: BuildLimits = { halted: false, product_match: true };
const OFF: BuildLimits = { halted: false, product_match: false };

describe("parseStatus(스키마와 같은 검사, 틀리면 null)", () => {
  test("예제 통과", () => {
    expect(ok).not.toBeNull();
    expect(stop).not.toBeNull();
  });

  test.each([
    ["켜기 키", { ...normal, product_match_enabled: true }],
    ["빌드 플래그 키", { ...normal, feature_product_match: true }],
    ["키 빠짐", { schema_version: "0", halted: false, notice: null }],
    ["문자열 불리언", { ...normal, halted: "false" }],
    ["버전 다름", { ...normal, schema_version: "1" }],
    ["빈 안내", { ...normal, notice: "" }],
    ["안내 201자", { ...normal, notice: "가".repeat(201) }],
    ["배열", [normal]],
    ["null", null],
  ])("%s → null", (_n, raw) => {
    expect(parseStatus(raw)).toBeNull();
  });

  // 백엔드 스키마 검증(test_status_validate.py)과 같은 예제 파일: 둘이 어긋나지 않게
  test.each([
    ["empty-notice", emptyNotice],
    ["enable-key", enableKey],
    ["feature-flag", featureFlag],
    ["missing-key", missingKey],
    ["string-bool", stringBool],
  ])("invalid 예제 %s → null", (_n, raw) => {
    expect(parseStatus(raw)).toBeNull();
  });

  test("안내 200자는 통과", () => {
    expect(parseStatus({ ...normal, notice: "가".repeat(200) })).not.toBeNull();
  });
});

describe("applyStatus", () => {
  test("정상: 빌드 그대로", () => {
    expect(applyStatus(ON, ok, null)).toEqual({
      halted: false,
      product_match: true,
      notice: null,
      stale: false,
    });
  });

  test("중지: 입력 차단, 제품 끔, 안내 표시", () => {
    expect(applyStatus(ON, stop, null)).toMatchObject({
      halted: true,
      product_match: false,
      notice: stop.notice,
      stale: false,
    });
  });

  test("조회 실패 + 기록 없음: 빌드 제한, stale 표시", () => {
    expect(applyStatus(ON, null, null)).toEqual({
      halted: false,
      product_match: true,
      notice: null,
      stale: true,
    });
  });

  test("조회 실패 + 마지막 확인이 중지: 중지 유지(더 엄격한 쪽)", () => {
    expect(applyStatus(ON, null, stop)).toMatchObject({
      halted: true,
      product_match: false,
      stale: true,
    });
  });

  test("새로 읽은 정상 파일은 이전 중지를 해제한다(빌드 상태로 복귀)", () => {
    expect(applyStatus(ON, ok, stop)).toMatchObject({
      halted: false,
      product_match: true,
      stale: false,
    });
  });

  test("끄기 전용: 빌드가 끈 제품·중지는 상태 파일로 켜지지 않는다", () => {
    expect(applyStatus(OFF, ok, null).product_match).toBe(false);
    const builtHalt = { halted: true, product_match: true };
    expect(applyStatus(builtHalt, ok, null).halted).toBe(true);
  });
});
