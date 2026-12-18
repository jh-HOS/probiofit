// 세 채널 번들(AR-S2 ③④, §11.2): 한 번 빌드한 web/out을 채널 폴더(web·ios·android)에 그대로 놓고
// build-manifest.json을 붙인다. 앱 채널은 WebView 래퍼(H1)가 이 폴더를 자산으로 가져간다.
// verify는 채널 폴더마다 독립적으로 확인한다: kb.json sha256 = JS 번들 상수(64 hex는 번들에 하나뿐)
// = 기대 해시 = manifest(kb_sha256·kb_version·channel), 채널 이름은 서로 달라야 하고 모든 채널의 번들
// 트리 해시가 같다. manifest의 트리 해시는 같은 폴더 안 자기 서명이므로, 빌드가 출력한 번들 해시를
// --bundle-sha256으로 넘기면 외부 기준과도 대조한다. 래퍼가 자산을 복사한 뒤의 폴더(H1)도 같은 CLI:
// node web/scripts/channels.mjs verify --sha256 <kb hex> [--bundle-sha256 <hex>] <폴더>...
import { createHash } from "node:crypto";
import {
  cpSync,
  existsSync,
  lstatSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { isAbsolute, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

export const CHANNELS = ["web", "ios", "android"];
export const MANIFEST = "build-manifest.json";
const HEX64 = /[0-9a-f]{64}/g;
const IS_HEX64 = /^[0-9a-f]{64}$/;

const sha256 = (buf) => createHash("sha256").update(buf).digest("hex");

/** 파일 목록. 심볼릭 링크는 거부한다(번들에 없고, 루프·바깥 파일 위험). */
function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    const st = lstatSync(p);
    if (st.isSymbolicLink()) throw new Error(`심볼릭 링크 거부: ${p}`);
    return st.isDirectory() ? walk(p) : [p];
  });
}
const rel = (root, p) => relative(root, p).split(sep).join("/");
const inside = (parent, child) => {
  const r = relative(parent, child);
  return r === "" || (!r.startsWith("..") && !isAbsolute(r));
};

/** manifest를 뺀 모든 파일의 "경로\0sha256\n"을 경로 순으로 이어 해시한다. */
export function treeHash(dir) {
  const lines = walk(dir)
    .map((p) => [rel(dir, p), p])
    .filter(([r]) => r !== MANIFEST)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([r, p]) => `${r}\0${sha256(readFileSync(p))}\n`);
  return sha256(lines.join(""));
}

/** JS 번들에 들어간 KB 해시 상수. 64 hex가 정확히 하나가 아니면 어느 파일인지와 함께 throw. */
export function bundledKbSha(dir) {
  const found = new Map();
  for (const p of walk(dir).filter((x) => x.endsWith(".js"))) {
    for (const h of readFileSync(p, "utf8").match(HEX64) ?? []) {
      found.set(h, rel(dir, p));
    }
  }
  if (found.size !== 1) {
    const where = [...found].map(([h, f]) => `${h.slice(0, 12)}…@${f}`);
    throw new Error(
      `JS 번들의 64 hex 상수 ${found.size}개(1개여야 함) ${where.join(", ")}`,
    );
  }
  return [...found.keys()][0];
}

/** outDir을 destRoot/<채널>에 복사하고 manifest를 쓴다. 기존 채널 폴더는 지운다. 반환: 번들 트리 해시. */
export function stageChannels(outDir, destRoot, info) {
  if (inside(outDir, destRoot) || inside(destRoot, outDir)) {
    throw new Error(`채널 루트와 빌드 산출물이 겹침: ${destRoot} / ${outDir}`);
  }
  const bundle = treeHash(outDir);
  try {
    for (const channel of CHANNELS) {
      const dest = join(destRoot, channel);
      rmSync(dest, { recursive: true, force: true });
      cpSync(outDir, dest, { recursive: true });
      const manifest = { channel, ...info, bundle_sha256: bundle };
      writeFileSync(
        join(dest, MANIFEST),
        `${JSON.stringify(manifest, null, 2)}\n`,
      );
    }
  } catch (e) {
    // 일부 채널만 새 manifest가 남으면 운영 현황(D5)이 섞인 빌드를 보여 주므로 모두 지운다
    for (const channel of CHANNELS) {
      rmSync(join(destRoot, channel), { recursive: true, force: true });
    }
    throw e;
  }
  return bundle;
}

