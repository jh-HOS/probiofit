// 골든 시나리오 미리보기 실행기(SESSION_PLAN C7, PRD 부록 C.2 검수·배포).
// 같은 시나리오를 변경 전·후 KB에 각각 돌린다. 엔진 모듈은 인자로 받는다(순수, I/O 없음).
// 엔진 진입점 계약: recommend(kb, input) → 결과(JSON 직렬화 가능). F1~F7에서 index.ts가 내보낸다.

export interface Scenario {
  id: string;
  input: unknown;
}

export interface PreviewRequest {
  kbs: { before: unknown; after: unknown };
  scenarios: Scenario[];
}

export type PreviewResponse =
  | {
      ok: true;
      engine_version: string;
      results: { id: string; before: unknown; after: unknown }[];
    }
  | { ok: false; error: "engine_not_ready"; engine_version: string };

type Recommend = (kb: unknown, input: unknown) => unknown;

export function runPreview(
  engine: Record<string, unknown>,
  req: PreviewRequest,
): PreviewResponse {
  const engine_version = String(engine.ENGINE_VERSION ?? "unknown");
  const recommend = engine.recommend;
  if (typeof recommend !== "function") {
    return { ok: false, error: "engine_not_ready", engine_version };
  }
  const run = recommend as Recommend;
  // undefined는 JSON에서 키가 사라지므로 null로 맞춘다
  const results = req.scenarios.map((s) => ({
    id: s.id,
    before: run(req.kbs.before, s.input) ?? null,
    after: run(req.kbs.after, s.input) ?? null,
  }));
  return { ok: true, engine_version, results };
}
