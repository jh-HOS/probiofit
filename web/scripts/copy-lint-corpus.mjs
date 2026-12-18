// 금칙어 lint 회귀 코퍼스(PRD §0.5): should_flag recall 100%·should_pass 오검출 0, 각 30문장 이상.
// 백엔드 test_copy_lint.py와 같은 코퍼스·규칙 파일이라 두 구현이 어긋나면 한쪽이 실패한다.

import { readFileSync } from "node:fs";
import { lintHits } from "./copy-lint.mjs";

const corpus = JSON.parse(
  readFileSync(new URL("../../kb/lint/corpus.json", import.meta.url), "utf8"),
);
const ids = (e) => lintHits(e.text, e.section ?? "general").map(([id]) => id);
const failures = [];
if (corpus.should_flag.length < 30 || corpus.should_pass.length < 30)
  failures.push("코퍼스가 각 30문장 미만");
for (const e of corpus.should_flag)
  if (!ids(e).includes(e.rule)) failures.push(`못 잡음(${e.rule}): ${e.text}`);
for (const e of corpus.should_pass)
  if (ids(e).length) failures.push(`오검출(${ids(e)}): ${e.text}`);
for (const e of corpus.allowlisted)
  if (!ids(e).length) failures.push(`예외 사례가 규칙에 안 걸림: ${e.text}`);
if (failures.length) {
  console.error(failures.join("\n"));
  process.exit(1);
}
