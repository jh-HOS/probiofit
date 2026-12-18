// A5 완료 확인: 정적 빌드 결과가 "입력 전 선로딩"(NFR-1)과 "KB 별도 파일"(NFR-5, AR-S2)을 지키는지.
// 실제 네트워크 감시 E2E는 J2에서 한다. 여기서는 빌드 산출물로 확인한다.
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const webDir = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(webDir, process.argv[2] ?? "out"); // e2e-products는 ON 빌드 폴더를 넘긴다
const failures = [];
const fail = (msg) => failures.push(msg);

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}
const urlOf = (p) => `/${relative(out, p).split(sep).join("/")}`;

if (!existsSync(join(out, "index.html"))) {
  console.error("out/index.html 없음: 먼저 next build");
  process.exit(1);
}
const html = readFileSync(join(out, "index.html"), "utf8");
const files = walk(out);

// 1. kb.json은 별도 정적 파일이고, 번들 상수 해시와 바이트가 일치한다(AR-S2).
const meta = readFileSync(join(webDir, "src/generated/kb-meta.ts"), "utf8");
const expected = /KB_SHA256 = "([0-9a-f]{64})"/.exec(meta)?.[1];
const kbFile = join(out, "kb.json");
if (!existsSync(kbFile)) fail("out/kb.json 없음");
else {
  const actual = createHash("sha256")
    .update(readFileSync(kbFile))
    .digest("hex");
  if (actual !== expected)
    fail(`kb.json sha256 ${actual} ≠ 번들 상수 ${expected}`);
}

// 2. 첫 HTML이 kb.json을 선로딩한다.
if (
  !/<link rel="preload" href="\/kb\.json" as="fetch" crossorigin=""\/>/.test(
    html,
  )
) {
  fail('index.html에 <link rel="preload" href="/kb.json" as="fetch"> 없음');
}

// 3. 모든 JS·CSS 청크를 첫 HTML이 직접 불러온다(나중에 지연 로드되는 청크 0).
for (const f of files.filter((p) => p.includes(`${sep}chunks${sep}`))) {
  if (/\.(js|css)$/.test(f) && !html.includes(`"${urlOf(f)}"`)) {
    fail(`index.html이 불러오지 않는 청크: ${urlOf(f)}`);
  }
}

// 4. 웹폰트 파일 없음(시스템 글꼴, 폰트 요청 0). 넣게 되면 index.html에서 선로딩해야 한다.
for (const f of files.filter((p) => /\.(woff2?|ttf|otf|eot)$/i.test(p))) {
  if (!html.includes(urlOf(f))) fail(`선로딩되지 않는 폰트: ${urlOf(f)}`);
}

// 5. KB 내용이 HTML·JS에 인라인되지 않는다(LCP 경로 밖, NFR-5).
// 키 이름만 있는 경우(엔진 로더의 키 목록)는 허용하고, 키 뒤에 배열 값이 오면 KB 본문으로 본다.
// JSON(따옴표 키), JS 문자열 안의 이스케이프된 JSON(\"키\"), 컴파일된 객체 리터럴(맨 키)을 잡는다.
const KB_BODY = /\\?["']?approvals\\?["']?\s*:\s*\[/;
for (const f of files.filter((p) => /\.(js|html)$/.test(p))) {
  if (KB_BODY.test(readFileSync(f, "utf8"))) {
    fail(`KB 내용이 인라인됨: ${urlOf(f)}`);
  }
}

// 6. 소스에 동적 import·next/dynamic 없음(입력 의존 지연 로드 금지).
for (const f of walk(join(webDir, "src")).filter((p) => /\.tsx?$/.test(p))) {
  const src = readFileSync(f, "utf8");
  if (/\bimport\s*\(|next\/dynamic/.test(src)) {
    fail(`동적 import: ${relative(webDir, f)}`);
  }
}

// 7. 제품 매칭 OFF 빌드(기본)는 번들·KB에 제품 코드·데이터가 없다(AC-6.4, F-6 "OFF일 때", G6).
// 제품 레코드 필드 키와 제품 화면 문구(PRD 고정 문자열)를 찾는다. 빈 필드·키 이름은 허용한다(검사 5와 같은 기준):
// KB 로더가 OFF KB를 거부하려고 갖는 최상위 키 목록(products·product_strain_links)과 엔진 결과의 빈
// products 필드(차단 결과의 "제품 0개" 타입 보장). 제품 데이터·문구는 아니다. ON/OFF는 out의 kb.json 플래그로 판단.
const OFF_FORBIDDEN = [
  "report_no",
  "product_id",
  "strain_id_token_present",
  "match_level",
  "manual_source_url",
  "matched_source_string",
  "raw_material_text",
  "chng_dt",
  "같은 종이지만 연구된 균주와 같은지 확인되지 않았습니다", // L2_NOTICE(AC-6.3)
  "신고 원재료에서 균주 번호 확인 안 됨", // AC-6.7 배지
  "균주별 제품 정보", // 제품 섹션 제목
  "품목제조신고번호",
  "선정 기준", // 선정 기준 페이지(OFF면 제외)
];
const outKb = existsSync(kbFile)
  ? JSON.parse(readFileSync(kbFile, "utf8"))
  : null;
if (outKb?.feature_product_match !== /PRODUCT_MATCH = true/.test(meta))
  fail("out/kb.json 제품 플래그와 빌드 상수 PRODUCT_MATCH가 다름");
if (outKb && outKb.feature_product_match === false) {
  for (const f of files.filter((p) => /\.(js|html|json|txt)$/.test(p))) {
    const text = readFileSync(f, "utf8");
    const hit = OFF_FORBIDDEN.filter((s) => text.includes(s));
    if (hit.length)
      fail(`OFF 빌드에 제품 문자열 ${hit.join(", ")}: ${urlOf(f)}`);
  }
  const keys = ["products", "product_strain_links"].filter((k) => k in outKb);
  if (keys.length) fail(`OFF 빌드 KB에 제품 키: ${keys.join(", ")}`);
}

if (failures.length) {
  for (const m of failures) console.error(`FAIL ${m}`);
  process.exit(1);
}
console.log("check-export: ok");
