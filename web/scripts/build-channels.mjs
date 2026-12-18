// 빌드 파이프라인(AR-S2, E5): ① 발행본 kb.json(머지된 파일) → ② sha256 → ③ 해시 상수를 넣은 Next 빌드 한 번
// → check-export·번들 금칙어 lint → 임시 복사본 HTML에 앱 meta CSP(H2, csp.mjs, web/out 불변) → ④ 세 채널 폴더(web·ios·android)에 같은 번들 + manifest → 채널 검증.
// 발행 빌드: 입력은 kb/published/kb.json만, --expect-sha256(publish_job 출력) 필수, 작업 트리가 깨끗하고
// KB 바이트가 HEAD의 blob과 같아야 한다(assume-unchanged 우회 차단), web/.env* 파일 금지(Next가 읽어 번들이
// manifest 밖 입력으로 바뀜), 발행본 kb_validate·copy_lint 재실행, gh 승인 확인(E3 approval_check: HEAD가
// --since(직전 발행 커밋)부터 HEAD까지 main 머지 PR마다 최종 커밋에 REVIEWERS.yml 지정 검수자 승인). --dev는 이 검사를 건너뛰고 --kb 기본값을 예제 KB로 둔다(테스트·로컬).
// 사용법: node web/scripts/build-channels.mjs --expect-sha256 <hex> --since <sha> [--dest <채널 루트, 기본 dist/channels>]
//         node web/scripts/build-channels.mjs --dev [--kb <kb.json>] [--expect-sha256 <hex>] [--dest ...]
// 제품 매칭 플래그는 env FEATURE_PRODUCT_MATCH(prepare-kb가 KB와 다르면 실패).
// 앱이 읽을 호스팅 상태 파일은 env PROBIOFIT_STATUS_URL(H4, 발행 빌드 필수·.invalid 금지, --dev 기본 DEV_STATUS_URL).
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { lintBundle } from "./bundle-lint.mjs";
import { CHANNELS, stageChannels, verifyChannels } from "./channels.mjs";
import { injectMetaCsp } from "./csp.mjs";
import { DEV_STATUS_URL, statusUrl } from "./status-url.mjs";

const webDir = resolve(fileURLToPath(import.meta.url), "../..");
const root = resolve(webDir, "..");

function die(msg) {
  console.error(`build-channels: ${msg}`);
  process.exit(1);
}

export function parseArgs(argv) {
  const opts = { dev: false };
  const flags = {
    "--kb": "kb",
    "--expect-sha256": "expect",
    "--dest": "dest",
    "--since": "since",
  };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--dev") opts.dev = true;
    else if (flags[argv[i]] && argv[i + 1] !== undefined)
      opts[flags[argv[i++]]] = argv[i];
    else throw new Error(`알 수 없는 인자: ${argv[i]}`);
  }
  return opts;
}

export const PUBLISHED = "kb/published/kb.json";
const ENV_FILES = [
  ".env",
  ".env.local",
  ".env.production",
  ".env.production.local",
];

/**
 * 머지된 소스 확인: KB 바이트가 HEAD blob과 같고, 작업 트리 전체가 HEAD와 같고, web/.env* 파일이 없다.
 * 반환: HEAD 커밋. 위반이면 throw. repo·web은 테스트용 주입(기본은 이 저장소).
 */
export function requireCommitted(bytes, repo = root, web = webDir) {
  const git = (args, encoding = "utf8") =>
    spawnSync("git", args, { cwd: repo, encoding, shell: false });
  const blob = git(["show", `HEAD:${PUBLISHED}`], "buffer");
  if (blob.status !== 0) throw new Error(`커밋되지 않은 KB: ${PUBLISHED}`);
  if (!Buffer.from(blob.stdout).equals(bytes)) {
    throw new Error(`KB가 HEAD의 ${PUBLISHED}와 다름`);
  }
  const status = git(["status", "--porcelain"]);
  if (status.status !== 0) throw new Error("git status 실패");
  if (status.stdout.trim()) {
    throw new Error(
      `작업 트리가 깨끗하지 않음(머지된 소스로만 빌드):\n${status.stdout}`,
    );
  }
  const envs = ENV_FILES.filter((f) => existsSync(resolve(web, f)));
  if (envs.length)
    throw new Error(`발행 빌드에 web/.env 파일 금지: ${envs.join(", ")}`);
  return git(["rev-parse", "HEAD"]).stdout.trim();
}

/** 발행 모드의 Python 게이트(uv, 셸 없이). 하나라도 실패하면 빌드 전에 멈춘다. */
function releaseGates(commit, since) {
  const gates = [
    ["kb_validate", PUBLISHED],
    ["copy_lint", PUBLISHED],
    ["approval_check", "--commit", commit, "--since", since],
  ];
  for (const [mod, ...args] of gates) {
    const r = spawnSync(
      "uv",
      ["run", "--locked", "python", "-m", `probiofit_backend.${mod}`, ...args],
      { cwd: root, stdio: "inherit", shell: false },
    );
    if (r.status !== 0)
      die(`${mod} 실패(종료 ${r.status ?? r.error?.message}): 발행 거절`);
  }
}

