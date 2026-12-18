// 대시보드 E2E(D9, 부록 C.3): 초안 → 검수 → 발행 요청(PR 안내) 흐름 1개를 실제 화면으로 돈다.
// 사용: node admin/scripts/e2e-flow.mjs <API 출처> <균주 id>
// API는 관리자 빌드(admin/out)를 /admin에서 서빙하는 내부 API(테스트는 backend/tests/test_admin_e2e.py가 띄움).
// 성공하면 stdout에 {draft_id, pr_url, branch, changes_path, changes} JSON 한 줄, 실패하면 종료 1.

import { launchChrome, waitFor } from "../../web/scripts/chrome.mjs";
import { checkReview } from "./review-checks.mjs";

const [origin, strainId, settingId] = process.argv.slice(2);
if (!origin || !strainId) {
  console.error("사용: node admin/scripts/e2e-flow.mjs <API 출처> <균주 id>");
  process.exit(2);
}
const AUTHOR = "e2e-author";
const REVIEWER = "e2e-reviewer";
const NEW_NAME = "E2E 표시명";

// 페이지 안에서 쓰는 도우미. 버튼은 보이는 글자로, 입력은 React가 알아채도록 네이티브 setter + input 이벤트.
const HELPERS = `
window.__e2e = {
  button(text, root = document) {
    return [...root.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
  },
  click(text) {
    const b = this.button(text);
    if (!b || b.disabled) return false;
    b.click();
    return true;
  },
  set(el, value) {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    return true;
  },
  labeled(label) {
    const l = [...document.querySelectorAll("label")].find((x) => x.textContent.trim().startsWith(label));
    return l?.querySelector("input") ?? (l?.htmlFor ? document.getElementById(l.htmlFor) : null);
  },
  row(text) {
    return [...document.querySelectorAll("tbody tr")].find((tr) => tr.textContent.includes(text));
  },
  heading(text) {
    return [...document.querySelectorAll("h2, h3, h4")].some((h) => h.textContent.includes(text));
  },
  text() { return document.querySelector("main").innerText; },
}`;

