// E6 리허설: 긴급 중지·복원 런북(docs/runbook-restore-halt.md)의 기계로 확인 가능한 단계를 돌려 시간을 잰다.
// 사람 단계(PR 승인·머지·호스팅 반영)는 기록란에 "수동"으로 남기고, 여기서는 재지 않는다.
// 사용법: node web/scripts/rehearse-rollback.mjs [--record docs/rehearsals/E6-YYYY-MM-DD.md]
// --dev 빌드(예제 KB), 산출물은 임시 폴더. 단 빌드가 web/out·web/public/kb.json·web/src/generated를 덮어쓰므로 발행 빌드 직후엔 돌리지 않는다. git 상태는 바꾸지 않는다.
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(fileURLToPath(import.meta.url), "../../..");
const LIMIT_MS = 60 * 60 * 1000; // F-6 롤백: 재빌드·재배포 1시간 이내
const steps = [];

function run(cmd, args, env = {}) {
  return spawnSync(cmd, args, {
    cwd: root,
    env: { ...process.env, ...env },
    encoding: "utf8",
    shell: false,
  });
}

function step(name, fn) {
  const t0 = Date.now();
  let ok = false;
  let detail = "";
  try {
    detail = fn() ?? "";
    ok = true;
  } catch (e) {
    detail = e.message;
  }
  steps.push({ name, ok, ms: Date.now() - t0, detail });
  console.log(
    `${ok ? "OK  " : "FAIL"} ${name} (${Date.now() - t0}ms) ${detail}`,
  );
}

const statusCheck = (file) =>
  run("uv", [
    "run",
    "--locked",
    "python",
    "-m",
    "probiofit_backend.status_validate",
    file,
  ]);

function build(kb, dest, productMatch = false) {
  const env = { FEATURE_PRODUCT_MATCH: productMatch ? "true" : "" };
  const r = run(
    process.execPath,
    ["web/scripts/build-channels.mjs", "--dev", "--kb", kb, "--dest", dest],
    env,
  );
  if (r.status !== 0)
    throw new Error(`build-channels 실패:\n${r.stdout}${r.stderr}`);
  const m = /bundle_sha256=([0-9a-f]{64})/.exec(r.stdout);
  if (!m) throw new Error("bundle_sha256 출력 없음");
  return m[1];
}

const tmp = mkdtempSync(resolve(tmpdir(), "e6-rehearsal-"));
const readJson = (p) => JSON.parse(readFileSync(p, "utf8"));
const write = (p, o) => writeFileSync(p, `${JSON.stringify(o, null, 2)}\n`);

// 1. 긴급 중지: status.json 수정 → 검증기 통과, 켜는 변경은 거절
step("긴급 중지: halted=true 상태 파일 검증 통과", () => {
  const p = resolve(tmp, "status.halt.json");
  write(p, {
    ...readJson(resolve(root, "web/public/status.json")),
    halted: true,
    notice: "점검 중입니다",
  });
  const r = statusCheck(p);
  if (r.status !== 0) throw new Error(r.stdout + r.stderr);
});
step("긴급 중지: 켜는 키가 든 파일은 거절", () => {
  const p = resolve(tmp, "status.enable.json");
  write(p, {
    ...readJson(resolve(root, "web/public/status.json")),
    feature_product_match: true,
  });
  const r = statusCheck(p);
  if (
    r.status !== 1 ||
    !/FAIL/.test(r.stdout) ||
    !/feature_product_match/.test(r.stdout)
  )
    throw new Error(
      `스키마 거절이 아님(종료 ${r.status}): ${r.stdout}${r.stderr}`,
    );
});
step("긴급 중지 해제(복귀): 발행본 status.json 그대로 통과", () => {
  const r = statusCheck(resolve(root, "web/public/status.json"));
  if (r.status !== 0) throw new Error(r.stdout + r.stderr);
});

// 2. 복원: 기준 KB 빌드 → 다른 버전 빌드 → 기준 KB로 되돌려 재빌드, 번들 해시 동일
const baseKb = resolve(root, "kb/examples/valid/minimal.kb.json");
const badKb = resolve(tmp, "bad.kb.json");
const kb = readJson(baseKb);
write(badKb, { ...kb, kb_version: "0.1.1", feature_product_match: true });
const dest = resolve(tmp, "channels");
let h0;
let h1;
let h2;
step("복원: 기준 KB(0.1.0) 세 채널 빌드", () => {
  h0 = build(baseKb, dest);
  return `bundle=${h0.slice(0, 12)}`;
});
step("복원: 문제 버전(0.1.1, 제품 매칭 ON) 빌드(되돌릴 대상)", () => {
  h1 = build(badKb, dest, true);
  if (h1 === h0) throw new Error("두 버전 번들이 같음(리허설 무의미)");
  return `bundle=${h1.slice(0, 12)}`;
});
step("복원: 제품 OFF 기준 KB로 되돌려 재빌드 → 최초 번들과 같은 해시", () => {
  h2 = build(baseKb, dest);
  if (h2 !== h0) throw new Error(`복원 번들 ${h2} ≠ 기준 ${h0}`);
  return `bundle=${h2.slice(0, 12)}`;
});
step(
  "복원: OFF manifest 확인(제품 키·코드 grep은 빌드 안 check-export 7번)",
  () => {
    const sha = createHash("sha256").update(readFileSync(baseKb)).digest("hex");
    const m = readJson(resolve(dest, "web/build-manifest.json"));
    if (m.kb_sha256 !== sha || m.feature_product_match !== false)
      throw new Error("manifest 불일치 또는 제품 매칭 ON");
  },
);

const total = steps.reduce((a, s) => a + s.ms, 0);
const allOk = steps.every((s) => s.ok) && total <= LIMIT_MS;
rmSync(tmp, { recursive: true, force: true }); // 단계 밖 예외는 드물어 finally 대신 여기서 정리

const ri = process.argv.indexOf("--record");
if (ri > 0 && process.argv[ri + 1]) {
  const path = resolve(root, process.argv[ri + 1]);
  const dirty = run("git", ["status", "--porcelain"]).stdout.trim()
    ? " (미커밋 변경 있음)"
    : "";
  const commit =
    run("git", ["rev-parse", "--short", "HEAD"]).stdout.trim() + dirty;
  const rows = steps
    .map(
      (s) =>
        `| ${s.name} | ${s.ok ? "통과" : "실패"} | ${(s.ms / 1000).toFixed(1)}초 | ${s.detail.replace(/\n/g, " ").slice(0, 120)} |`,
    )
    .join("\n");
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(
    path,
    `# E6 리허설 기록\n\n- 실행: ${new Date().toISOString()}\n- 커밋: ${commit}\n- 명령: \`node web/scripts/rehearse-rollback.mjs --record ${process.argv[ri + 1]}\`\n- 범위: 기계 단계만(예제 KB, \`--dev\` 빌드, 임시 폴더). PR 승인·머지·호스팅 반영은 수동 단계라 재지 않았다(런북 "수동 단계" 참고).\n- 기준: F-6 "재빌드·재배포 1시간 이내". 기계 단계 합계 ${(total / 1000).toFixed(1)}초.\n- 결과: **${allOk ? "통과" : "실패"}**\n\n| 단계 | 결과 | 시간 | 비고 |\n|---|---|---|---|\n${rows}\n`,
  );
}
console.log(
  `${allOk ? "통과" : "실패"}: 기계 단계 합계 ${(total / 1000).toFixed(1)}초`,
);
process.exit(allOk ? 0 : 1);
