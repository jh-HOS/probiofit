"""DB → 공개 kb.json v1 내보내기(첫 기준 KB 만들기, PRD 부록 A, KB v1 = 식약처 인정만).

내용: strains = kb_status 'verified'이고 approval_strain에 연결된 균주, approvals = 내보낸 균주가
하나라도 있는 인정(strain_ids는 내보낸 균주만, 정렬), warnings = 테이블 warning. 모두 id 순.
NULL 문구(function_text_raw·caution_text_raw)는 키를 뺀다.

제품 구간(products·product_strain_links)은 이번 범위 밖이라 내보내지 않는다:
feature_product_match는 항상 false이고 두 키는 없다. 제품 구간은 발행 잡(publish_job)의 몫이다.
발행 필터(publish_filter)·copy_lint는 여기서 돌리지 않는다. 스키마·교차 검사(kb_validate)만 거친다.
오류면 종료 1(파일 안 씀). 카드로 나올 수 없는 verified 균주는 경고로 출력한다.

실행(루트): uv run --env-file .env python -m probiofit_backend.kb_export --kb-version X.Y.Z
  --published-at 2026-12-17T18:00:00+09:00 --out <kb.json>
env: DATABASE_URL
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from probiofit_backend import kb_validate
from probiofit_backend.publish_job import canonical_bytes, sha256_hex

STRAIN_COLS = (
    "id, genus, species, subspecies, strain_designation, culture_collection_tokens, "
    "former_names, display_name, kb_status, contraindication_flags"
)


def build_kb(conn: sa.Connection, kb_version: str, published_at: str) -> dict[str, Any]:
    strains = [
        dict(r._mapping)
        for r in conn.execute(
            sa.text(
                f"SELECT {STRAIN_COLS} FROM strain s WHERE kb_status = 'verified' "
                "AND EXISTS (SELECT 1 FROM approval_strain x WHERE x.strain_id = s.id) "
                "ORDER BY id"
            )
        )
    ]
    exported = {s["id"] for s in strains}
    links: dict[str, list[str]] = {}
    for r in conn.execute(sa.text("SELECT approval_id, strain_id FROM approval_strain")):
        if r.strain_id in exported:
            links.setdefault(r.approval_id, []).append(r.strain_id)
    approvals = []
    for r in conn.execute(
        sa.text(
            "SELECT id, type, recognition_no, ingredient_name, function_text_raw, "
            "caution_text_raw, level, source, domains FROM approval ORDER BY id"
        )
    ):
        if r.id not in links:
            continue
        a: dict[str, Any] = {
            "id": r.id,
            "type": r.type,
            "recognition_no": r.recognition_no,
            "ingredient_name": r.ingredient_name,
            "level": r.level,
            "source": r.source,
            "domains": sorted(r.domains),
            "strain_ids": sorted(links[r.id]),
        }
        for key in ("function_text_raw", "caution_text_raw"):
            if getattr(r, key) is not None:
                a[key] = getattr(r, key)
        approvals.append(a)
    warnings = [
        {
            "id": r.id,
            "rule_id": r.rule_id,
            "text": r.text,
            "version": r.version,
            "citation": {
                "type": r.citation_type,
                "title": r.citation_title,
                "url": r.citation_url,
                "checked_at": r.citation_checked_at.isoformat(),
                "attribution": r.citation_attribution,
            },
        }
        for r in conn.execute(sa.text("SELECT * FROM warning ORDER BY id"))
    ]

    # DB 정렬 규칙(collation)과 무관하게 같은 바이트가 나오도록 id 코드포인트 순으로 다시 정렬한다.
    def by_id(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(items, key=lambda x: x["id"])

    strains, approvals, warnings = by_id(strains), by_id(approvals), by_id(warnings)
    return {
        "schema_version": "1",
        "kb_version": kb_version,
        "published_at": published_at,
        "feature_product_match": False,
        "strains": strains,
        "approvals": approvals,
        "warnings": warnings,
    }


def export(
    conn: sa.Connection, kb_version: str, published_at: str
) -> tuple[bytes, list[str], list[str]]:
    """(정규 바이트, 검증 오류, 소프트 경고)."""
    kb = build_kb(conn, kb_version, published_at)
    data = canonical_bytes(kb)
    errs = kb_validate.validate_bytes(data)
    return data, errs, [] if errs else kb_validate.soft_warnings(kb)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="DB에서 공개 kb.json v1 내보내기")
    ap.add_argument("--kb-version", required=True)
    ap.add_argument("--published-at", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.connect() as conn:
            data, errs, notes = export(conn, args.kb_version, args.published_at)
    finally:
        engine.dispose()
    if errs:
        print("FAIL kb 검증", *(f"  - {e}" for e in errs), sep="\n", file=sys.stderr)
        return 1
    for n in notes:
        print(f"WARN {n}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    print(f"sha256 {sha256_hex(data)}  {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