const js = JSON.stringify;
const DEADLINE_MS = 150_000; // pytest timeout(180초)보다 먼저 끝나 Chrome을 직접 닫는다
const tab = await launchChrome();
const deadline = setTimeout(async () => {
  console.error("E2E 실패: 전체 제한 시간 초과");
  await tab.close();
  process.exit(1);
}, DEADLINE_MS);
let failed = false;
try {
  const t = (expr) => tab.evaluate(`(${HELPERS}, ${expr})`);
  const until = (expr, label) =>
    waitFor(tab, `(${HELPERS}, ${expr})`, label, 20_000);
  const notice = (text) =>
    until(
      `document.querySelector(".notice")?.textContent.includes(${js(text)})`,
      `안내: ${text}`,
    );
  const must = async (expr, label) => {
    if (!(await t(expr))) throw new Error(`${label}: 대상 없음`);
  };
  const noError = async (label) => {
    const err = await t(
      `document.querySelector("main .error")?.textContent ?? ""`,
    );
    if (err) throw new Error(`${label}: 화면 오류 ${err}`);
  };

  await tab.send("Page.navigate", { url: `${origin}/admin/` });
  // Next 정적 화면은 hydration 전 클릭이 무시되므로 화면이 바뀔 때까지 클릭을 반복한다.
  if (settingId) {
    await until(
      '__e2e.click("입력·결과·안전") && __e2e.heading("안전 경고·근거")',
      "설정 화면",
    );
    await must(
      '__e2e.set(__e2e.labeled("작성자"), "e2e-author")',
      "작성자 입력",
    );
    const button = `[...document.querySelectorAll("main button")].find(b=>b.textContent.startsWith(${js(`${settingId} · `)}))`;
    await until(button, "편집 대상");
    await t(`${button}.click()`);
    await until('document.querySelector("#f-text")', "문구 편집 폼");
    if (settingId === "diagnoses") {
      await must(
        '__e2e.set(document.querySelector("#f-order"), "1")',
        "순서 변경",
      );
    } else {
      await must(
        `__e2e.set(document.querySelector("#f-text"), ${js(settingId === "HS-1" ? "" : "수정한 표시 문구")})`,
        "문구 변경",
      );
    }
  } else {
    await until(
      `__e2e.click("지식베이스") && __e2e.heading("지식베이스 · 균주")`,
      "지식베이스 화면",
    );

    // 1. 초안: 균주 검색 → 선택 → 작성자 입력 → 편집 → 저장
    await until(`__e2e.row(${js(strainId)})`, "균주 목록");
    await t(`__e2e.row(${js(strainId)}).click()`);
    await until(`__e2e.labeled("작성자")`, "균주 상세");
    await must(
      `__e2e.set(__e2e.labeled("작성자"), ${js(AUTHOR)})`,
      "작성자 입력",
    );
    await until(`__e2e.click("편집(새 초안)")`, "편집 버튼");
    await until(`document.getElementById("f-display_name")`, "편집 폼");
    await must(
      `__e2e.set(document.getElementById("f-display_name"), ${js(NEW_NAME)})`,
      "표시명 입력",
    );
    await must(
      `__e2e.set(document.getElementById("f-note"), "D9 E2E 초안")`,
      "메모 입력",
    );
  }
  await must(`__e2e.click("저장(초안)")`, "저장 버튼");
  await notice("저장됨(draft)");
  const draftId = Number(
    /초안 #(\d+) 저장됨/.exec(
      await t(`document.querySelector(".notice").textContent`),
    )[1],
  );

  // 2. 검수: 작성자가 승인 요청 → 작성자 아닌 사람이 검수 완료
  await must(`__e2e.click("검수·배포")`, "검수·배포 메뉴");
  await until(
    `__e2e.heading("1. 승인 요청·검수") && __e2e.row("${AUTHOR}")`,
    "검수·배포 화면",
  );
  const pick = async (actor) => {
    await must(
      `__e2e.set(__e2e.labeled("행위자"), ${js(actor)})`,
      "행위자 입력",
    );
    await t(`__e2e.row("${AUTHOR}").click()`);
    await until(`document.querySelector("tr.selected")`, `${actor}: 초안 선택`);
  };
  if (!settingId) await checkReview({ origin, tab, t, until, must, draftId });
  await pick(AUTHOR);
  if (await t(`Boolean(__e2e.button("검수 완료"))`))
    throw new Error("작성자에게 검수 완료 버튼이 보임(작성자 ≠ 검수자 위반)");
  await until(`__e2e.click("승인 요청")`, "승인 요청 버튼");
  await notice("→ in_review");
  await noError("승인 요청");
  await pick(REVIEWER);
  if (await t(`Boolean(__e2e.button("승인 요청"))`))
    throw new Error("검수자에게 승인 요청 버튼이 보임");
  await until(`__e2e.click("검수 완료")`, "검수 완료 버튼");
  await notice("→ reviewed");
  await noError("검수 완료");

  // 3. 발행 요청: 검수 완료 초안 선택 → PR 링크 생성
  const box = `[...document.querySelectorAll(".pick-list label")].find((l) => l.textContent.includes("#${draftId} "))?.querySelector("input")`;
  await until(box, "검수 완료 목록");
  await t(`${box}.click()`);
  await until(`__e2e.click("PR 링크 생성")`, "PR 링크 생성");
  await until(`document.querySelector("section.detail a")`, "PR 안내");
  const plan = await t(`({
    url: document.querySelector("section.detail a").href,
    pres: [...document.querySelectorAll("section.detail pre")].map((p) => p.textContent),
    smalls: [...document.querySelectorAll("section.detail p.small")].map((p) => p.textContent),
  })`);
  const branch = `kb/drafts-${draftId}`;
  if (!plan.url.includes(`...${branch}?`) || !plan.url.includes("quick_pull=1"))
    throw new Error(`PR 링크 형식 오류: ${plan.url}`);
  console.log(
    js({
      draft_id: draftId,
      pr_url: plan.url,
      branch,
      changes_path: plan.smalls.at(-1),
      changes: JSON.parse(plan.pres.at(-1)),
    }),
  );
} catch (e) {
  failed = true;
  console.error(`E2E 실패: ${e.message}`);
  try {
    console.error(
      await tab.evaluate(`document.querySelector("main")?.innerText ?? ""`),
    );
    const rows = await (await fetch(`${origin}/drafts`)).json();
    console.error(js(rows.map((r) => [r.id, r.section, r.status])));
  } catch {
    // 화면·서버 덤프 실패는 원래 오류를 가리지 않는다
  }
} finally {
  clearTimeout(deadline);
  await tab.close();
}
process.exit(failed ? 1 : 0);
