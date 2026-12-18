"""E3 발행 승인 확인: gh 응답을 가짜로 주입해 미승인·자기승인·승인 후 커밋 등을 거절하는지 본다."""

from __future__ import annotations

import copy
import subprocess

import pytest
from probiofit_backend import approval_check as ac

C = "c" * 40  # 발행할 머지 커밋
HEAD = "a" * 40  # PR 최종 커밋
OLD = "b" * 40  # 그 이전 커밋
TREE = "e" * 40
R = ac.REPO
LISTS = ("/pulls", "/files", "/commits", "/reviews")  # 페이지 전부 받아야 하는 목록

CFG = """
version: 1
people: {R1: [pm], R2: [data], R3: [cur], R4: [front], coordinator: [ext]}
rules:
  - kind: publish_config
    paths: [REVIEWERS.yml]
    require: [{any_of: [R1, R2]}]
  - kind: evidence
    paths: [kb/published/**]
    require: [{any_of: [R3]}, {any_of: [coordinator]}]
  - kind: app_code
    paths: [web/**]
    require: [{any_of: [R1, R2, R3, coordinator], exclude: [R4]}]
  - kind: other
    paths: ["**"]
    require: [{any_of: [R1, R2, R3, R4, coordinator]}]
"""


def review(login: str, state: str = "APPROVED", commit: str = HEAD) -> dict:
    return {"user": {"login": login}, "state": state, "commit_id": commit}


def world(files=("web/src/app/page.tsx",), reviews=(), author="front", commit_authors=()):
    files_json = [{"filename": f} for f in files]
    commits = [{"sha": "1" * 40, "author": {"login": a}} for a in (commit_authors or [author])]
    return {
        f"{R}/commits/{C}/pulls": [
            {
                "number": 7,
                "merged_at": "2026-12-10T00:00:00Z",
                "merge_commit_sha": C,
                "base": {"ref": "main"},
            }
        ],
        f"{R}/pulls/7": {
            "head": {"sha": HEAD},
            "user": {"login": author},
            "changed_files": len(files_json),
            "commits": len(commits),
        },
        f"{R}/git/commits/{HEAD}": {"tree": {"sha": TREE}},
        f"{R}/pulls/7/files": files_json,
        f"{R}/pulls/7/commits": commits,
        f"{R}/pulls/7/reviews": list(reviews),
    }


def run(w: dict, *, tree: str = TREE, cfg: str | None = CFG) -> ac.Result:
    def api(path: str, paginate: bool):
        is_list = path.endswith(LISTS) and not path.startswith(f"{R}/git/")
        assert paginate is is_list, path
        if path not in w:
            raise ac.ApprovalError(f"gh 조회 실패({path}): HTTP 502")
        return copy.deepcopy(w[path])

    def git(args: list[str]) -> str:
        if args == ["rev-parse", f"{C}^{{tree}}"]:
            return tree + "\n"
        if args == ["show", f"{C}^1:REVIEWERS.yml"] and cfg is not None:
            return cfg
        raise ac.ApprovalError(f"git {' '.join(args)} 실패")

    return ac.check(C, api=api, git=git)


def joined(res: ac.Result) -> str:
    return "\n".join(res.failures + res.notes)


def test_approved_passes():
    res = run(world(reviews=[review("pm")]))
    assert res.failures == [] and res.approvers == ["pm"] and res.pr == 7


def test_unapproved_rejected():
    res = run(world(reviews=[review("pm", "COMMENTED")]))
    assert res.failures and "유효한 승인 부족" in joined(res)


def test_self_approval_rejected():
    # PR 작성자 자신, 그리고 PR에 커밋을 넣은 사람의 승인도 무효
    res = run(world(author="pm", reviews=[review("pm")]))
    assert res.failures and "자기 승인 무효(작성자): pm" in joined(res)
    res = run(world(author="front", commit_authors=["front", "data"], reviews=[review("data")]))
    assert res.failures and "자기 승인 무효(작성자): data" in joined(res)


def test_commit_after_approval_rejected():
    res = run(world(reviews=[review("pm", commit=OLD)]))
    assert res.failures and "승인 후 커밋" in joined(res)
    assert run(world(reviews=[review("pm", commit=OLD), review("pm")])).failures == []


def test_later_change_request_or_dismissal_revokes():
    for state in ("CHANGES_REQUESTED", "DISMISSED"):
        assert run(world(reviews=[review("pm"), review("pm", state)])).failures


def test_r4_excluded_for_app_code():
    res = run(world(author="data", reviews=[review("front")]))
    assert res.failures and "app_code" in joined(res)


def test_evidence_needs_two_distinct_roles():
    files = ("kb/published/kb.json",)
    assert run(world(files=files, reviews=[review("cur")])).failures
    assert run(world(files=files, reviews=[review("cur"), review("ext")])).failures == []


def test_mixed_kinds_need_every_rule():
    files = ("kb/published/kb.json", "REVIEWERS.yml")
    reviews = [review("cur"), review("ext")]
    assert "publish_config" in joined(run(world(files=files, reviews=reviews)))
    assert run(world(files=files, reviews=[*reviews, review("data")])).failures == []


def test_renamed_from_path_counts():
    w = world(files=("docs/x.md",), reviews=[review("front")])
    w[f"{R}/pulls/7/files"] = [{"filename": "docs/x.md", "previous_filename": "web/x.md"}]
    assert "app_code" in joined(run(w))


def test_source_tree_must_equal_pr_head():
    res = run(world(reviews=[review("pm")]), tree="f" * 40)
    assert res.failures and "트리" in joined(res)


