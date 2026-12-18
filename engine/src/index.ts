// Pure TS recommendation engine (PRD §5.3). Rules land in sessions F2–F7.
// 내부 import는 .ts 확장자를 붙인다(백엔드 미리보기가 node로 직접 실행, C7).
export const ENGINE_VERSION = "0.2.0";

export * from "./canonical.ts";
export * from "./functional-products.ts";
export * from "./input.ts";
export * from "./kb-loader.ts";
export * from "./products.ts";
export * from "./rank.ts";
export * from "./recommend.ts";
export * from "./safety.ts";
export * from "./soft-warnings.ts";
export * from "./status.ts";
export type * from "./types.ts";
