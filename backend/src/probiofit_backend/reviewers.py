"""REVIEWERS.yml 읽기·검사·규칙 평가(PRD §4.2 AR-S3, E3). gh 조회 없이 순수 함수만.

규칙: 경로는 대소문자 무시. 변경 파일마다 위에서부터 처음 맞는 규칙 하나.
규칙의 require 그룹마다 서로 다른 승인자 1명.
그룹 후보 = any_of 역할의 로그인 − exclude 역할의 로그인. 로그인은 대소문자 무시.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import yaml

LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")
KIND = re.compile(r"^[a-z][a-z0-9_]*$")


class ReviewersError(ValueError):
    """REVIEWERS.yml 형식 오류."""


@dataclass(frozen=True)
class Group:
    any_of: tuple[str, ...]
    exclude: tuple[str, ...]


@dataclass(frozen=True)
class Rule:
    kind: str
    paths: tuple[str, ...]
    patterns: tuple[re.Pattern[str], ...]
    require: tuple[Group, ...]


@dataclass(frozen=True)
class Reviewers:
    people: dict[str, frozenset[str]]  # 역할 → 소문자 로그인
    rules: tuple[Rule, ...]
    agent_review: bool = False  # OQ-38(12-15): 에이전트 검토 리포트 코멘트를 승인으로 본다


def glob_to_regex(glob: str) -> re.Pattern[str]:
    """`**`(0개 이상 경로 단계), `*`·`?`(한 단계 안)만 지원. 나머지 문자는 그대로."""
    if not glob or glob.startswith("/") or "\\" in glob:
        raise ReviewersError(f"경로 패턴은 저장소 기준 / 구분 상대 경로: {glob!r}")
    out, i = [], 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out) + r"\Z", re.IGNORECASE)  # Windows 체크아웃은 대소문자 무시


def _keys(obj: object, where: str, required: set[str], optional: set[str] = frozenset()) -> dict:
    if not isinstance(obj, dict):
        raise ReviewersError(f"{where}: 매핑이어야 함")
    keys = set(obj)
    if missing := required - keys:
        raise ReviewersError(f"{where}: 필수 키 없음 {sorted(missing)}")
    if extra := keys - required - optional:
        raise ReviewersError(f"{where}: 모르는 키 {sorted(map(str, extra))}")
    return obj


def _str_list(obj: object, where: str, *, allow_empty: bool) -> list[str]:
    if not isinstance(obj, list) or not all(isinstance(x, str) for x in obj):
        raise ReviewersError(f"{where}: 문자열 목록이어야 함")
    if not obj and not allow_empty:
        raise ReviewersError(f"{where}: 비어 있으면 안 됨")
    if len({x.lower() for x in obj}) != len(obj):
        raise ReviewersError(f"{where}: 중복")
    return obj


def parse(text: str) -> Reviewers:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ReviewersError(f"YAML 파싱 실패: {e}") from None
    _keys(doc, "REVIEWERS.yml", {"version", "people", "rules"}, {"agent_review"})
    agent_review = doc.get("agent_review", False)
    if not isinstance(agent_review, bool):
        raise ReviewersError(f"agent_review는 true/false: {agent_review!r}")
    if doc["version"] != 1 or isinstance(doc["version"], bool):
        raise ReviewersError(f"version은 1이어야 함: {doc['version']!r}")
    raw_people = doc["people"]
    if not isinstance(raw_people, dict) or not raw_people:
        raise ReviewersError("people: 역할 매핑이 비어 있음")
    people: dict[str, frozenset[str]] = {}
    for role, logins in raw_people.items():
        if not isinstance(role, str) or not KIND.match(role.lower()):
            raise ReviewersError(f"people: 역할 이름 오류 {role!r}")
        for login in _str_list(logins, f"people.{role}", allow_empty=True):
            if not LOGIN.match(login):
                raise ReviewersError(f"people.{role}: GitHub 로그인 형식 오류 {login!r}")
        people[role] = frozenset(x.lower() for x in logins)
    raw_rules = doc["rules"]
    if not isinstance(raw_rules, list) or not raw_rules:
        raise ReviewersError("rules: 비어 있음")
    rules: list[Rule] = []
    for n, raw in enumerate(raw_rules):
        where = f"rules[{n}]"
        _keys(raw, where, {"kind", "paths", "require"})
        if not isinstance(raw["kind"], str) or not KIND.match(raw["kind"]):
            raise ReviewersError(f"{where}.kind 오류: {raw['kind']!r}")
        paths = _str_list(raw["paths"], f"{where}.paths", allow_empty=False)
        if not isinstance(raw["require"], list) or not raw["require"]:
            raise ReviewersError(f"{where}.require: 비어 있음")
        groups = []
        for m, g in enumerate(raw["require"]):
            gw = f"{where}.require[{m}]"
            _keys(g, gw, {"any_of"}, {"exclude"})
            any_of = _str_list(g["any_of"], f"{gw}.any_of", allow_empty=False)
            exclude = _str_list(g.get("exclude", []), f"{gw}.exclude", allow_empty=True)
            for role in (*any_of, *exclude):
                if role not in people:
                    raise ReviewersError(f"{gw}: people에 없는 역할 {role!r}")
            groups.append(Group(tuple(any_of), tuple(exclude)))
        patterns = tuple(glob_to_regex(p) for p in paths)
        rules.append(Rule(raw["kind"], tuple(paths), patterns, tuple(groups)))
    return Reviewers(people, tuple(rules), agent_review)


def rule_for(cfg: Reviewers, path: str) -> Rule | None:
    for rule in cfg.rules:
        if any(p.match(path) for p in rule.patterns):
            return rule
    return None


def candidates(cfg: Reviewers, group: Group) -> frozenset[str]:
    allowed = frozenset().union(*(cfg.people[r] for r in group.any_of))
    denied = frozenset().union(*(cfg.people[r] for r in group.exclude))
    return allowed - denied


def _assign(sets: list[frozenset[str]], used: frozenset[str] = frozenset()) -> bool:
    """그룹마다 서로 다른 승인자를 고를 수 있는가(그룹 수가 작아 백트래킹)."""
    if not sets:
        return True
    return any(_assign(sets[1:], used | {x}) for x in sets[0] - used)


def evaluate(cfg: Reviewers, files: list[str], approvers: set[str]) -> list[str]:
    """변경 파일·유효 승인자(소문자 로그인)로 규칙 평가. 반환: 실패 사유(빈 목록 = 통과)."""
    if not files:
        return ["변경 파일이 없음(조회 결과를 믿을 수 없어 차단)"]
    failures: list[str] = []
    by_rule: dict[int, list[str]] = {}
    for path in files:
        rule = rule_for(cfg, path)
        if rule is None:
            failures.append(f"맞는 규칙이 없는 경로: {path}")
        else:
            by_rule.setdefault(cfg.rules.index(rule), []).append(path)
    for idx in sorted(by_rule):
        rule = cfg.rules[idx]
        pools = [candidates(cfg, g) for g in rule.require]
        empty = [g for g, pool in zip(rule.require, pools, strict=True) if not pool]
        for g in empty:
            failures.append(
                f"[{rule.kind}] 검수자 명단이 비어 있음: {'/'.join(g.any_of)}"
                " (REVIEWERS.yml people, OQ-38)"
            )
        if not empty and not _assign([pool & approvers for pool in pools]):
            need = " + ".join("/".join(g.any_of) for g in rule.require)
            failures.append(
                f"[{rule.kind}] 유효한 승인 부족: {need} 각 1명(서로 다른 사람) 필요"
                f" — 파일 {len(by_rule[idx])}개, 예: {by_rule[idx][0]}"
            )
    return failures
