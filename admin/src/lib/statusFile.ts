// 채널·기능 플래그 화면(D7, 부록 C.2·C.3, NFR-9)의 순수 로직. 경로는 backend status_edit.py와 맞춘다.
// 빌드 없이 바뀌는 것은 status.json의 halted·product_match_disabled·notice뿐이고 모두 끄기 전용이다.
// 대시보드는 파일을 쓰지 않는다: 서버 검사(POST /status-file/check)를 통과한 내용으로 PR 링크만 만들고,
// 변경은 승인된 PR 머지로만 된다(REVIEWERS.yml publish_config, E3).

import { PR_BASE, REPO_URL, shellQuote } from "./release";

export const PR_TITLE_PREFIX = "[상태 파일]";
export const FIELD_LABEL: Record<string, string> = {
  halted: "결과 중지(halted)",
  product_match_disabled: "제품 매칭 끄기(product_match_disabled)",
  notice: "공지(notice)",
};

export interface StatusForm {
  halted: boolean;
  product_match_disabled: boolean;
  notice: string;
}
export interface Change {
  field: string;
  from: unknown;
  to: unknown;
}
export interface CheckResult {
  path: string;
  content: string;
  changes: Change[];
  current_errors?: string[]; // 발행본이 깨졌으면 모든 항목이 null → …로 보인다
}
export interface BuildFlag {
  feature_product_match?: boolean | null;
  kb_version?: string | null;
  mode?: string | null;
  error?: string | null;
}
export interface StatusFileState {
  path: string;
  current: Record<string, unknown> | null;
  errors: string[];
  builds: Record<string, BuildFlag | null>;
}

/** 폼 → 제안할 status.json 객체. 빈 공지는 null. */
export function toStatus(f: StatusForm) {
  const notice = f.notice.trim();
  return {
    schema_version: "0",
    halted: f.halted,
    product_match_disabled: f.product_match_disabled,
    notice: notice === "" ? null : notice,
  };
}

/** 현재 발행본 → 폼 초기값(읽지 못했으면 정상 상태). */
export function toForm(current: Record<string, unknown> | null): StatusForm {
  return {
    halted: current?.halted === true,
    product_match_disabled: current?.product_match_disabled === true,
    notice: typeof current?.notice === "string" ? current.notice : "",
  };
}

/** 직접 편집한 JSON이 세 항목 형식을 따르면 폼 값, 아니면 null(폼과 검사 대상이 어긋나지 않게). */
export function formFromDraft(v: Record<string, unknown>): StatusForm | null {
  const ok =
    typeof v.halted === "boolean" &&
    typeof v.product_match_disabled === "boolean" &&
    (v.notice === null || typeof v.notice === "string");
  return ok ? toForm(v) : null;
}

/** 직접 편집한 JSON 문자열 파싱. 객체가 아니면 오류(검사는 서버가 한다). */
export function parseDraft(
  text: string,
): { value: Record<string, unknown> } | { error: string } {
  try {
    const v: unknown = JSON.parse(text);
    if (typeof v !== "object" || v === null || Array.isArray(v))
      return { error: "JSON 객체여야 합니다" };
    return { value: v as Record<string, unknown> };
  } catch (err) {
    return { error: `JSON 형식 오류 — ${(err as Error).message}` };
  }
}

const show = (v: unknown) => (v === null ? "null" : JSON.stringify(v));

export function changeText(c: Change): string {
  return `${c.field} ${show(c.from)} → ${show(c.to)}`;
}

/** 브랜치 이름용 UTC 시각(초까지, 예: 20261211-093045). */
export function stamp(now: Date): string {
  return now
    .toISOString()
    .slice(0, 19)
    .replaceAll("-", "")
    .replace("T", "-")
    .replaceAll(":", "");
}

export interface StatusPrPlan {
  branch: string;
  title: string;
  body: string;
  url: string;
  commands: string[];
}

/** 서버 검사를 통과한 결과 → PR 생성 안내(GitHub compare quick_pull, API·토큰 없음). */
export function statusPrPlan(
  check: CheckResult,
  now: Date,
  repo = REPO_URL,
  base = PR_BASE,
): StatusPrPlan {
  if (check.changes.length === 0)
    throw new Error("발행본과 같습니다. 바꿀 항목이 없습니다");
  const branch = `status/${stamp(now)}`;
  const title = `${PR_TITLE_PREFIX} ${check.changes.map(changeText).join(", ")}`;
  const body = [
    `대시보드에서 검사를 통과한 \`${check.path}\` 변경입니다(끄기 전용, NFR-9).`,
    "",
    ...check.changes.map((c) => `- ${changeText(c)}`),
    "",
    "- 승인: `REVIEWERS.yml` publish_config(R1 또는 R2), 작성자가 아닌 사람의 APPROVED 리뷰.",
    "- 머지 후 정적 호스팅에 배포되면 새 세션부터 적용됩니다(열린 세션은 그대로).",
  ].join("\n");
  const q = new URLSearchParams({ quick_pull: "1", title, body });
  const url = `${repo}/compare/${encodeURI(base)}...${encodeURI(branch)}?${q}`;
  const commands = [
    "git fetch origin",
    `git switch -c ${branch} origin/${base}`,
    `# 아래 내용을 ${check.path}에 저장`,
    `git add ${check.path}`,
    `git commit -m ${shellQuote(title)}`,
    `git push -u origin ${branch}`,
  ];
  return { branch, title, body, url, commands };
}
