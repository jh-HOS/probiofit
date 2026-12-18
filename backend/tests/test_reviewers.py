"""E3 REVIEWERS.yml 형식·경로 규칙·평가."""

from __future__ import annotations

from pathlib import Path

import pytest
from probiofit_backend import reviewers as rv

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("glob", "path", "hit"),
    [
        ("**", "a/b/c.txt", True),
        ("kb/lint/**", "kb/lint/rules.json", True),
        ("kb/lint/**", "kb/lintx/rules.json", False),
        ("web/**", "web", False),
        ("**/x.py", "x.py", True),
        ("**/x.py", "a/b/x.py", True),
        ("backend/src/*/publish_*.py", "backend/src/p/publish_job.py", True),
        ("backend/src/*/publish_*.py", "backend/src/p/q/publish_job.py", False),
        ("REVIEWERS.yml", "REVIEWERS.yml", True),
        ("REVIEWERS.yml", "REVIEWERSxyml", False),
        ("web/**", "Web/scripts/build-channels.mjs", True),
        ("*/package.json", "web/package.json", True),
    ],
)
def test_glob(glob, path, hit):
    assert bool(rv.glob_to_regex(glob).match(path)) is hit


OK_RULE = "rules: [{kind: a, paths: ['**'], require: [{any_of: [R1]}]}]"
BAD = [
    "version: 2\npeople: {R1: []}\n" + OK_RULE,
    "version: 1\npeople: {R1: ['bad login']}\n" + OK_RULE,
    "version: 1\npeople: {R1: [a, A]}\n" + OK_RULE,
    "version: 1\npeople: {R1: []}\n" + OK_RULE.replace("R1]", "R9]"),
    "version: 1\npeople: {R1: []}\n" + OK_RULE.replace("'**'", "'/abs'"),
    "version: 1\npeople: {R1: []}\n" + OK_RULE.replace("[{any_of: [R1]}]", "[]"),
    "version: 1\npeople: {R1: []}\n" + OK_RULE.replace("]}]}]", "]}], x: 1}]"),
    "version: 1\npeople: {R1: []}\nrules: []",
    "version: 1\npeople: {R1: []}\n",
    ": : :",
]


@pytest.mark.parametrize("text", BAD)
def test_parse_rejects(text):
    with pytest.raises(rv.ReviewersError):
        rv.parse(text)


def test_repo_file_parses_and_only_roster_approves():
    cfg = rv.parse((ROOT / "REVIEWERS.yml").read_text(encoding="utf-8"))
    assert [r.kind for r in cfg.rules] == ["publish_config", "evidence", "app_code", "other"]
    assert rv.rule_for(cfg, "REVIEWERS.yml").kind == "publish_config"
    assert rv.rule_for(cfg, "kb/published/kb.json").kind == "evidence"
    assert rv.rule_for(cfg, "web/scripts/build-channels.mjs").kind == "publish_config"
    assert rv.rule_for(cfg, "web/src/app/page.tsx").kind == "app_code"
    assert rv.rule_for(cfg, "backend/src/probiofit_backend/publish_job.py").kind == (
        "publish_config"
    )
    assert rv.rule_for(cfg, "docs/x.md").kind == "other"
    # OQ-38(12-15, 1인 운영): 명단 밖 사람의 승인으로는 통과하지 못한다
    assert any("유효한 승인 부족" in f for f in rv.evaluate(cfg, ["docs/x.md"], {"someone"}))


def test_unmatched_path_and_empty_files_block():
    cfg = rv.parse(
        "version: 1\npeople: {R1: [a]}\n"
        "rules: [{kind: k, paths: ['web/**'], require: [{any_of: [R1]}]}]"
    )
    assert rv.evaluate(cfg, ["web/x"], {"a"}) == []
    assert any("맞는 규칙이 없는" in f for f in rv.evaluate(cfg, ["docs/x"], {"a"}))
    assert rv.evaluate(cfg, [], {"a"})


def test_same_person_cannot_fill_two_groups():
    cfg = rv.parse(
        "version: 1\npeople: {R3: [x], coordinator: [x, y]}\n"
        "rules: [{kind: k, paths: ['**'], require: [{any_of: [R3]}, {any_of: [coordinator]}]}]"
    )
    assert rv.evaluate(cfg, ["f"], {"x"})
    assert rv.evaluate(cfg, ["f"], {"x", "y"}) == []
