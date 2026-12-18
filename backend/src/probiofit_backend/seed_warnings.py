"""경고 문구 시드(테이블 warning, PRD 부록 A·F-5): 규칙 13개를 CSV로 적재.

규칙: AG, HS-1~5, SW-1~6, PREG_NOTICE.

CSV가 기준이다: id 기준 upsert, CSV에 없는 행은 건드리지 않는다. 재실행은 멱등이다.
검증: 규칙마다 정확히 1행(kb_validate.REQUIRED_RULE_IDS와 일치), SW-2·3·4는
FIXED_WARNING_TEXT와 같은 문구. 출처는 팀 정책(citation_type team_policy, url 없음).

실행(루트): uv run --env-file .env python -m probiofit_backend.seed_warnings [--csv 경로]
env: DATABASE_URL
"""

import argparse
import csv
import json
import os
from pathlib import Path

import sqlalchemy as sa

from probiofit_backend.kb_validate import FIXED_WARNING_TEXT, REQUIRED_RULE_IDS

COLUMNS = [
    "id",
    "rule_id",
    "text",
    "source_ref",
    "version",
    "citation_type",
    "citation_title",
    "citation_url",
    "citation_checked_at",
    "citation_attribution",
]
DEFAULT_CSV = Path("backend/seeds/warnings/warnings.csv")


class SeedError(ValueError):
    pass


def read_seed(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise SeedError(f"열은 {COLUMNS}만 허용(받음 {reader.fieldnames})")
        rows = list(reader)
    if any(None in r or None in r.values() for r in rows):
        raise SeedError("열 개수가 헤더와 다른 행이 있음")
    return rows


def validate(rows: list[dict[str, str]]) -> None:
    errors: list[str] = []
    rules = [r["rule_id"] for r in rows]
    for rule in sorted(REQUIRED_RULE_IDS - set(rules)):
        errors.append(f"규칙 {rule} 행 없음")
    for rule in sorted({x for x in rules if rules.count(x) > 1}):
        errors.append(f"규칙 {rule} 행이 2개 이상")
    for rule in sorted(set(rules) - REQUIRED_RULE_IDS):
        errors.append(f"모르는 규칙 {rule!r}")
    ids = [r["id"] for r in rows]
    for i in sorted({x for x in ids if ids.count(x) > 1}):
        errors.append(f"id {i} 중복")
    for r in rows:
        if r["rule_id"] in FIXED_WARNING_TEXT and r["text"] != FIXED_WARNING_TEXT[r["rule_id"]]:
            errors.append(f"{r['rule_id']}: 고정 문구와 다름")
    if errors:
        raise SeedError("; ".join(errors))


def load(conn: sa.Connection, rows: list[dict[str, str]]) -> dict[str, int]:
    validate(rows)
    existing = set(conn.execute(sa.text("SELECT id FROM warning")).scalars())
    for r in rows:
        conn.execute(
            sa.text(
                "INSERT INTO warning (id, rule_id, text, source_ref, version, citation_type, "
                "citation_title, citation_url, citation_checked_at, citation_attribution) "
                "VALUES (:id, :rule_id, :text, :source_ref, :version, :citation_type, "
                ":citation_title, :citation_url, :citation_checked_at, :citation_attribution) "
                "ON CONFLICT (id) DO UPDATE SET rule_id = EXCLUDED.rule_id, text = EXCLUDED.text, "
                "source_ref = EXCLUDED.source_ref, version = EXCLUDED.version, "
                "citation_type = EXCLUDED.citation_type, citation_title = EXCLUDED.citation_title, "
                "citation_url = EXCLUDED.citation_url, "
                "citation_checked_at = EXCLUDED.citation_checked_at, "
                "citation_attribution = EXCLUDED.citation_attribution"
            ),
            {**r, "version": int(r["version"]), "citation_url": r["citation_url"] or None},
        )
    inserted = sum(r["id"] not in existing for r in rows)
    return {"input": len(rows), "inserted": inserted, "updated": len(rows) - inserted}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="경고 문구 시드")
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = ap.parse_args(argv)
    rows = read_seed(args.csv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            counts = load(conn, rows)
    finally:
        engine.dispose()
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
