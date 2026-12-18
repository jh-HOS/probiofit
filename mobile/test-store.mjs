// H8 스토어 제출 패키지 정적 점검(PRD §6.4 제출 서류 행, docs/store-submission.md).
// 1) 실패(종료 1): 제출 양식 답("데이터 수집 안 함"·추적 없음·권한 없음)과 어긋나는 네이티브 설정,
//    두 플랫폼·Capacitor 설정 사이 앱 ID·이름·버전 불일치.
// 2) 제출 전 사람 몫(기본은 보고만, --release면 종료 1): 개발용 앱 ID, Capacitor 템플릿 그대로인
//    아이콘·스플래시, 릴리스 서명·Apple 팀 미설정.
// 동기화·브라우저·SDK 없이 저장소 파일만 읽는다. 템플릿 비교는 node_modules의 Capacitor CLI 템플릿을
// 메모리에서 풀어 바이트 단위로 한다(Capacitor 9.2.0 고정은 test-security가 확인).
// 사용법: mobile 폴더에서 node test-store.mjs [--release] (npm run test:store)
import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, relative } from "node:path";
import { gunzipSync } from "node:zlib";

const release = process.argv.includes("--release");
const require = createRequire(import.meta.url);
const read = (p) => readFileSync(p, "utf8");
const failures = [];
const pending = [];
const fail = (msg) => failures.push(msg);
const one = (text, re, label) => {
  const all = [...text.matchAll(re)].map((m) => m[1]);
  if (all.length === 0) fail(`${label}: 찾지 못함`);
  if (new Set(all).size > 1) fail(`${label}: 값이 여럿(${all.join(", ")})`);
  return all[0];
};

// --- 양식 답과 어긋나는 설정 ---
const manifest = read("android/app/src/main/AndroidManifest.xml");
const perms = [
  ...manifest.matchAll(/uses-permission[^>]*android:name="([^"]+)"/g),
]
  .map((m) => m[1])
  .sort();
if (perms.join() !== "android.permission.INTERNET")
  fail(`Android 권한은 INTERNET 하나여야 함: ${perms.join(", ") || "없음"}`);
if (/uses-feature|android:sharedUserId/.test(manifest))
  fail("Android 매니페스트에 uses-feature·sharedUserId");
const plist = read("ios/App/App/Info.plist");
const usage = [...plist.matchAll(/<key>(NS\w*UsageDescription)<\/key>/g)];
if (usage.length) fail(`iOS 권한 문구: ${usage.map((m) => m[1]).join(", ")}`);
for (const key of ["NSAppTransportSecurity", "UIBackgroundModes"])
  if (plist.includes(`<key>${key}</key>`)) fail(`iOS Info.plist에 ${key}`);
const deps = Object.keys(JSON.parse(read("package.json")).dependencies);
const extra = deps.filter((d) => !d.startsWith("@capacitor/"));
if (extra.length) fail(`Capacitor 밖 의존성(SDK 수집 항목 재검토): ${extra}`);

// --- 두 플랫폼 일치 ---
process.env.PROBIOFIT_PLATFORM = "android";
const cap = require("./capacitor.config.js");
const gradle = read("android/app/build.gradle");
const strings = read("android/app/src/main/res/values/strings.xml");
const pbx = read("ios/App/App.xcodeproj/project.pbxproj");
const ids = {
  capacitor: cap.appId,
  "Android applicationId": one(
    gradle,
    /applicationId "([^"]+)"/g,
    "applicationId",
  ),
  "Android namespace": one(gradle, /namespace = "([^"]+)"/g, "namespace"),
  "Android package_name": one(
    strings,
    /"package_name">([^<]+)</g,
    "package_name",
  ),
  "iOS bundle id": one(
    pbx,
    /PRODUCT_BUNDLE_IDENTIFIER = ([^;]+);/g,
    "bundle id",
  ),
};
if (new Set(Object.values(ids)).size !== 1)
  fail(`앱 ID 불일치: ${JSON.stringify(ids)}`);