function verifyOne(dir, expectedSha, f) {
  if (!existsSync(join(dir, "kb.json")) || !existsSync(join(dir, MANIFEST))) {
    f(`kb.json 또는 ${MANIFEST} 없음`);
    return null;
  }
  const kbBytes = readFileSync(join(dir, "kb.json"));
  const kbSha = sha256(kbBytes);
  if (kbSha !== expectedSha) f(`kb.json sha256 ${kbSha} ≠ 기대 ${expectedSha}`);
  try {
    const constSha = bundledKbSha(dir);
    if (constSha !== kbSha) f(`번들 상수 ${constSha} ≠ kb.json ${kbSha}`);
  } catch (e) {
    f(e.message);
  }
  let m;
  let kb;
  try {
    m = JSON.parse(readFileSync(join(dir, MANIFEST), "utf8"));
    kb = JSON.parse(kbBytes.toString("utf8"));
  } catch (e) {
    f(`${MANIFEST}·kb.json 파싱 실패: ${e.message}`);
    return null;
  }
  if (m.kb_sha256 !== kbSha)
    f(`manifest kb_sha256 ${m.kb_sha256} ≠ kb.json ${kbSha}`);
  if (m.kb_version !== kb.kb_version)
    f(`manifest kb_version ${m.kb_version} ≠ kb.json ${kb.kb_version}`);
  if (m.feature_product_match !== kb.feature_product_match) {
    f(`manifest feature_product_match ≠ kb.json ${kb.feature_product_match}`);
  }
  if (!CHANNELS.includes(m.channel)) f(`manifest channel 모름: ${m.channel}`);
  // 상태 파일 URL(H4): manifest = 번들 상수 = meta CSP connect-src. 트리가 같으므로 채널끼리도 같다.
  const status = m.status_url;
  if (status !== null && typeof status !== "string")
    f(`manifest status_url 없음: ${status}`);
  else {
    const js = walk(dir).filter((x) => x.endsWith(".js"));
    if (status && !js.some((p) => readFileSync(p, "utf8").includes(status)))
      f(`번들에 status_url 상수 없음: ${status}`);
    const html = readFileSync(join(dir, "index.html"), "utf8");
    const connect = html.match(/connect-src ([^;"]*)/)?.[1];
    const want = `'self'${status ? ` ${new URL(status).origin}` : ""}`;
    if (connect !== want) f(`meta connect-src ${connect} ≠ ${want}`);
  }
  const tree = treeHash(dir);
  if (m.bundle_sha256 !== tree) f(`manifest bundle_sha256 ≠ 실제 트리 ${tree}`);
  return { channel: m.channel, tree };
}

/** 채널 폴더들을 검사한다. 실패 메시지 목록(빈 배열이면 통과). bundleSha가 있으면 트리 해시도 대조. */
export function verifyChannels(dirs, expectedSha, bundleSha) {
  if (!IS_HEX64.test(expectedSha ?? ""))
    return [`기대 해시가 64 hex가 아님: ${expectedSha}`];
  if (bundleSha !== undefined && !IS_HEX64.test(bundleSha)) {
    return [`기대 번들 해시가 64 hex가 아님: ${bundleSha}`];
  }
  if (dirs.length === 0) return ["채널 폴더 없음"];
  const failures = [];
  const real = new Set();
  const seen = new Map();
  for (const dir of dirs) {
    const f = (msg) => failures.push(`${dir}: ${msg}`);
    let rp;
    try {
      rp = realpathSync(dir);
    } catch {
      f("폴더 없음");
      continue;
    }
    if (real.has(rp)) f("같은 폴더를 두 번 넘김");
    real.add(rp);
    let r;
    try {
      r = verifyOne(dir, expectedSha, f);
    } catch (e) {
      f(e.message);
    }
    if (!r) continue;
    if ([...seen.values()].some((v) => v.channel === r.channel))
      f(`채널 ${r.channel} 중복`);
    if (bundleSha !== undefined && r.tree !== bundleSha)
      f(`번들 트리 ${r.tree} ≠ 기대 ${bundleSha}`);
    seen.set(dir, r);
  }
  if (new Set([...seen.values()].map((v) => v.tree)).size > 1) {
    const list = [...seen].map(([d, v]) => `${d}=${v.tree.slice(0, 12)}`);
    failures.push(`채널 번들이 서로 다름: ${list.join(", ")}`);
  }
  return failures;
}

/** CLI 인자: verify --sha256 <hex> [--bundle-sha256 <hex>] <폴더>... */
export function parseVerifyArgs(argv) {
  const [cmd, ...rest] = argv;
  const opts = { dirs: [] };
  for (let i = 0; i < rest.length; i++) {
    if (rest[i] === "--sha256") opts.sha = rest[++i];
    else if (rest[i] === "--bundle-sha256") opts.bundle = rest[++i];
    else opts.dirs.push(resolve(rest[i]));
  }
  return cmd === "verify" && opts.sha !== undefined && opts.dirs.length
    ? opts
    : null;
}

if (
  process.argv[1] &&
  resolve(process.argv[1]) === fileURLToPath(import.meta.url)
) {
  const opts = parseVerifyArgs(process.argv.slice(2));
  if (!opts) {
    console.error(
      "사용법: node web/scripts/channels.mjs verify --sha256 <hex> [--bundle-sha256 <hex>] <채널 폴더>...",
    );
    process.exit(2);
  }
  const failures = verifyChannels(opts.dirs, opts.sha, opts.bundle);
  if (failures.length) {
    console.error(failures.join("\n"));
    process.exit(1);
  }
  console.log(
    `채널 ${opts.dirs.length}개 같은 해시: kb ${opts.sha.slice(0, 12)}…`,
  );
}
