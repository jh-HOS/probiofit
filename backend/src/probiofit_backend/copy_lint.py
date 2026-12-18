"""금칙어·위치 lint(PRD §6.1, NFR-8). 규칙은 kb/lint/rules.json, 회귀 코퍼스는 kb/lint/corpus.json.

웹(web/scripts/copy-lint.mjs)도 같은 규칙 파일을 같은 방식으로 컴파일하고 같은 코퍼스로 검사한다.
- 정규화: NFKC(전각 → 반각) → 서식 문자(Cf)·한글 채움 문자 제거 → 줄바꿈 외 공백을 " "로 →
  다시 NFKC → ASCII만 소문자(유니코드 대소문자 접기는 언어마다 달라 쓰지 않음). 정규식은 " *",
  JS는 u 플래그(코드포인트 단위로 window를 셈). Unicode 버전 차이(Python 15·Node 17)로 새로 추가된
  문자의 NFKC 결과는 다를 수 있다(동형 문자는 어느 쪽도 접지 않음).
- 용어 → 정규식: 글자 사이 공백 허용, 용어 안 공백 자리는 띄어쓰기 생략·조사 1개 허용.
  not_after 글자 바로 뒤에 붙은 용어는 제외(요약 대신 ≠ 혈당약 대신, 제약사 추천 ≠ 약사 추천),
  not_before 용어가 바로 이어지면 제외(효능을 보증하지 않습니다 = AC-3.4 면책).
- then이 있는 규칙: 용어 뒤 같은 문장 안 window글자 이내에 then 용어(질환 + 추천, 등급 + 효과).
- section = product 규칙(위치 규칙)은 제품 섹션 문자열에만 적용한다.
- 허용 예외(인정 원문·고정 면책)는 kb/lint/allowlist.json의 sha256(원문 UTF-8 그대로)과
  경로가 모두 일치할 때만 통과. 제품 섹션 경로는 예외를 둘 수 없다.

사용: uv run python -m probiofit_backend.copy_lint <kb.json>
(종료 0 = 위반 0, 1 = 위반. 위반마다 경로·규칙·일치 문자열·sha256을 출력해 예외 등록 검토에 쓴다)
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
LINT_DIR = REPO_ROOT / "kb" / "lint"
PRODUCT_KEYS = ("products", "product_strain_links")
SKIP_KEYS = {"url", "manual_source_url", "doi"}  # 화면 문구가 아닌 주소(%·영문 조각 오검출 방지)
ALLOW_KINDS = {"approval_raw": "approvals[].", "disclaimer": ""}
_FILLERS = set("\u115f\u1160\u3164\uffa0")  # 한글 채움 문자(보이지 않음)
_SPACE = re.compile(r"[^\S\n]")  # 줄바꿈 외 유니코드 공백 → " "(JS \s와 차이 없게 명시)
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_SPECIAL = set("\\^$.|?*+()[]{}")
_HANGUL = re.compile("[가-힣]+")
RULE_KEYS = {"id", "name", "section", "not_after", "not_before", "window", "terms", "then"}


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    regex: re.Pattern[str]
    section: str | None


def normalize(text: str) -> str:
    """NFKC → 서식 문자(Cf)·한글 채움 문자 제거 → 공백 통일 → ASCII만 소문자."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf" and c not in _FILLERS)
    text = unicodedata.normalize("NFKC", text)  # 지운 자리로 갈라졌던 자모를 다시 합침
    return _SPACE.sub(" ", text).translate(_ASCII_LOWER)


def _term(term: str, particles: str) -> str:
    join = f" *(?:[{particles}] *)?"
    words = [
        " *".join("\\" + c if c in _SPECIAL else c for c in w) for w in normalize(term).split()
    ]
    return join.join(words)


def _alt(terms: list[str], particles: str) -> str:
    return "(?:" + "|".join(_term(t, particles) for t in terms) + ")"


def _str_list(v: Any) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(t, str) and t.strip() for t in v)


def _rule_ok(r: Any) -> bool:
    if not isinstance(r, dict) or not set(r) <= RULE_KEYS:
        return False
    return (
        all(isinstance(r.get(k), str) for k in ("id", "name"))
        and all(_str_list(r[k]) for k in ("terms", "then", "not_before") if k in r)
        and "terms" in r
        and ("then" in r) == ("window" in r)
        and ("window" not in r or (type(r["window"]) is int and 0 < r["window"] <= 50))
        and ("not_after" not in r or bool(_HANGUL.fullmatch(str(r["not_after"]))))
        and r.get("section", "product") == "product"
    )


