"""kb.json 검증: JSON Schema(kb/schema/kb.schema.json) + 스키마로 표현 못 하는 교차 검사.

사용: uv run python -m probiofit_backend.kb_validate <kb.json> [...]
종료 코드 0 = 모두 통과, 1 = 하나 이상 실패.
"""

from __future__ import annotations

import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from probiofit_backend.copy_lint import normalize

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_DIR = REPO_ROOT / "kb" / "schema"
SCHEMA_PATH = SCHEMA_DIR / "kb.schema.json"

# NFR-5: KB gzip ≤ 150KB (플래그 OFF·ON 빌드 모두)
GZIP_BUDGET_BYTES = 150 * 1024

# 엔진이 문구를 찾는 규칙. 하나라도 없으면 경고를 렌더링할 수 없다(F-5, NFR-8).
REQUIRED_RULE_IDS = frozenset(
    ["AG", "PREG_NOTICE"] + [f"HS-{i}" for i in range(1, 6)] + [f"SW-{i}" for i in range(1, 7)]
)


FIXED_WARNING_TEXT = {
    "SW-2": "항생제를 복용 중이면 섭취 시점을 약사와 상담하세요.",
    "SW-3": "항진균제를 복용 중이면 효모 균주 섭취를 약사와 상담하세요.",
    "SW-4": "복용 중인 약을 임의로 바꾸거나 중단하지 마세요. 의사·약사와 상담하세요.",
}
FIXED_DISPLAY_PREFIX = "answer."  # 안전성 체크 예·아니오 답 문구


def display_errors(display: list[dict[str, Any]]) -> list[str]:
    """D6 표시 설정 불변조건. 선택지 문구를 서로 바꾸면 입력 값과 화면이 어긋나 HS·AG 차단을
    우회할 수 있으므로, 같은 묶음 안 문구 중복·다른 항목 기본 문구로의 교체를 거절하고
    예·아니오 답 문구는 고정한다."""
    if not display:
        return []
    defaults = json.loads((REPO_ROOT / "kb/display-defaults.json").read_text(encoding="utf-8"))
    base = {row["id"]: row for row in defaults}
    errs = []
    merged = {k: dict(v) for k, v in base.items()}
    for row in display:
        rid = row["id"]
        if rid not in base or not row.keys() <= base[rid].keys():
            errs.append(f"display: unknown id or invalid fields: {rid}")
            continue
        if (
            rid.startswith(FIXED_DISPLAY_PREFIX)
            and row.get("text", base[rid]["text"]) != base[rid]["text"]
        ):
            errs.append(f"display: fixed text required for {rid}")
        merged[rid].update(row)
    edited = {r["id"] for r in display}

    def group(rid: str) -> str:
        return rid.rsplit(".", 1)[0] if "." in rid else ""

    for rid, row in merged.items():
        text = normalize(row["text"]).strip()
        for other, orow in merged.items():
            if other == rid or group(other) != group(rid):
                continue
            if text == normalize(orow["text"]).strip() and rid < other:
                errs.append(
                    f"display: duplicate text in group {group(rid) or 'questions'}: {rid}, {other}"
                )
            if rid in edited and text == normalize(base[other]["text"]).strip():
                errs.append(f"display: {rid} uses default text of {other}")
    return errs


