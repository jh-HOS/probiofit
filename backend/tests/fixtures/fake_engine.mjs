// 미리보기 브리지 테스트 대역(review.py → preview-cli.mjs → 이 모듈). 실제 엔진은 F1~F7.
export const ENGINE_VERSION = "fake-1";

export function recommend(kb, input) {
  return kb.approvals
    .filter((a) => (a.domains ?? []).some((d) => input.domains.includes(d)))
    .flatMap((a) => a.strain_ids.map((s) => `${s}:${a.id}`))
    .sort();
}
