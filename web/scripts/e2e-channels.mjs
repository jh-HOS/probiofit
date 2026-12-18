// E5 완료 확인: build-channels가 만든 세 채널(dist/channels)이 같은 해시이고, 어느 채널이든 KB·번들
// 상수·manifest·파일 하나가 어긋나면 검증이 실패한다. 번들 lint와 발행 빌드의 git·해시 가드도 본다.
// build-channels --dev 다음에 실행한다(npm test). 재빌드 없이 임시 복사본을 변조한다.
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  cpSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { PUBLISHED, requireCommitted } from "./build-channels.mjs";
import { lintBundle, loadAllowlist } from "./bundle-lint.mjs";
import { CHANNELS, MANIFEST, treeHash, verifyChannels } from "./channels.mjs";
import { lintCopy } from "./copy-lint.mjs";

const webDir = resolve(fileURLToPath(import.meta.url), "../..");
const root = resolve(webDir, "..");
const src = resolve(root, "dist/channels");
const failures = [];
const check = (ok, msg) => ok || failures.push(msg);

const sha = createHash("sha256")
  .update(readFileSync(join(src, "web/kb.json")))
  .digest("hex");
const tmp = mkdtempSync(join(tmpdir(), "pbf-channels-"));
let n = 0;
/** 세 채널 복사본을 만들고 mutate(dirs)를 적용한 뒤 검증 결과를 돌려준다. */
function variant(mutate, bundle) {
  const base = join(tmp, String(n++));
  const dirs = CHANNELS.map((c) => {
    cpSync(join(src, c), join(base, c), { recursive: true });
    return join(base, c);
  });
  mutate(dirs);
  return verifyChannels(dirs, sha, bundle);
}
const chunk = (dir) => {
  const d = join(dir, "_next/static/chunks");
  const f = readdirSync(d).find((x) =>
    readFileSync(join(d, x), "utf8").includes(sha),
  );
  return join(d, f);
};
const edit = (p, fn) => writeFileSync(p, fn(readFileSync(p, "utf8")));
/** 변조 뒤 manifest의 bundle_sha256을 다시 계산해(일관된 재서명) 다른 검사만 남긴다. */
const resign = (dirs) => {
  for (const d of dirs) {
    edit(join(d, MANIFEST), (s) =>
      JSON.stringify({ ...JSON.parse(s), bundle_sha256: treeHash(d) }),
    );
  }
};

