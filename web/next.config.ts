import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import type { NextConfig } from "next";

// 정적 export 전용(PRD §8). API Routes·Server Actions·middleware·headers는 쓰지 않는다.
// 보안 헤더는 호스팅 설정에서 건다(G11, C-11).
function buildId(): string {
  const kbPath = fileURLToPath(new URL("./public/kb.json", import.meta.url));
  let kb: Buffer;
  try {
    kb = readFileSync(kbPath);
  } catch {
    throw new Error(
      "public/kb.json 없음: prepare-kb를 먼저 실행(npm run build)",
    );
  }
  const git = (args: string[]) =>
    spawnSync("git", args, {
      cwd: fileURLToPath(new URL("..", import.meta.url)),
      encoding: "utf8",
    }).stdout ?? "";
  return createHash("sha256")
    .update(kb)
    .update(
      `\0${process.env.FEATURE_PRODUCT_MATCH ?? ""}\0${process.env.PROBIOFIT_CONTACT_EMAIL ?? ""}\0${process.env.PROBIOFIT_STATUS_URL ?? ""}`,
    )
    .update(
      `\0${git(["rev-parse", "HEAD"])}\0${git(["status", "--porcelain", "--", "."])}`,
    )
    .digest("hex")
    .slice(0, 16);
}

const nextConfig: NextConfig = {
  output: "export",
  poweredByHeader: false,
  reactStrictMode: true,
  // 같은 입력이면 같은 번들(복원 리허설 E6): 기본 빌드 ID는 매번 무작위. KB·제품 플래그·문의 이메일·상태 URL·소스 상태(HEAD + 작업 트리)를 해시해 고정한다.
  generateBuildId: buildId,
  transpilePackages: ["@probiofit/engine"], // 엔진은 TS 소스 그대로 쓰는 워크스페이스 패키지
};

export default nextConfig;
