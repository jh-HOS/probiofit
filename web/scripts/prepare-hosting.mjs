// 사용법: node web/scripts/prepare-hosting.mjs [정적 웹 산출물 폴더]
// 산출물을 .vercel-stage/에 복사하고 보안 헤더를 담은 vercel.json을 붙인다(OQ-17, Vercel Hobby).
// 배포: vercel deploy .vercel-stage --project probiofit --yes [--prod]
import assert from "node:assert/strict";
import {
  cpSync,
  existsSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { isAbsolute, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { cspPolicy, folderHashes } from "./csp.mjs";

const root = fileURLToPath(new URL("../../", import.meta.url));
const out = resolve(root, process.argv[2] ?? "web/out");
const publicDir = relative(root, out);
assert.ok(
  publicDir && !isAbsolute(publicDir) && publicDir.split(sep)[0] !== "..",
  "저장소 안의 정적 웹 산출물 폴더를 지정하세요",
);
for (const name of ["index.html", "404.html", "kb.json", "status.json"])
  readFileSync(join(out, name));

// Next 정적 export의 스크립트 본문은 빌드에 따라 바뀐다. 정책은 앱 meta CSP(H2)와 같은 곳에서 만든다.
// 채널 산출물이면 meta CSP와 같은 상태 출처(manifest status_url), 아니면 env(H4).
const manifest = join(out, "build-manifest.json");
// H4 이전 manifest(키 없음)는 상태 출처 없음으로 본다(그 번들의 meta CSP와 같게).
const statusUrl = existsSync(manifest)
  ? (JSON.parse(readFileSync(manifest, "utf8")).status_url ?? null)
  : undefined;
const csp = cspPolicy(folderHashes(out), {
  frameAncestors: true,
  ...(statusUrl !== undefined && {
    status: statusUrl && new URL(statusUrl).origin,
  }),
});

const stage = join(root, ".vercel-stage");
rmSync(stage, { recursive: true, force: true });
cpSync(out, stage, { recursive: true });
writeFileSync(
  join(stage, "vercel.json"),
  `${JSON.stringify(
    {
      cleanUrls: true,
      headers: [
        {
          source: "/(.*)",
          headers: [
            { key: "Content-Security-Policy", value: csp },
            { key: "X-Content-Type-Options", value: "nosniff" },
            { key: "X-Frame-Options", value: "DENY" },
            { key: "Referrer-Policy", value: "no-referrer" },
          ],
        },
        {
          // 앱(capacitor://localhost·https://localhost)이 시작할 때 읽는다(H4). 공개 파일·자격 증명 없음.
          // 캐시 1분 이하(E4): 긴급 중지가 새 세션에 늦게 닿지 않게 한다.
          source: "/status.json",
          headers: [
            { key: "Access-Control-Allow-Origin", value: "*" },
            { key: "Cache-Control", value: "public, max-age=60" },
          ],
        },
      ],
    },
    null,
    2,
  )}\n`,
);