const names = [
  cap.appName,
  one(strings, /"app_name">([^<]+)</g, "app_name"),
  one(strings, /"title_activity_main">([^<]+)</g, "title_activity_main"),
  one(plist, /CFBundleDisplayName<\/key>\s*<string>([^<]+)</g, "표시 이름"),
];
if (new Set(names).size !== 1) fail(`앱 이름 불일치: ${names}`);
const version = {
  android: one(gradle, /versionName "([^"]+)"/g, "versionName"),
  ios: one(pbx, /MARKETING_VERSION = ([^;]+);/g, "MARKETING_VERSION"),
};
if (version.android !== version.ios)
  fail(`버전 불일치: ${JSON.stringify(version)}`);
const build = {
  android: one(gradle, /versionCode (\d+)/g, "versionCode"),
  ios: one(pbx, /CURRENT_PROJECT_VERSION = (\d+);/g, "CURRENT_PROJECT_VERSION"),
};

// --- 제출 전 사람 몫 ---
if (ids.capacitor.startsWith("dev.probiofit"))
  pending.push(
    `앱 ID ${ids.capacitor}는 개발용 표기: 스토어 등록 ID로 확정(등록 뒤 변경 불가)`,
  );
const sha = (buf) => createHash("sha256").update(buf).digest("hex");
const walk = (dir) =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)],
  );
// tar.gz 안 파일 경로 → sha256(ustar·pax 경로만 다룸, 시스템 tar 없이)
function tarHashes(file) {
  const buf = gunzipSync(readFileSync(file));
  const out = new Map();
  const str = (o, n) => buf.toString("utf8", o, o + n).replace(/\0.*$/s, "");
  let paxPath = null;
  for (let o = 0; o + 512 <= buf.length && buf[o]; ) {
    const size = Number.parseInt(str(o + 124, 12).trim() || "0", 8);
    const type = String.fromCharCode(buf[o + 156]);
    const prefix = str(o + 345, 155);
    const name = paxPath ?? (prefix ? `${prefix}/` : "") + str(o, 100);
    const body = buf.subarray(o + 512, o + 512 + size);
    paxPath = null;
    if (type === "x")
      paxPath = /\d+ path=([^\n]+)\n/.exec(body.toString())?.[1] ?? null;
    else if (type === "0" || type === "\0")
      out.set(name.replace(/^(\.\/)?/, ""), sha(body));
    o += 512 + Math.ceil(size / 512) * 512;
  }
  return out;
}
const tpl = "node_modules/@capacitor/cli/assets";
const sets = [
  [
    "android",
    "android-template.tar.gz",
    "android/app/src/main/res",
    "app/src/main/res",
  ],
  [
    "ios",
    "ios-spm-template.tar.gz",
    "ios/App/App/Assets.xcassets",
    "App/App/Assets.xcassets",
  ],
];
for (const [platform, tar, mine, theirs] of sets) {
  const base = tarHashes(join(tpl, tar));
  const images = walk(mine).filter((f) => f.endsWith(".png"));
  const same = images.filter((f) => {
    const key = `${theirs}/${relative(mine, f).replaceAll("\\", "/")}`;
    return base.get(key) === sha(readFileSync(f));
  });
  if (base.size === 0) fail(`${platform} 템플릿을 읽지 못함: ${tar}`);
  if (same.length)
    pending.push(
      `${platform} 아이콘·스플래시 ${same.length}/${images.length}개가 Capacitor 기본 이미지 그대로`,
    );
}
if (!/signingConfigs?\s*[{.]/.test(gradle))
  pending.push(
    "Android 릴리스 서명 미설정: 업로드 키 생성·Play 앱 서명(키는 저장소 밖)",
  );
if (!/DEVELOPMENT_TEAM = \w+;/.test(pbx))
  pending.push(
    "iOS DEVELOPMENT_TEAM 미설정: Xcode에서 계정 팀 지정 후 Archive",
  );

console.log(
  `앱 ID ${ids.capacitor} · 이름 ${names[0]} · 버전 ${version.android}`,
);
console.log(
  `빌드 번호 Android ${build.android} · iOS ${build.ios}(업로드마다 올림)`,
);
console.log(`권한 Android ${perms.join(", ")} · iOS 권한 문구 0`);
for (const p of pending) console.log(`[제출 전] ${p}`);
for (const f of failures) console.error(`[실패] ${f}`);
if (failures.length || (release && pending.length)) process.exit(1);
console.log(pending.length ? "통과(제출 전 항목 남음)" : "통과");
