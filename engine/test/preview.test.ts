import { expect, test } from "vitest";
import { runPreview } from "../src/preview";

const req = {
  kbs: { before: { n: 1 }, after: { n: 2 } },
  scenarios: [
    { id: "p1", input: 10 },
    { id: "p2", input: 20 },
  ],
};

test("recommend가 없으면 engine_not_ready", () => {
  expect(runPreview({ ENGINE_VERSION: "0.0.0" }, req)).toEqual({
    ok: false,
    error: "engine_not_ready",
    engine_version: "0.0.0",
  });
});

test("시나리오마다 변경 전·후 KB에 recommend를 돌린다", () => {
  const recommend = (kb: unknown, input: unknown) =>
    (kb as { n: number }).n * (input as number);
  expect(runPreview({ ENGINE_VERSION: "1.2.3", recommend }, req)).toEqual({
    ok: true,
    engine_version: "1.2.3",
    results: [
      { id: "p1", before: 10, after: 20 },
      { id: "p2", before: 20, after: 40 },
    ],
  });
});

test("recommend가 undefined를 돌려주면 null로 맞춘다", () => {
  const res = runPreview({ recommend: () => undefined }, req);
  expect(res.ok && res.results[0]).toEqual({
    id: "p1",
    before: null,
    after: null,
  });
});
