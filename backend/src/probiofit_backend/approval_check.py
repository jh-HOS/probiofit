"""발행 승인 확인(PRD §4.2 AR-S3, NFR-11, E3).

무료 gh CLI로 PR 승인을 조회한다(유료 리뷰 강제에 기대지 않음). 무료 비공개 저장소는 미승인 머지를
막지 못하므로, 기준 커밋 S(직전 발행 커밋, 첫 발행은 팀이 정한 기준)부터
발행할 커밋 C(기본 HEAD)까지 main의 first-parent 커밋 X마다 확인한다:
1. X를 머지 결과로 만든 main 머지 PR 정확히 1개(merge_commit_sha = X). 여러 커밋 rebase 머지는 차단
2. X의 트리 = PR 최종 커밋(head)의 트리(승인한 내용 = 머지된 내용)
3. PR 파일·커밋 목록을 끝까지 받았다(개수 = changed_files·commits), 커밋 작성자를 모두 안다
4. 승인 = 사용자별 마지막 결정 리뷰(APPROVED/CHANGES_REQUESTED/DISMISSED)가 APPROVED이고
   commit_id = 최종 커밋, 승인자 ∉ PR 작성자·PR 커밋 작성자·committer
5. X^1(이미 확인된 앞 커밋)의 REVIEWERS.yml 규칙(reviewers.evaluate)을 그 승인자로 만족
에이전트 검토(REVIEWERS.yml `agent_review: true`, OQ-38 12-15 결정): 사람 검수자 대신 에이전트 검토
리포트를 승인 기록으로 쓴다. 최종 커밋에 남긴 코멘트 리뷰(COMMENTED) 본문 첫 줄이
`/agent-review APPROVE`이고 그 아래 리포트 본문이 있으면 승인으로 보고, 작성자 제외는 하지 않는다
(게시 계정 = PR 작성자). 명단(게시 계정)·최종 커밋·트리 검사는 그대로다(사람 확인은 없음).
조회 실패·형식 이상은 모두 차단. 남은 위험: 게이트 코드도 C 안에 있어 실행자가 건너뛰면 못 막는다.
사용법: python -m probiofit_backend.approval_check --since S [--commit C]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from probiofit_backend import reviewers

ROOT = Path(__file__).resolve().parents[3]
SHA = re.compile(r"^[0-9a-f]{40}$")
REPO = "repos/jh-HOS/sesac-miniproject_search"  # 고정(gh 기본 저장소·포크로 바뀌지 않게)
MAIN = "main"
DECISIVE = {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
AGENT_APPROVE = "/agent-review APPROVE"  # 에이전트 검토 리포트 승인 표시(코멘트 리뷰 첫 줄)
BOT_COMMITTERS = {"web-flow"}  # GitHub 웹 편집·머지의 committer

Api = Callable[[str, bool], Any]  # (경로, 페이지 전부) → JSON
Git = Callable[[list[str]], str]  # git 인자 → stdout


class ApprovalError(RuntimeError):
    """조회 실패·형식 이상(발행 차단)."""


@dataclass
class Result:
    pr: int | None = None
    approvers: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def gh_api(path: str, paginate: bool) -> Any:
    args = ["gh", "api", "-H", "Accept: application/vnd.github+json", path]
    if paginate:
        args += ["--paginate", "--slurp"]
    try:
        r = subprocess.run(
            args, cwd=ROOT, capture_output=True, encoding="utf-8", timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ApprovalError(f"gh 실행 실패: {e}") from None
    if r.returncode != 0:
        raise ApprovalError(f"gh 조회 실패({path}): {(r.stderr or '').strip()[:300]}")
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError as e:
        raise ApprovalError(f"gh 응답 JSON 오류({path}): {e}") from None
    if paginate:  # --slurp: 페이지 배열의 배열
        if not isinstance(data, list) or not all(isinstance(p, list) for p in data):
            raise ApprovalError(f"gh 페이지 응답 형식 오류({path})")
        return [x for page in data for x in page]
    return data


def git_run(args: list[str]) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, encoding="utf-8", check=False)
    if r.returncode != 0:
        raise ApprovalError(f"git {' '.join(args)} 실패: {(r.stderr or '').strip()[:300]}")
    return r.stdout


def _get(obj: Any, *keys: str) -> Any:
    for k in keys:
        if not isinstance(obj, dict) or k not in obj:
            raise ApprovalError(f"gh 응답에 {'.'.join(keys)} 없음")
        obj = obj[k]
    return obj


def _login(user: Any) -> str | None:
    return user["login"].lower() if isinstance(user, dict) and user.get("login") else None


def find_pr(api: Api, commit: str) -> int:
    pulls = api(f"{REPO}/commits/{commit}/pulls", True)
    hits = [
        p
        for p in pulls
        if isinstance(p, dict)
        and p.get("merged_at")
        and p.get("merge_commit_sha") == commit
        and isinstance(p.get("base"), dict)
        and p["base"].get("ref") == MAIN
    ]
    if len(hits) != 1:
        raise ApprovalError(
            f"커밋 {commit[:12]}를 만든 {MAIN} 머지 PR이 {len(hits)}개(정확히 1개여야 함):"
            f" {MAIN}에는 PR 머지(merge·squash)로만 넣는다"
        )
    return int(_get(hits[0], "number"))


def pr_authors(commits: list, author: str) -> set[str]:
    """PR 작성자 + 커밋 작성자·committer. 계정을 모르는 작성자가 있으면 차단(자기 승인 우회)."""
    out = {author}
    for c in commits:
        a = _login(_get(c, "author"))
        if a is None:
            sha = str(c.get("sha", "?"))[:12]
            raise ApprovalError(f"GitHub 계정을 모르는 커밋 작성자: {sha}(이메일 연결 필요)")
        out.add(a)
        if (m := _login(c.get("committer"))) and m not in BOT_COMMITTERS:
            out.add(m)
    return out


def _agent_marked(rv: dict) -> bool:
    """에이전트 결정(첫 줄 `/agent-review …` 코멘트 리뷰). 뒤의 REJECT가 앞 승인을 덮는다."""
    body = rv.get("body")
    first = body.strip().splitlines()[0].strip() if isinstance(body, str) and body.strip() else ""
    return rv.get("state") == "COMMENTED" and first.split(" ")[0] == AGENT_APPROVE.split(" ")[0]


def _agent_approve(rv: dict) -> bool:
    """첫 줄이 승인 표시이고 그 아래 리포트 본문(빈 줄 아닌 줄)이 있는 코멘트 리뷰."""
    body = rv.get("body")
    lines = [x.strip() for x in body.strip().splitlines()] if isinstance(body, str) else []
    return (
        rv.get("state") == "COMMENTED"
        and len([x for x in lines if x]) >= 2
        and lines[0] == AGENT_APPROVE
    )


def valid_approvers(
    reviews: list, head: str, authors: set[str], res: Result, *, agent: bool = False
) -> set[str]:
    latest: dict[str, dict] = {}
    for rv in reviews:  # API는 시간순
        login = _login(rv.get("user") if isinstance(rv, dict) else None)
        if login and (rv.get("state") in DECISIVE or (agent and _agent_marked(rv))):
            latest[login] = rv
    ok: set[str] = set()
    for login, rv in sorted(latest.items()):
        if rv["state"] != "APPROVED" and not (agent and _agent_approve(rv)):
            continue
        if login in authors and not agent:
            res.notes.append(f"자기 승인 무효(작성자): {login}")
        elif rv.get("commit_id") != head:
            res.notes.append(
                f"최종 커밋 이전 승인 무효(승인 후 커밋, 재승인 필요): {login}"
                f" @ {str(rv.get('commit_id'))[:12]}"
            )
        else:
            ok.add(login)
    return ok


def check(commit: str, *, api: Api = gh_api, git: Git = git_run) -> Result:
    """main의 first-parent 커밋 하나(PR 머지 결과)를 확인한다."""
    res = Result()
    try:
        if not SHA.match(commit):
            raise ApprovalError(f"커밋은 40자리 소문자 sha: {commit!r}")
        res.pr = n = find_pr(api, commit)
        pr = api(f"{REPO}/pulls/{n}", False)
        head = _get(pr, "head", "sha")
        author = _login(_get(pr, "user"))
        if not (isinstance(head, str) and SHA.match(head)):
            raise ApprovalError(f"PR #{n} head sha 형식 오류")
        if author is None:
            raise ApprovalError(f"PR #{n} 작성자를 알 수 없음")
        head_tree = _get(api(f"{REPO}/git/commits/{head}", False), "tree", "sha")
        src_tree = git(["rev-parse", f"{commit}^{{tree}}"]).strip()
        if head_tree != src_tree:
            res.failures.append(
                f"커밋 {commit[:12]}의 트리 ≠ PR #{n} 최종 커밋 {head[:12]}의 트리"
                "(승인 내용과 다름: base를 최신으로 맞춘 뒤 재승인)"
            )
        files = api(f"{REPO}/pulls/{n}/files", True)
        if len(files) != _get(pr, "changed_files"):
            raise ApprovalError(f"PR #{n} 파일 목록 {len(files)}개 ≠ changed_files(잘림)")
        paths = {_get(f, "filename") for f in files}
        paths |= {f["previous_filename"] for f in files if f.get("previous_filename")}
        commits = api(f"{REPO}/pulls/{n}/commits", True)
        if len(commits) != _get(pr, "commits"):
            raise ApprovalError(f"PR #{n} 커밋 목록 {len(commits)}개 ≠ commits(잘림)")
        authors = pr_authors(commits, author)
        # 머지 직전 main(이미 확인된 커밋)의 규칙: 이 PR이 바꾼 명단으로 자기를 승인하지 못하게
        cfg = reviewers.parse(git(["show", f"{commit}^1:REVIEWERS.yml"]))
        reviews = api(f"{REPO}/pulls/{n}/reviews", True)
        approvers = valid_approvers(reviews, head, authors, res, agent=cfg.agent_review)
        res.approvers = sorted(approvers)
        res.failures += reviewers.evaluate(cfg, sorted(paths), approvers)
    except (ApprovalError, reviewers.ReviewersError) as e:
        res.failures.append(str(e))
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        res.failures.append(f"gh 응답 형식 오류: {type(e).__name__}: {e}")
    return res


def chain(since: str, commit: str, git: Git = git_run) -> list[str]:
    """since(제외)부터 commit까지 first-parent 커밋, 오래된 것부터. since는 commit의 진짜 조상."""
    for sha in (since, commit):
        if not SHA.match(sha):
            raise ApprovalError(f"커밋은 40자리 소문자 sha: {sha!r}")
    git(["merge-base", "--is-ancestor", since, commit])  # 아니면 종료 1 → ApprovalError
    out = git(["rev-list", "--first-parent", "--reverse", f"{since}..{commit}"]).split()
    if not out:
        raise ApprovalError(f"기준 커밋 {since[:12]} 이후 새 커밋 없음(같은 커밋 재발행 불가)")
    # 첫 커밋의 first parent = since여야 끊김 없이 순회(PR 브랜치 sha를 넣는 실수 차단)
    if out[-1] != commit or git(["rev-parse", f"{out[0]}^1"]).strip() != since:
        raise ApprovalError(f"기준 커밋 {since[:12]}이 {commit[:12]}의 first-parent 줄에 없음")
    return out


def check_range(since: str, commit: str, *, api: Api = gh_api, git: Git = git_run) -> list[str]:
    """반환: 실패 줄(빈 목록 = 통과). 통과한 PR은 요약 줄을 stdout에 쓴다."""
    try:
        commits = chain(since, commit, git)
    except ApprovalError as e:
        return [str(e)]
    failures: list[str] = []
    for sha in commits:
        res = check(sha, api=api, git=git)
        if res.failures:
            failures += [f"{sha[:12]} PR #{res.pr}: {x}" for x in res.failures + res.notes]
        else:
            print(f"승인 확인: {sha[:12]} = PR #{res.pr}, 승인자 {', '.join(res.approvers)}")
    return failures


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="approval_check", description=__doc__.splitlines()[0])
    ap.add_argument("--since", required=True, help="기준 커밋 sha(직전 발행 커밋, 제외)")
    ap.add_argument("--commit", help="발행할 커밋 sha(기본 HEAD)")
    args = ap.parse_args(argv)
    try:
        commit = args.commit or git_run(["rev-parse", "HEAD"]).strip()
    except ApprovalError as e:
        print(f"approval_check: {e}", file=sys.stderr)
        return 1
    failures = check_range(args.since, commit)
    if failures:
        print("approval_check: 발행 거절:", file=sys.stderr)
        for line in failures:
            print(f"  - {line}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
