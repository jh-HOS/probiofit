// 검수·배포 화면(D3, 부록 C.2·AR-S3)의 순수 로직. 경로는 backend drafts.py와 맞춘다.
// 대시보드는 승인 요청(draft → in_review)과 검수 기록까지만 저장한다. 승인은 PR 리뷰,
// 발행은 승인된 PR 머지 후 발행 잡(E1)·승인 확인(E3)이 한다. 그래서 여기서는 PR 링크만 만든다.

import type { Row } from "./resources";

export const REPO_URL =
  process.env.NEXT_PUBLIC_REPO_URL ??
  "https://github.com/jh-HOS/sesac-miniproject_search";
export const PR_BASE = process.env.NEXT_PUBLIC_PR_BASE ?? "main";
export const PR_TITLE_PREFIX = "[KB 초안]";
/** PR에 함께 커밋할 변경 묶음 위치. 발행 잡(E1)이 이 묶음을 읽어 kb.json에 반영한다. */
export const CHANGES_DIR = "kb/changes";

// drafts.py TRANSITIONS와 같다. 서버가 최종 기준이고, 화면은 누를 수 있는 버튼만 고른다.
const TRANSITIONS: readonly (readonly [string, string, "author" | "other"])[] =
  [
    ["draft", "in_review", "author"],
    ["draft", "withdrawn", "author"],
    ["in_review", "reviewed", "other"],
    ["in_review", "changes_requested", "other"],
    ["in_review", "withdrawn", "author"],
    ["changes_requested", "in_review", "author"],
    ["changes_requested", "withdrawn", "author"],
  ];

export const TRANSITION_LABEL: Record<string, string> = {
  in_review: "승인 요청",
  reviewed: "검수 완료",
  changes_requested: "수정 요청",
  withdrawn: "철회",
};

/** 행위자가 이 초안에 할 수 있는 다음 상태들. 작성자 ≠ 검수자 규칙을 화면에서도 지킨다. */
export function allowedTransitions(draft: Row, actor: string): string[] {
  const who = actor.trim();
  if (!who) return [];
  const isAuthor = draft.author === who;
  return TRANSITIONS.filter(
    ([from, , cond]) =>
      draft.status === from && (cond === "author") === isAuthor,
  ).map(([, to]) => to);
}

export function transitionRequest(
  draftId: unknown,
  to: string,
  actor: string,
  note?: string,
) {
  return {
    method: "POST" as const,
    path: `/drafts/${String(draftId)}/transitions`,
    body: { to, actor: actor.trim(), note: note?.trim() || undefined },
  };
}

const ACTIVE = new Set(["draft", "in_review", "changes_requested"]);

/** 진행 중(승인 요청·검수 대기), PR로 옮길 검수 완료, 끝난 초안(발행 이력)으로 나눈다. */
export function splitDrafts(drafts: readonly Row[]) {
  return {
    active: drafts.filter((d) => ACTIVE.has(String(d.status))),
    reviewed: drafts.filter((d) => d.status === "reviewed"),
    closed: drafts.filter((d) => !ACTIVE.has(String(d.status))),
  };
}

export interface PrPlan {
  branch: string;
  title: string;
  body: string;
  url: string;
  changesPath: string;
  changes: string; // 변경 묶음 JSON(커밋할 파일 내용)
  commands: string[];
}

/**
 * 검수 완료 초안 묶음 → PR 생성 안내. GitHub compare 페이지의 quick_pull 쿼리로 제목·본문을 채운다
 * (API·토큰 없음). 검수 완료가 아니거나 같은 대상이 두 번 들어 있으면 거절한다.
 */
export function prPlan(
  drafts: readonly Row[],
  repo = REPO_URL,
  base = PR_BASE,
): PrPlan {
  if (drafts.length === 0) throw new Error("PR로 옮길 초안을 고르세요");
  const notReviewed = drafts.filter((d) => d.status !== "reviewed");
  if (notReviewed.length > 0) {
    throw new Error(
      `검수 완료(reviewed)가 아닌 초안: ${notReviewed.map((d) => `#${String(d.id)}`).join(", ")}`,
    );
  }
  const keys = drafts.map(
    (d) => `${String(d.section)}:${String(d.entity_key)}`,
  );
  const dup = keys.find((k, i) => keys.indexOf(k) !== i);
  if (dup) throw new Error(`같은 대상의 초안이 둘 이상입니다: ${dup}`);

  const sorted = [...drafts].sort((a, b) => Number(a.id) - Number(b.id));
  const ids = sorted.map((d) => Number(d.id));
  const slug = `drafts-${ids.join("-")}`;
  const branch = `kb/${slug}`;
  const changesPath = `${CHANGES_DIR}/${slug}.json`;
  const first = sorted[0] as Row; // 위에서 빈 배열을 거절했다
  const more = sorted.length > 1 ? ` 외 ${sorted.length - 1}건` : "";
  const title = `${PR_TITLE_PREFIX} #${ids[0]} ${String(first.section)}:${String(first.entity_key)}${more}`;
  const rows = sorted.map(
    (d) =>
      `| #${String(d.id)} | ${String(d.section)} | ${String(d.entity_key)} | ${String(d.action)} | ${String(d.author)} | ${String(d.reviewer ?? "")} |`,
  );
  const body = [
    `대시보드에서 검수 완료된 초안을 옮긴 PR입니다. 변경 묶음: \`${changesPath}\``,
    "",
    "| 초안 | 섹션 | 대상 | 동작 | 작성자 | 대시보드 검수자 |",
    "|---|---|---|---|---|---|",
    ...rows,
    "",
    "- 승인: 작성자가 아닌 `REVIEWERS.yml` 지정 검수자의 APPROVED 리뷰(AR-S3).",
    "- 승인 뒤 커밋이 추가되면 재승인 전까지 발행하지 않습니다.",
  ].join("\n");
  const changes = `${JSON.stringify(
    sorted.map((d) => ({
      draft_id: Number(d.id),
      section: d.section,
      entity_key: d.entity_key,
      action: d.action,
      payload: d.payload ?? null,
      author: d.author,
      reviewer: d.reviewer ?? null,
    })),
    null,
    2,
  )}\n`;
  const q = new URLSearchParams({ quick_pull: "1", title, body });
  const url = `${repo}/compare/${encodeURI(base)}...${encodeURI(branch)}?${q}`; // 브랜치의 / 는 그대로
  const commands = [
    "git fetch origin",
    `git switch -c ${branch} origin/${base}`,
    `# 아래 변경 묶음을 ${changesPath}에 저장`,
    `git add ${changesPath}`,
    `git commit -m ${shellQuote(title)}`,
    `git push -u origin ${branch}`,
  ];
  return { branch, title, body, url, changesPath, changes, commands };
}

/** 발행 이력: 이 화면이 만든 PR 중 머지된 것(GitHub 검색, 로그인 없이 공개 저장소면 조회 가능). */
export function mergedPrsUrl(repo = REPO_URL): string {
  const q = `is:pr is:merged in:title "${PR_TITLE_PREFIX}"`;
  return `${repo}/pulls?${new URLSearchParams({ q })}`;
}

/** 복사해 붙일 셸 명령용 작은따옴표 인용(entity_key에 " $ ` 가 있어도 실행되지 않게). */
export function shellQuote(s: string): string {
  return `'${s.replaceAll("'", `'\\''`)}'`;
}
