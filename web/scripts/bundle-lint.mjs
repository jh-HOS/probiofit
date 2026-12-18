// 웹 번들 전체 금칙어 lint(PRD §6.1, NFR-8, E2가 넘긴 몫). KB 문자열은 발행 잡(copy_lint.lint_kb)이
// 보고, 여기서는 빌드 산출물(JS 청크, 서버 컴포넌트 문구가 든 HTML·RSC .txt, kb.json 외 JSON)의
// 화면 문구·엔진 상수를 본다. 문자열 조각은 따옴표·백틱·줄바꿈·꺾쇠로 잘라 한글이 든 것만 검사한다
// (축소된 JS를 파싱하지 않음). JSX 보간(`장 질환에 {x} 추천`)은 조각이 갈라지므로, 짧은 코드로만
// 떨어진 이웃 조각을 이어 붙인 문장에서 then·window 규칙을 한 번 더 본다. 제품 섹션 소스(제품 섹션이
// 그리는 상수 포함)는 위치 규칙(section "product")까지 보고 예외를 두지 않는다(E2 결정).
// 웹 예외는 kb/lint/web-allowlist.json의 sha256(조각 원문 UTF-8) 일치만. 한계: 이어 붙이기는 휴리스틱이라
// 사이 코드가 JOIN_GAP보다 길거나 `;`가 든 보간(즉시 실행 함수 등)은 놓친다. 이어 붙인 문장의 위반은
// 예외로 풀 수 없고 문구 구조를 고쳐야 한다(넓게 잡아 fail-closed). 소스 lint는 주석을 지우고 본다.
import { createHash } from "node:crypto";
import { lstatSync, readdirSync, readFileSync } from "node:fs";
import { basename, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { lintCopy, lintHits } from "./copy-lint.mjs";

const webDir = resolve(fileURLToPath(import.meta.url), "../..");
const ALLOWLIST = resolve(webDir, "../kb/lint/web-allowlist.json");
// 제품 섹션이 그리는 문구의 출처(evidence-card는 EXTERNAL_NOTICE·외부 링크를 제품 섹션과 공유).
const PRODUCT_SOURCES = [
  "src/app/product-section.tsx",
  "src/app/evidence-card.tsx",
  "../engine/src/products.ts",
];
const HANGUL = /\p{Script=Hangul}/u;
const PIECE = /[^"'`\n<>]+/g;
const JOIN_GAP = 200; // 이웃 조각 사이 코드 길이 상한(보간·JSX 배열 구분)
const WINDOW_RULES = new Set(
  JSON.parse(readFileSync(resolve(webDir, "../kb/lint/rules.json"), "utf8"))
    .rules.filter((r) => r.then)
    .map((r) => r.id),
);

const sha256 = (s) => createHash("sha256").update(s, "utf8").digest("hex");

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    const st = lstatSync(p);
    if (st.isSymbolicLink())
      throw new Error(`심볼릭 링크는 검사하지 않음: ${p}`);
    return st.isDirectory() ? walk(p) : [p];
  });
}

/** 한글이 든 문자열 조각과 위치. */
function piecesAt(src) {
  return [...src.matchAll(PIECE)]
    .filter((m) => HANGUL.test(m[0]))
    .map((m) => ({ text: m[0], start: m.index, end: m.index + m[0].length }));
}
export const pieces = (src) => piecesAt(src).map((p) => p.text);

/** 짧은 코드로만 떨어진 이웃 조각을 이어 붙인 문장(조각 2개 이상인 것만). */
export function joined(src) {
  const out = [];
  let run = [];
  const flush = () => {
    if (run.length > 1) out.push(run.map((p) => p.text.trim()).join(" "));
  };
  for (const p of piecesAt(src)) {
    const prev = run.at(-1);
    const gap = prev ? src.slice(prev.end, p.start) : "";
    if (prev && gap.length <= JOIN_GAP && !gap.includes(";")) {
      run.push(p);
    } else {
      flush();
      run = [p];
    }
  }
  flush();
  return out;
}

/** 허용 예외 sha256 집합. 모양이 틀리면 throw(조용히 통과시키지 않음). */
export function loadAllowlist(path = ALLOWLIST) {
  const data = JSON.parse(readFileSync(path, "utf8"));
  if (!Array.isArray(data.entries)) throw new Error(`${path}: entries 배열`);
  return new Set(
    data.entries.map((e, i) => {
      if (!/^[0-9a-f]{64}$/.test(e?.sha256 ?? "") || !e.note?.trim()) {
        throw new Error(`${path} entries[${i}]: sha256(64 hex)·note 필수`);
      }
      return e.sha256;
    }),
  );
}

const LINTED = /\.(js|html|txt|json)$/;

/** 빌드 산출물(outDir) + 제품 섹션 소스를 검사한다. failures 빈 배열이면 통과, used = 쓰인 예외. */
export function lintBundle(outDir, allow = loadAllowlist()) {
  const failures = [];
  const used = new Set();
  const files = walk(outDir).filter(
    (p) => LINTED.test(p) && basename(p) !== "kb.json",
  );
  for (const file of files) {
    const name = relative(outDir, file).split(sep).join("/");
    const src = readFileSync(file, "utf8");
    for (const s of pieces(src)) {
      const hits = lintCopy(s);
      if (hits.length === 0) continue;
      const h = sha256(s);
      if (allow.has(h)) {
        used.add(h);
        continue;
      }
      failures.push(`${name}: ${hits.join(", ")} | "${s}" sha256=${h}`);
    }
    for (const s of joined(src)) {
      const hits = lintHits(s).filter(([id]) => WINDOW_RULES.has(id));
      if (hits.length) {
        failures.push(
          `${name}: 이어 붙인 문장 ${JSON.stringify(hits)} | "${s}"`,
        );
      }
    }
  }
  for (const rel of PRODUCT_SOURCES) {
    // 소스의 JSX 텍스트는 여러 줄로 감싸여 있으므로 줄바꿈이 아니라 {}<>·따옴표로 자르고 공백을 합친다.
    const src = readFileSync(resolve(webDir, rel), "utf8")
      .replace(/\/\*[\s\S]*?\*\//g, " ")
      .replace(/(^|[^:])\/\/.*$/gm, "$1");
    for (const raw of src.split(/["'`{}<>]/)) {
      const s = raw.replace(/\s+/g, " ").trim();
      if (!HANGUL.test(s)) continue;
      const hits = lintCopy(s, "product");
      if (hits.length) failures.push(`${rel}: ${hits.join(", ")} | "${s}"`);
    }
  }
  return { failures, used };
}

if (
  process.argv[1] &&
  resolve(process.argv[1]) === fileURLToPath(import.meta.url)
) {
  const out = resolve(process.argv[2] ?? join(webDir, "out"));
  const { failures } = lintBundle(out);
  if (failures.length) {
    console.error(
      `번들 금칙어 lint 위반 ${failures.length}건:\n${failures.join("\n")}`,
    );
    process.exit(1);
  }
  console.log(`번들 금칙어 lint 통과: ${out}`);
}
