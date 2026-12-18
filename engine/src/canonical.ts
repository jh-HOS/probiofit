// 정규 JSON(PRD §5.3 결정성 A-M4): 객체 키를 코드포인트 순으로 정렬하고 공백 없이 직렬화한다.
// 숫자는 유한값만(JSON.stringify의 숫자 표기는 ECMAScript가 정한 엔진 공통 형식).

import { compareCodePoints } from "./rank.ts";

export function canonicalJson(value: unknown): string {
  if (
    value === null ||
    typeof value === "boolean" ||
    typeof value === "string"
  ) {
    return JSON.stringify(value);
  }
  if (typeof value === "number") {
    if (!Number.isFinite(value))
      throw new Error(`정규 JSON에 쓸 수 없는 숫자: ${value}`);
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (typeof value === "object") {
    const proto = Object.getPrototypeOf(value);
    if (proto !== Object.prototype && proto !== null) {
      throw new Error(
        "정규 JSON은 일반 객체만(Map·Set 등은 조용히 {}가 되므로 거절)",
      );
    }
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v !== undefined)
      .sort(([a], [b]) => compareCodePoints(a, b));
    return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${canonicalJson(v)}`).join(",")}}`;
  }
  throw new Error(`정규 JSON에 쓸 수 없는 값: ${typeof value}`);
}
