"""개별인정 approval 시드: individual_strains.csv 인정번호마다 I-0040 최신 행으로 approval 생성.

인정번호 1개 = approval 1개(id ind-<인정번호>, type individual, level ingredient, source i0040).
기능성 문구·주의사항이 비었거나 '-'이면 NULL, domains는 문구가 있을 때만 domain_gate.domains로
정하고 문구가 없으면 비운다(추측 금지). 인정번호가 둘 이상의 균주에 걸리면(2019-4 등) 모두
연결한다(approval_strain, link_basis recognition_no). 인정번호의 최신 I-0040 행이 0개·2개 이상이거나
CSV 균주 id가 strain에 없으면 SeedError. CSV가 기준이다: CSV에서 빠진 recognition_no 연결과
연결이 하나도 남지 않은 ind-* approval은 지운다(notified_species 등 다른 근거의 연결은 그대로).
domains도 매번 원문에서 다시 계산한다(수작업 도메인은 두지 않음). 재실행 멱등. 도메인이 없어
카드가 될 수 없는 균주를 끝에 보고한다.

실행(루트): uv run --env-file .env python -m probiofit_backend.seed_approvals [--csv 경로]
env: DATABASE_URL
"""

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from probiofit_backend.domain_gate import domains, is_blank, load_latest
from probiofit_backend.ingest_gate import check_ingest
from probiofit_backend.seed_strains import DEFAULT_CSV, SeedError, read_rows

SOURCE_ID = "S4"


def approval_id(recognition_no: str) -> str:
    return "ind-" + recognition_no


def _text(value: str | None) -> str | None:
    return None if is_blank(value) else value.strip()  # type: ignore[union-attr]


def build_approvals(rows: list[dict[str, Any]], latest: list[dict]) -> list[dict[str, Any]]:
    """CSV 인정번호별 approval 행. latest는 domain_gate.load_latest 결과."""
    by_no: dict[str, list[dict]] = defaultdict(list)
    for p in latest:
        by_no[p.get("HF_FNCLTY_MTRAL_RCOGN_NO") or ""].append(p)
    out = []
    for no in sorted({n for r in rows for n in r["recognition_nos"]}):
        found = by_no.get(no, [])
        if len(found) != 1:
            raise SeedError(f"인정 {no}: 최신 I-0040 행이 {len(found)}개(1개여야 함)")
        p = found[0]
        fn = _text(p.get("FNCLTY_CN"))
        out.append(
            {
                "id": approval_id(no),
                "no": no,
                "name": p["APLC_RAWMTRL_NM"],
                "fn": fn,
                "caution": _text(p.get("IFTKN_ATNT_MATR_CN")),
                "domains": domains(fn) if fn else [],
            }
        )
    return out


def load(conn: sa.Connection, rows: list[dict[str, Any]]) -> dict[str, Any]:
    check_ingest(conn, SOURCE_ID)
    ids = {r["id"] for r in rows}
    have = set(
        conn.execute(
            sa.text("SELECT id FROM strain WHERE id = ANY(:ids)"), {"ids": list(ids)}
        ).scalars()
    )
    if ids - have:
        raise SeedError(f"strain에 없는 균주 id: {sorted(ids - have)}")
    approvals = build_approvals(rows, load_latest(conn))
    for a in approvals:
        conn.execute(
            sa.text(
                "INSERT INTO approval (id, type, recognition_no, ingredient_name, "
                "function_text_raw, caution_text_raw, level, source, domains) "
                "VALUES (:id, 'individual', :no, :name, :fn, :caution, 'ingredient', 'i0040', "
                ":domains) "
                "ON CONFLICT (id) DO UPDATE SET recognition_no = EXCLUDED.recognition_no, "
                "ingredient_name = EXCLUDED.ingredient_name, "
                "function_text_raw = EXCLUDED.function_text_raw, "
                "caution_text_raw = EXCLUDED.caution_text_raw, domains = EXCLUDED.domains"
            ),
            a,
        )
    links = 0
    no_domain = []
    dom = {a["no"]: a["domains"] for a in approvals}
    for r in rows:
        for no in r["recognition_nos"]:
            conn.execute(
                sa.text(
                    "INSERT INTO approval_strain (approval_id, strain_id, link_basis) "
                    "VALUES (:a, :s, 'recognition_no') ON CONFLICT (approval_id, strain_id) "
                    "DO UPDATE SET link_basis = EXCLUDED.link_basis"
                ),
                {"a": approval_id(no), "s": r["id"]},
            )
            links += 1
        if not any(dom[no] for no in r["recognition_nos"]):
            no_domain.append(r["id"])
    pairs = [(approval_id(no), r["id"]) for r in rows for no in r["recognition_nos"]]
    stale = conn.execute(
        sa.text(
            "DELETE FROM approval_strain WHERE link_basis = 'recognition_no' AND "
            "(approval_id, strain_id) NOT IN (SELECT * FROM unnest(CAST(:a AS text[]), "
            "CAST(:s AS text[])))"
        ),
        {"a": [p[0] for p in pairs], "s": [p[1] for p in pairs]},
    ).rowcount
    conn.execute(
        sa.text(
            "DELETE FROM approval a WHERE a.type = 'individual' AND a.id LIKE 'ind-%' "
            "AND NOT EXISTS (SELECT 1 FROM approval_strain l WHERE l.approval_id = a.id)"
        )
    )
    return {
        "approvals": len(approvals),
        "links": links,
        "stale_links_removed": stale,
        "strains_without_domain": no_domain,
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="개별인정 approval 시드")
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = ap.parse_args(argv)
    rows = read_rows(args.csv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            result = load(conn, rows)
    finally:
        engine.dispose()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