@pytest.mark.parametrize(
    "path",
    [
        f"{R}/commits/{C}/pulls",
        f"{R}/pulls/7",
        f"{R}/git/commits/{HEAD}",
        f"{R}/pulls/7/files",
        f"{R}/pulls/7/commits",
        f"{R}/pulls/7/reviews",
    ],
)
def test_lookup_failure_blocks(path):
    w = world(reviews=[review("pm")])
    del w[path]
    res = run(w)
    assert res.failures and "조회 실패" in joined(res)


def test_missing_reviewers_file_blocks():
    assert run(world(reviews=[review("pm")]), cfg=None).failures


def test_truncated_lists_block():
    w = world(reviews=[review("pm")])
    w[f"{R}/pulls/7"]["changed_files"] = 3001
    assert "잘림" in joined(run(w))


def test_pr_must_be_merged_into_main():
    w = world(reviews=[review("pm")])
    w[f"{R}/commits/{C}/pulls"][0]["base"]["ref"] = "dev"
    assert "main 머지 PR이 0개" in joined(run(w))
    w = world(reviews=[review("pm")])
    w[f"{R}/commits/{C}/pulls"][0]["merged_at"] = None
    assert run(w).failures


def test_empty_roster_blocks():
    empty = CFG.replace("[pm]", "[]").replace("[data]", "[]")
    res = run(world(files=("REVIEWERS.yml",), reviews=[review("pm")]), cfg=empty)
    assert res.failures and "명단이 비어" in joined(res)


def test_bad_commit_rejected():
    assert ac.check("HEAD", api=None, git=None).failures


def test_unknown_commit_author_blocks_and_committer_counts():
    w = world(reviews=[review("pm")])
    w[f"{R}/pulls/7/commits"][0]["author"] = None
    assert "계정을 모르는 커밋 작성자" in joined(run(w))
    w = world(reviews=[review("pm")])
    w[f"{R}/pulls/7/commits"][0]["committer"] = {"login": "pm"}
    assert "자기 승인 무효(작성자): pm" in joined(run(w))
    w = world(reviews=[review("pm")])
    w[f"{R}/pulls/7/commits"][0]["committer"] = {"login": "web-flow"}
    assert run(w).failures == []


def test_malformed_response_blocks_without_traceback():
    w = world(reviews=[review("pm")])
    w[f"{R}/pulls/7/files"] = ["web/x"]
    assert "gh 응답" in joined(run(w))
    w = world(reviews=[review("pm")])
    w[f"{R}/pulls/7/files"] = [{"filename": "web/x", "previous_filename": ["a"]}]
    assert "gh 응답 형식 오류" in joined(run(w))


S = "5" * 40
X = "6" * 40


def fake_git(rev_list: str, ancestor: bool = True):
    def git(args: list[str]) -> str:
        if args[0] == "merge-base":
            if not ancestor:
                raise ac.ApprovalError("git merge-base 실패")
            return ""
        if args[0] == "rev-list":
            return rev_list
        if args[0] == "rev-parse":
            return S if args[1] == rev_list.split()[0] + "^1" else X
        raise AssertionError(args)

    return git


def test_chain_walks_every_first_parent_commit(monkeypatch):
    seen = []

    def fake_check(sha, *, api, git):
        seen.append(sha)
        res = ac.Result(pr=1)
        if sha == X:  # 승인 없이 main에 들어간 앞 PR
            res.failures.append("유효한 승인 부족")
        return res

    monkeypatch.setattr(ac, "check", fake_check)
    out = ac.check_range(S, C, api=None, git=fake_git(f"{X}\n{C}\n"))
    assert seen == [X, C] and len(out) == 1 and out[0].startswith(X[:12])
    assert ac.check_range(S, C, api=None, git=fake_git(f"{C}\n")) == []


def test_chain_rejects_bad_anchor(monkeypatch):
    monkeypatch.setattr(ac, "check", lambda *a, **k: ac.Result())
    assert ac.check_range(S, C, api=None, git=fake_git("", ancestor=False))
    assert ac.check_range(S, C, api=None, git=fake_git(""))  # since == C: 확인할 커밋 없음
    assert ac.check_range(S, C, api=None, git=fake_git(f"{C}\n{X}\n"))  # C가 끝이 아님
    assert ac.check_range("HEAD~1", C, api=None, git=fake_git(f"{C}\n"))


def test_chain_on_real_git(tmp_path):
    """M1(발행) - M2 - M3 - M4(feat 머지), feat = M2 - F. since는 first-parent 줄의 커밋만."""

    def git(args: list[str]) -> str:
        r = subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=tmp_path,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        if r.returncode != 0:
            raise ac.ApprovalError(f"git {args} 실패")
        return r.stdout

    def commit(msg: str) -> str:
        git(["commit", "--allow-empty", "-q", "-m", msg])
        return git(["rev-parse", "HEAD"]).strip()

    git(["init", "-q", "-b", "main"])
    m1, m2 = commit("M1"), commit("M2")
    git(["checkout", "-q", "-b", "feat"])
    f = commit("F")
    git(["checkout", "-q", "main"])
    m3 = commit("M3")
    git(["merge", "-q", "--no-ff", "-m", "M4", "feat"])
    m4 = git(["rev-parse", "HEAD"]).strip()
    assert ac.chain(m1, m4, git) == [m2, m3, m4]
    assert ac.chain(m3, m4, git) == [m4]
    with pytest.raises(ac.ApprovalError, match="first-parent 줄"):
        ac.chain(f, m4, git)  # PR 브랜치 커밋: M2·M3를 건너뛰게 됨
    with pytest.raises(ac.ApprovalError, match="새 커밋 없음"):
        ac.chain(m4, m4, git)
    with pytest.raises(ac.ApprovalError):
        ac.chain(m4, m1, git)  # 조상 아님
