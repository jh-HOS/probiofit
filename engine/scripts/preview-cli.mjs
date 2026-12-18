// 백엔드(review.py)가 부르는 미리보기 브리지. stdin JSON(PreviewRequest) → stdout JSON.
// 종료 코드: 0 성공, 3 엔진 미구현(engine_not_ready), 그 밖은 오류.
// env PROBIOFIT_ENGINE_MODULE로 엔진 모듈을 바꿀 수 있다(테스트 대역용, 기본은 src/index.ts).
import { pathToFileURL } from "node:url";
import { runPreview } from "../src/preview.ts";

const modPath = process.env.PROBIOFIT_ENGINE_MODULE;
const engine = modPath
  ? await import(pathToFileURL(modPath).href)
  : await import("../src/index.ts");

let raw = "";
process.stdin.setEncoding("utf8");
for await (const chunk of process.stdin) raw += chunk;

const res = runPreview({ ...engine }, JSON.parse(raw));
process.stdout.write(JSON.stringify(res));
process.exitCode = res.ok ? 0 : 3;
