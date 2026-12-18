import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");

// Run only local checks with example KB and fictional golden scenarios.
// The release build and its approval gates are separate entry points.
const env = { ...process.env, FEATURE_PRODUCT_MATCH: "false" };
for (const [script, ...args] of [
  ["build-channels.mjs", "--dev"],
  ["e2e-ag.mjs"],
  ["e2e-golden.mjs"],
  ["e2e-network.mjs"],
]) {
  const { status, signal, error } = spawnSync(
    process.execPath,
    [resolve(web, "scripts", script), ...args],
    { cwd: web, env, stdio: "inherit" },
  );
  if (error) throw error;
  if (status !== 0) {
    console.error(`${script}: KPI 검사 중단 (${signal ?? status})`);
    process.exit(status ?? 1);
  }
}
