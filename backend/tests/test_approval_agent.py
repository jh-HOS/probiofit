"""E3 에이전트 검토(OQ-38): 최종 커밋의 `/agent-review APPROVE` 리포트만 승인으로 본다."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from probiofit_backend import reviewers

# --import-mode=importlib라 옆 테스트 모듈을 경로로 불러 가짜 gh 응답 도우미를 공유한다
_path = Path(__file__).with_name("test_approval_check.py")
_spec = importlib.util.spec_from_file_location("e3_base", _path)
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)
CFG, OLD, joined, review, run, world = (
    _base.CFG,
    _base.OLD,
    _base.joined,
    _base.review,
    _base.run,
    _base.world,
)

AGENT = CFG.replace("version: 1\n", "version: 1\nagent_review: true\n").replace("[pm]", "[me]")
REPORT = "/agent-review APPROVE\n규칙: app_code\n확인: 변경 1파일, 문제 없음"


def note(login: str, body: str, commit: str | None = None) -> dict:
    rv = review(login, "COMMENTED", **({"commit": commit} if commit else {}))
    rv["body"] = body
    return rv


def test_agent_report_on_own_pr_passes():
    res = run(world(author="me", reviews=[note("me", REPORT)]), cfg=AGENT)
    assert res.failures == [] and res.approvers == ["me"]


def test_agent_report_must_be_marked_full_and_on_final_commit():
    bad = (
        note("me", "LGTM"),  # 표시 없음
        note("me", "요약\n/agent-review APPROVE"),  # 첫 줄 아님
        note("me", "/agent-review APPROVE"),  # 리포트 본문 없음
        note("me", "/agent-review REJECT\n문제 있음"),  # 거절
        note("me", REPORT, OLD),  # 이전 커밋
    )
    for rv in bad:
        res = run(world(author="me", reviews=[rv]), cfg=AGENT)
        assert res.failures and "유효한 승인 부족" in joined(res), rv


def test_later_reject_revokes_approval():
    reject = note("me", "/agent-review REJECT\n안전 규칙 회귀")
    res = run(world(author="me", reviews=[note("me", REPORT), reject]), cfg=AGENT)
    assert res.failures and "유효한 승인 부족" in joined(res)
    plain = note("me", "추가 메모")  # 표시 없는 코멘트는 결정이 아니라 승인을 지우지 않음
    assert run(world(author="me", reviews=[note("me", REPORT), plain]), cfg=AGENT).failures == []


def test_mode_off_ignores_report_and_self():
    res = run(world(author="pm", reviews=[note("pm", REPORT)]))
    assert res.failures and "유효한 승인 부족" in joined(res)


def test_account_not_in_roster_rejected():
    res = run(world(author="x", reviews=[note("x", REPORT)]), cfg=AGENT)
    assert res.failures and "유효한 승인 부족" in joined(res)


def test_flag_type_checked():
    bad = CFG.replace("version: 1\n", "version: 1\nagent_review: yes please\n")
    try:
        reviewers.parse(bad)
    except reviewers.ReviewersError as e:
        assert "agent_review" in str(e)
    else:
        raise AssertionError("agent_review 형식 오류를 통과시킴")


def test_repo_roster_uses_agent_review_for_all_rules():
    text = (Path(__file__).resolve().parents[2] / "REVIEWERS.yml").read_text("utf-8")
    cfg = reviewers.parse(text)
    assert cfg.agent_review
    files = ["kb/published/kb.json", "web/public/status.json", "web/src/app/page.tsx", "docs/x.md"]
    assert reviewers.evaluate(cfg, files, {"jh-hos"}) == []
    assert reviewers.evaluate(cfg, files, {"someone"})