/** node 스크립트를 셸 없이 실행한다(npm .cmd를 피함). */
function node(args, env) {
  const r = spawnSync(process.execPath, args, {
    cwd: webDir,
    env: { ...process.env, ...env },
    stdio: "inherit",
  });
  if (r.status !== 0) die(`node ${args.join(" ")} 실패(종료 ${r.status})`);
}

function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
  } catch (e) {
    die(e.message);
  }
  if (!opts.dev) {
    // 입력은 한 경로뿐이라 --kb를 받지 않는다(경로 표기 차이로 헷갈리지 않게)
    if (opts.kb !== undefined)
      die(`발행 빌드는 --kb 없이 ${PUBLISHED}만 쓴다: ${opts.kb}`);
    if (opts.expect === undefined)
      die("발행 빌드는 --expect-sha256(publish_job 출력) 필수");
    if (opts.since === undefined)
      die("발행 빌드는 --since(직전 발행 커밋 sha) 필수");
  }
  // 상태 URL은 prepare-kb(번들 상수)·csp(connect-src) 자식·이 프로세스가 같은 env로 읽는다
  if (opts.dev && !process.env.PROBIOFIT_STATUS_URL?.trim())
    process.env.PROBIOFIT_STATUS_URL = DEV_STATUS_URL;
  let status;
  try {
    status = statusUrl();
  } catch (e) {
    die(e.message);
  }
  const kbPath = resolve(
    opts.kb ??
      resolve(root, opts.dev ? "kb/examples/valid/minimal.kb.json" : PUBLISHED),
  );
  const dest = resolve(opts.dest ?? resolve(root, "dist/channels"));

  // ①② 읽은 바이트 하나로 git 대조·해시·빌드 입력을 모두 한다
  let bytes;
  try {
    bytes = readFileSync(kbPath);
  } catch (e) {
    die(`KB 읽기 실패: ${e.message}`);
  }
  let commit = null;
  if (!opts.dev) {
    try {
      commit = requireCommitted(bytes);
    } catch (e) {
      die(e.message);
    }
  }
  const sha = createHash("sha256").update(bytes).digest("hex");
  if (opts.expect !== undefined && opts.expect !== sha) {
    die(`KB sha256 ${sha} ≠ --expect-sha256 ${opts.expect}`);
  }
  // 해시·git 가드 뒤, gh 승인 확인 전
  if (!opts.dev && (!status || new URL(status).hostname.endsWith(".invalid")))
    die(
      "발행 빌드는 PROBIOFIT_STATUS_URL(호스팅의 https://…/status.json) 필수: 없으면 앱이 긴급 중지를 받지 못함",
    );
  if (!opts.dev) releaseGates(commit, opts.since);
  let kb;
  try {
    kb = JSON.parse(bytes.toString("utf8"));
  } catch (e) {
    die(`KB JSON 파싱 실패: ${e.message}`);
  }

  // ③ 빌드 한 번 + 산출물 검사
  // package.json "build"과 같은 순서(prepare-kb → next build)
  const nextBin = createRequire(resolve(webDir, "package.json")).resolve(
    "next/dist/bin/next",
  );
  node(["scripts/prepare-kb.mjs"], { PROBIOFIT_KB: kbPath });
  node([nextBin, "build"]);
  node(["scripts/check-export.mjs"]);
  const out = resolve(webDir, "out");
  const { failures: lint } = lintBundle(out);
  if (lint.length)
    die(`번들 금칙어 lint 위반 ${lint.length}건:\n${lint.join("\n")}`);
  // 앱은 호스팅 헤더가 없어 meta CSP를 넣는다. 트리 해시가 같아야 하므로 세 채널 공통(§8, E5).
  // web/out은 다른 e2e·호스팅이 쓰므로 그대로 두고 임시 복사본에 넣어 채널로 보낸다.
  const staged = mkdtempSync(join(tmpdir(), "pbf-channels-"));

  // ④ 세 채널
  let bundle;
  let error;
  try {
    cpSync(out, staged, { recursive: true });
    injectMetaCsp(staged);
    bundle = stageChannels(staged, dest, {
      kb_version: kb.kb_version,
      kb_sha256: sha,
      feature_product_match: kb.feature_product_match,
      contact_email: process.env.PROBIOFIT_CONTACT_EMAIL?.trim() || null,
      status_url: status,
      source_commit: commit,
    });
  } catch (e) {
    error = e;
  } finally {
    rmSync(staged, { recursive: true, force: true });
  }
  if (error) die(error.message);
  const dirs = CHANNELS.map((c) => resolve(dest, c));
  const failures = verifyChannels(dirs, sha, bundle);
  if (failures.length) {
    // 검증 못 한 manifest가 남으면 운영 현황(D5)이 정상 빌드로 보여 주므로 채널 폴더를 지운다
    for (const d of dirs) rmSync(d, { recursive: true, force: true });
    die(`채널 검증 실패(채널 폴더 삭제):\n${failures.join("\n")}`);
  }
  console.log(
    `세 채널(${CHANNELS.join("·")}) 같은 해시: kb ${kb.kb_version} sha256=${sha} bundle_sha256=${bundle} → ${relative(root, dest)}`,
  );
}

if (
  process.argv[1] &&
  resolve(process.argv[1]) === fileURLToPath(import.meta.url)
)
  main();