try {
  // 1. 원본: 세 채널 같은 해시, manifest 일치
  check(
    verifyChannels(
      CHANNELS.map((c) => join(src, c)),
      sha,
    ).length === 0,
    "원본 채널 검증 실패",
  );
  const manifests = CHANNELS.map((c) =>
    JSON.parse(readFileSync(join(src, c, MANIFEST), "utf8")),
  );
  check(
    manifests.every(
      (m, i) =>
        m.channel === CHANNELS[i] &&
        m.kb_sha256 === sha &&
        m.bundle_sha256 === manifests[0].bundle_sha256,
    ),
    "manifest 채널·해시 불일치",
  );

  // 2. 변조는 모두 실패해야 한다
  const cases = {
    "ios kb.json 1바이트": ([, ios]) =>
      edit(join(ios, "kb.json"), (s) => s.replace("0.1.0", "0.1.1")),
    "android 번들 상수": ([, , and]) =>
      edit(chunk(and), (s) => s.replace(sha, "0".repeat(64))),
    "web 파일 추가": ([web]) => writeFileSync(join(web, "extra.txt"), "x"),
    "ios 청크 수정": ([, ios]) => edit(chunk(ios), (s) => `${s}\n`),
    "manifest kb_sha256": ([web]) =>
      edit(join(web, MANIFEST), (s) =>
        s.replace(`"kb_sha256": "${sha}"`, `"kb_sha256": "${"1".repeat(64)}"`),
      ),
    "manifest 없음": ([, , and]) => rmSync(join(and, MANIFEST)),
    "두 번째 64 hex 상수(재서명)": (dirs) => {
      for (const d of dirs) edit(chunk(d), (s) => `${s}\n//${"a".repeat(64)}`);
      resign(dirs);
    },
    "모든 채널 번들 상수(재서명)": (dirs) => {
      for (const d of dirs)
        edit(chunk(d), (s) => s.replace(sha, "0".repeat(64)));
      resign(dirs);
    },
    "ios만 청크 수정(재서명)": (dirs) => {
      edit(chunk(dirs[1]), (s) => `${s}\n`);
      resign(dirs);
    },
    "manifest channel 중복": ([, , and]) =>
      edit(join(and, MANIFEST), (s) => s.replace('"android"', '"web"')),
    "manifest kb_version": ([, ios]) =>
      edit(join(ios, MANIFEST), (s) => s.replace('"0.1.0"', '"9.9.9"')),
  };
  for (const [name, fn] of Object.entries(cases)) {
    check(variant(fn).length > 0, `변조 통과: ${name}`);
  }
  // 모든 채널을 같게 바꾸고 재서명하면 자기 서명만으로는 못 잡는다 → 빌드가 출력한 번들 해시로 잡는다
  const html = (dirs) => {
    for (const d of dirs) edit(join(d, "index.html"), (s) => `${s}<!-- x -->`);
    resign(dirs);
  };
  check(
    variant(html).length === 0,
    "전 채널 재서명은 자기 서명만으로 통과해야 함(전제)",
  );
  check(
    variant(html, manifests[0].bundle_sha256).length > 0,
    "번들 해시 대조가 전 채널 변조를 놓침",
  );
  check(
    variant(() => {}, manifests[0].bundle_sha256).length === 0,
    "번들 해시 대조가 원본을 거부",
  );
  const webDirs = [0, 1, 2].map(() => join(src, "web"));
  check(verifyChannels(webDirs, sha).length > 0, "같은 폴더 세 번이 통과");
  check(verifyChannels([], sha).length > 0, "폴더 0개가 통과");
  check(
    verifyChannels(
      CHANNELS.map((c) => join(src, c)),
      "f".repeat(64),
    ).length > 0,
    "다른 기대 해시 통과",
  );

  // 3. 번들 lint: 허용 예외 없으면 실패, 새 금칙어 문구(JS·HTML·보간으로 갈라진 문장)는 실패.
  // 예외가 전부 쓰이는지는 OFF·ON 빌드를 합쳐 e2e-products가 본다.
  const empty = join(tmp, "empty.json");
  writeFileSync(empty, '{"entries":[]}');
  const web = join(src, "web");
  check(
    lintBundle(web, loadAllowlist(empty)).failures.length > 0,
    "예외 없이 번들 lint 통과",
  );
  const { failures: lf } = lintBundle(web);
  check(lf.length === 0, `번들 lint 위반: ${lf.join(" / ")}`);
  const badCases = {
    "JS 문구": (d) =>
      edit(chunk(d), (s) => `${s}\nconst x="장 질환을 치료합니다";`),
    "HTML 문구": (d) =>
      edit(join(d, "index.html"), (s) => `${s}<p>장 질환을 치료합니다</p>`),
    "보간으로 갈라진 문장": (d) =>
      edit(
        chunk(d),
        (s) => `${s}\nconst y=["과민성 대장 증후군에 ",n," 추천"];`,
      ),
  };
  check(
    lintCopy("과민성 대장 증후군에 ").length + lintCopy(" 추천").length === 0,
    "보간 조각이 단독으로 걸림(전제)",
  );
  for (const [name, fn] of Object.entries(badCases)) {
    const bad = join(tmp, `bad-${name}`);
    cpSync(web, bad, { recursive: true });
    fn(bad);
    check(lintBundle(bad).failures.length > 0, `금칙어 통과: ${name}`);
  }
  writeFileSync(empty, '{"entries":[{"sha256":"x"}]}');
  let threw = false;
  try {
    loadAllowlist(empty);
  } catch {
    threw = true;
  }
  check(threw, "모양이 틀린 예외 파일이 통과");

  // 4. 발행 빌드 가드(빌드 전에 멈춤)
  const bc = (...args) =>
    spawnSync(process.execPath, ["scripts/build-channels.mjs", ...args], {
      cwd: webDir,
      encoding: "utf8",
    });
  const outside = join(tmp, "kb.json");
  cpSync(join(src, "web/kb.json"), outside);
  const guards = [
    [["--kb", outside, "--expect-sha256", sha], /--kb 없이/],
    [[], /--expect-sha256\(publish_job 출력\) 필수/],
    [["--expect-sha256", sha], /--since\(직전 발행 커밋 sha\) 필수/],
    // 발행본이 없으면 읽기 실패, 있으면 일부러 틀린 해시 → 어느 쪽이든 빌드 전에 종료 1
    [
      [
        ...["--expect-sha256", "0".repeat(64), "--since", "0".repeat(40)],
        ...["--dest", join(tmp, "d")],
      ],
      /KB 읽기 실패|커밋되지 않은 KB|작업 트리|≠ --expect-sha256/,
    ],
    [
      ["--dev", "--kb", outside, "--expect-sha256", "0".repeat(64)],
      /≠ --expect-sha256/,
    ],
  ];
  for (const [args, re] of guards) {
    const r = bc(...args);
    check(
      r.status === 1 && re.test(r.stderr),
      `발행 가드 ${args.join(" ")}: ${r.stderr}`,
    );
  }

  // 5. 머지된 소스 가드(requireCommitted): 임시 git 저장소에서 통과·바이트 불일치·더러운 트리·.env
  const repo = join(tmp, "repo");
  const g = (...a) =>
    spawnSync("git", ["-c", "user.name=t", "-c", "user.email=t@t", ...a], {
      cwd: repo,
    });
  mkdirSync(join(repo, "kb/published"), { recursive: true });
  mkdirSync(join(repo, "web"));
  const kbBytes = readFileSync(outside);
  writeFileSync(join(repo, PUBLISHED), kbBytes);
  g("init", "-q");
  g("add", ".");
  g("commit", "-q", "-m", "kb");
  const rc = (bytes) => {
    try {
      return requireCommitted(bytes, repo, join(repo, "web"));
    } catch (e) {
      return e.message;
    }
  };
  check(
    /^[0-9a-f]{40}$/.test(rc(kbBytes)),
    `깨끗한 저장소 거부: ${rc(kbBytes)}`,
  );
  check(
    rc(Buffer.concat([kbBytes, Buffer.from(" ")])).includes("HEAD의"),
    "KB 바이트 불일치 통과",
  );
  writeFileSync(join(repo, "untracked.txt"), "x");
  check(rc(kbBytes).includes("작업 트리"), "더러운 트리 통과");
  rmSync(join(repo, "untracked.txt"));
  writeFileSync(join(repo, "web/.env.local"), "X=1");
  g("add", "-f", "web/.env.local");
  g("commit", "-q", "-m", "env");
  check(rc(kbBytes).includes(".env"), "web/.env 파일 통과");
} finally {
  rmSync(tmp, { recursive: true, force: true });
}

if (failures.length) {
  console.error(
    `e2e-channels 실패 ${failures.length}건:\n${failures.join("\n")}`,
  );
  process.exit(1);
}
console.log("e2e-channels: ok");