def check_rules(data: Any) -> list[str]:
    """규칙 파일 모양. 두 구현(Python·JS)이 같게 컴파일되는 범위만 허용."""
    if not isinstance(data, dict) or not _HANGUL.fullmatch(str(data.get("particles", ""))):
        return ["rules: particles(한글) 필요"]
    rules = data.get("rules")
    if not isinstance(rules, list) or not rules:
        return ["rules: rules 배열 필요"]
    return [f"rules[{i}]: 모양 오류" for i, r in enumerate(rules) if not _rule_ok(r)]


def compile_rules(data: dict[str, Any]) -> list[Rule]:
    if errs := check_rules(data):
        raise ValueError("; ".join(errs))
    particles = data["particles"]
    rules = []
    for r in data["rules"]:
        src = (f"(?<![{r['not_after']}])" if "not_after" in r else "") + _alt(r["terms"], particles)
        if "not_before" in r:
            src += "(?! *" + _alt(r["not_before"], particles) + ")"
        if "then" in r:
            src += f"[^.!?\\n]{{0,{r['window']}}}" + _alt(r["then"], particles)
        rules.append(Rule(r["id"], r["name"], re.compile(src), r.get("section")))
    return rules


@cache
def default_rules() -> tuple[Rule, ...]:
    data = json.loads((LINT_DIR / "rules.json").read_text(encoding="utf-8"))
    return tuple(compile_rules(data))


def lint_text(
    text: str, section: str = "general", rules: tuple[Rule, ...] | None = None
) -> list[tuple[str, str]]:
    """[(규칙 id, 일치 문자열)]. 빈 목록이면 통과."""
    norm = normalize(text)
    out = []
    for r in rules if rules is not None else default_rules():
        if r.section not in (None, section):
            continue
        if m := r.regex.search(norm):
            out.append((r.id, m.group(0)))
    return out


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_allowlist(entries: Any) -> list[str]:
    """예외 목록 형태 검사. 제품 섹션 경로·종류와 맞지 않는 경로는 거절."""
    if not isinstance(entries, list):
        return ["allowlist: entries는 배열이어야 함"]
    errs = []
    for i, e in enumerate(entries):
        ok = (
            isinstance(e, dict)
            and isinstance(e.get("sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", e["sha256"])
            and isinstance(e.get("path"), str)
            and e.get("kind") in ALLOW_KINDS
            and isinstance(e.get("note"), str)
            and e["note"].strip()
        )
        if not ok:
            errs.append(f"allowlist[{i}]: sha256(소문자 64자)·path·kind·note 필요")
        elif section_of(e["path"]) == "product":
            errs.append(f"allowlist[{i}]: 제품 섹션({e['path']})은 예외 불가")
        elif not e["path"].startswith(ALLOW_KINDS[e["kind"]]):
            errs.append(f"allowlist[{i}]: {e['kind']}은 {ALLOW_KINDS[e['kind']]} 경로만")
    return errs


def load_allowlist(path: Path | None = None) -> set[tuple[str, str]]:
    data = json.loads((path or LINT_DIR / "allowlist.json").read_text(encoding="utf-8"))
    entries = data.get("entries") if isinstance(data, dict) else None
    if errs := check_allowlist(entries):
        raise ValueError("; ".join(errs))
    return {(e["path"], e["sha256"]) for e in entries}


def section_of(path: str) -> str:
    """KB 경로(products[].name, products.name 등)의 섹션."""
    return "product" if re.split(r"[\[.]", path, maxsplit=1)[0] in PRODUCT_KEYS else "general"


def _strings(node: Any, path: str):
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v, path + "[]")
    elif isinstance(node, dict):
        for k, v in node.items():
            if k not in SKIP_KEYS:
                yield from _strings(v, f"{path}.{k}" if path else k)


def lint_kb(kb: dict[str, Any], allowlist: set[tuple[str, str]] | None = None) -> list[str]:
    """KB 안 모든 문자열(주소 제외) 검사. 위반 메시지 목록(빈 목록 = 통과)."""
    allow = allowlist if allowlist is not None else load_allowlist()
    errs = []
    for path, text in _strings(kb, ""):
        section = section_of(path)
        hits = lint_text(text, section)
        if not hits or (section == "general" and (path, sha256_text(text)) in allow):
            continue
        found = ", ".join(f'{rid} "{m}"' for rid, m in hits)
        errs.append(f"금칙어 {path}: {found} (sha256 {sha256_text(text)})")
    return errs


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("사용: python -m probiofit_backend.copy_lint <kb.json>", file=sys.stderr)
        return 2
    try:
        kb = json.loads(Path(args[0]).read_bytes().decode("utf-8"))
        errs = lint_kb(kb)
    except (OSError, ValueError) as exc:
        print(f"FAIL 읽기: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for e in errs:
        print(e, file=sys.stderr)
    print(f"{'FAIL' if errs else 'OK'} 금칙어·위치 lint 위반 {len(errs)}건")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
