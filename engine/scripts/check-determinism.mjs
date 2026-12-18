// 엔진 소스에 결정성을 깨는 API가 없는지 검사(PRD §5.3 A-M4: Date·난수·로캘 의존 API 금지).
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const src = fileURLToPath(new URL("../src", import.meta.url));
const BANNED =
  /\bDate\b|Math\.random|crypto\.getRandomValues|randomUUID|localeCompare|\bIntl\b|toLocale\w*/;
const bad = [];
for (const f of readdirSync(src).filter((n) => n.endsWith(".ts"))) {
  readFileSync(join(src, f), "utf8")
    .split("\n")
    .forEach((line, i) => {
      // 주석의 언급은 허용(// 줄 주석, /** */ 블록 주석 줄)
      const code = /^\s*(\/\*|\*)/.test(line)
        ? ""
        : line.replace(/\/\/.*$/, "");
      if (BANNED.test(code)) bad.push(`${f}:${i + 1}: ${line.trim()}`);
    });
}
if (bad.length) {
  console.error(`결정성 금지 API:\n${bad.join("\n")}`);
  process.exit(1);
}
console.log("check-determinism: ok");