def load_validator(
    schema_dir: Path = SCHEMA_DIR, *, definition: str | None = None
) -> Draft202012Validator:
    """schema_dir의 *.schema.json을 $id로 등록하고 kb.schema.json 검증기를 만든다."""
    registry: Registry = Registry()
    root: dict[str, Any] | None = None
    for path in sorted(schema_dir.glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
        if path.name == SCHEMA_PATH.name:
            root = schema
    if root is None:
        raise FileNotFoundError(schema_dir / SCHEMA_PATH.name)
    if definition is not None:
        return Draft202012Validator(
            {"$ref": f"{root['$id']}#/$defs/{definition}"}, registry=registry
        )
    return Draft202012Validator(root, registry=registry)


def schema_errors(kb: Any, validator: Draft202012Validator) -> list[str]:
    errors = sorted(validator.iter_errors(kb), key=lambda e: list(e.absolute_path))
    return [f"schema {e.json_path}: {e.message}" for e in errors]


def _dupes(values: list[Any]) -> list[Any]:
    return sorted((v for v, n in Counter(values).items() if n > 1), key=str)


def semantic_errors(kb: dict[str, Any]) -> list[str]:
    """스키마 통과 후에만 호출한다(키·타입이 있다고 가정)."""
    errs: list[str] = []

    def unique(name: str, values: list[Any]) -> None:
        for v in _dupes(values):
            errs.append(f"duplicate {name}: {v}")

    strain_ids = {s["id"] for s in kb["strains"]}
    unique("strains.id", [s["id"] for s in kb["strains"]])
    unique("approvals.id", [a["id"] for a in kb["approvals"]])
    unique("warnings.id", [w["id"] for w in kb["warnings"]])

    for i, a in enumerate(kb["approvals"]):
        for sid in a["strain_ids"]:
            if sid not in strain_ids:
                errs.append(f"approvals[{i}]: unknown strain_id {sid}")

    display = kb.get("display", [])
    unique("display.id", [row["id"] for row in display])
    errs.extend(display_errors(display))
    for w in kb["warnings"]:
        if w["rule_id"] in FIXED_WARNING_TEXT and w["text"] != FIXED_WARNING_TEXT[w["rule_id"]]:
            errs.append(f"warnings: fixed text required for {w['rule_id']}")
        if not all(
            normalize(v).strip()
            for v in (w["text"], w["citation"]["title"], w["citation"]["attribution"])
        ):
            errs.append(f"warnings: blank text or citation for {w['rule_id']}")

    missing = REQUIRED_RULE_IDS - {w["rule_id"] for w in kb["warnings"]}
    for rule in sorted(missing):
        errs.append(f"warnings: no warning for rule_id {rule}")

    if kb["feature_product_match"]:
        report_nos = [p["report_no"] for p in kb["products"]]
        unique("products.report_no", report_nos)
        known = set(report_nos)
        for i, link in enumerate(kb["product_strain_links"]):
            if link["product_id"] not in known:
                errs.append(f"product_strain_links[{i}]: unknown product_id {link['product_id']}")
            if link["strain_id"] not in strain_ids:
                errs.append(f"product_strain_links[{i}]: unknown strain_id {link['strain_id']}")

    return errs


def soft_warnings(kb: dict[str, Any]) -> list[str]:
    """실패는 아니지만 알려 줄 것: 도메인 있는 인정이 없는 verified 균주는 카드로 나올 수 없다."""
    carded = {sid for a in kb.get("approvals", []) if a.get("domains") for sid in a["strain_ids"]}
    return [
        f"strain {s['id']}: verified인데 domains가 있는 인정이 없어 카드로 나올 수 없음"
        for s in kb.get("strains", [])
        if s["kb_status"] == "verified" and s["id"] not in carded
    ]


def size_errors(raw: bytes) -> list[str]:
    size = len(gzip.compress(raw, mtime=0))
    if size > GZIP_BUDGET_BYTES:
        return [f"size: gzip {size} bytes > budget {GZIP_BUDGET_BYTES} bytes (NFR-5)"]
    return []


def validate_bytes(raw: bytes, validator: Draft202012Validator | None = None) -> list[str]:
    try:
        kb = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"parse: {exc}"]
    errs = schema_errors(kb, validator if validator is not None else load_validator())
    if errs:
        return errs  # 교차 검사는 형태가 맞을 때만 의미가 있다
    return semantic_errors(kb) + size_errors(raw)


def validate_file(path: Path, validator: Draft202012Validator | None = None) -> list[str]:
    return validate_bytes(path.read_bytes(), validator)


def main(argv: list[str] | None = None) -> int:
    paths = [Path(p) for p in (sys.argv[1:] if argv is None else argv)]
    if not paths:
        print("usage: python -m probiofit_backend.kb_validate <kb.json> [...]", file=sys.stderr)
        return 2
    validator = load_validator()
    failed = 0
    for path in paths:
        errs = validate_file(path, validator)
        if errs:
            failed += 1
            print(f"FAIL {path}")
            for e in errs:
                print(f"  - {e}")
        else:
            print(f"OK   {path}")
        try:
            kb = json.loads(path.read_text(encoding="utf-8"))
            notes = [] if errs else soft_warnings(kb)
        except (OSError, ValueError):
            notes = []
        for n in notes:
            print(f"  WARN {n}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
