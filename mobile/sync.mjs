import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";

const targets = {
  android: "android/app/src/main/assets/public",
  ios: "ios/App/App/public",
};
const platforms = process.argv.slice(2);
if (!platforms.length) platforms.push(...Object.keys(targets));
let kbHash;
for (const platform of platforms) {
  assert(Object.hasOwn(targets, platform), "Expected android or ios");
  const source = join("../dist/channels", platform);
  const manifest = JSON.parse(
    readFileSync(join(source, "build-manifest.json"), "utf8"),
  );
  assert.equal(manifest.channel, platform);
  const hash = createHash("sha256")
    .update(readFileSync(join(source, "kb.json")))
    .digest("hex");
  assert.equal(hash, manifest.kb_sha256);
  kbHash ??= hash;
  assert.equal(hash, kbHash, "Channel KB mismatch");
  const action =
    platform === "ios" && process.platform !== "darwin" ? "copy" : "sync";
  execFileSync(
    process.execPath,
    ["node_modules/@capacitor/cli/bin/capacitor", action, platform],
    {
      stdio: "inherit",
      env: { ...process.env, PROBIOFIT_PLATFORM: platform },
    },
  );
  const files = readdirSync(source, {
    recursive: true,
    withFileTypes: true,
  }).filter((file) => file.isFile());
  for (const file of files) {
    const path = join(file.parentPath, file.name);
    const dest = join(targets[platform], relative(source, path));
    assert(readFileSync(path).equals(readFileSync(dest)), dest);
  }
  console.log(
    `${platform} ${action}: ${files.length} files verified, KB ${manifest.kb_version}`,
  );
}
