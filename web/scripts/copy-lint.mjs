// 금칙어·위치 lint(PRD §6.1, NFR-8). 규칙은 kb/lint/rules.json 하나를 백엔드 copy_lint.py와
// 같은 방식으로 컴파일한다(정규화 → 글자 사이 공백, 용어 안 공백 = 띄어쓰기 생략·조사 1개,
// not_after·not_before, then·window, section). 두 구현이 같은 코퍼스(kb/lint/corpus.json)로 검사된다
// (copy-lint-corpus.mjs, backend test_copy_lint.py). 해시 예외는 KB 발행(copy_lint.lint_kb) 몫이고
// 웹 안내 문구에는 예외를 두지 않는다.

import { readFileSync } from "node:fs";

const SPECIAL = new Set("\\^$.|?*+()[]{}");
const INVISIBLE = /[\p{Cf}\u115F\u1160\u3164\uFFA0]/gu; // 서식 문자·한글 채움 문자
// Python [^\S\n]과 같은 집합(JS \s에 없는 정보 구분 문자·NEL 추가)
// biome-ignore lint/suspicious/noControlCharactersInRegex: Python 공백 집합과 맞추려고 의도적으로 넣음
const SPACE = /[^\S\n]|[\x1c-\x1f\x85]/g;

/** NFKC → 서식·채움 문자 제거 → NFKC → 줄바꿈 외 공백 " " → ASCII만 소문자(copy_lint.normalize와 같음). */
export const normalize = (text) =>
  text
    .normalize("NFKC")
    .replace(INVISIBLE, "")
    .normalize("NFKC")
    .replace(SPACE, " ")
    .replace(/[A-Z]/g, (c) => c.toLowerCase());

const data = JSON.parse(
  readFileSync(new URL("../../kb/lint/rules.json", import.meta.url), "utf8"),
);

const term = (t, particles) =>
  normalize(t)
    .split(" ")
    .filter(Boolean)
    .map((w) => [...w].map((c) => (SPECIAL.has(c) ? `\\${c}` : c)).join(" *"))
    .join(` *(?:[${particles}] *)?`);
const alt = (terms, p) => `(?:${terms.map((t) => term(t, p)).join("|")})`;

// 모양 검사(필수 키·window 정수)는 백엔드 check_rules(test_copy_lint)가 같은 파일로 한다.
const RULES = data.rules.map((r) => {
  let src =
    (r.not_after ? `(?<![${r.not_after}])` : "") + alt(r.terms, data.particles);
  if (r.not_before) src += `(?! *${alt(r.not_before, data.particles)})`;
  if (r.then) {
    if (!Number.isInteger(r.window)) throw new Error(`rules ${r.id}: window`);
    src += `[^.!?\\n]{0,${r.window}}${alt(r.then, data.particles)}`;
  }
  return {
    id: r.id,
    name: r.name,
    section: r.section,
    re: new RegExp(src, "u"),
  };
});

/** [[규칙 id, 일치 문자열]]. 빈 배열이면 통과. section = "general" | "product". */
export function lintHits(text, section = "general") {
  const norm = normalize(text);
  return RULES.flatMap((r) => {
    if (r.section !== undefined && r.section !== section) return [];
    const m = r.re.exec(norm);
    return m ? [[r.id, m[0]]] : [];
  });
}

/** 위반 메시지 목록. 빈 배열이면 통과. */
export function lintCopy(text, section = "general") {
  return lintHits(text, section).map(([id, m]) => `${id}: "${m}"`);
}
