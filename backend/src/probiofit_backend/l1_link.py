"""C003 제품 × KB 균주 L1 정확 일치 연결 생성(SESSION_PLAN B7, PRD F-6, AC-6.6).

product(source C003)의 raw_material_text를 strain_token.StrainMatcher로 검사해, 일치하면
product_strain_link(match_level L1, source C003_token, matched_source_string = 일치한 원문 부분)를
status pending·publishable false로 만든다. 확정(approved)과 공개는 사람이 관리자 화면에서 한다.
같은 (제품, 균주) 연결이 이미 있으면 새로 만들지 않는다(수작업·후보 연결은 건드리지 않음).

원재료가 바뀌어(증분 수집) 더 이상 일치하지 않는 C003_token 연결은 정리한다: pending은 지우고,
approved는 pending·publishable false로 되돌려 다시 검토하게 한다. 되돌린 행은 reviewer가 남아 있어
이후 실행에서도 지우지 않는다(바뀐 배합에 균주 주장을 남기지
않음).
아직 일치하는 pending 연결은 matched_source_string을 최신 원문으로 맞춘다. 재실행은 멱등이다.
같은 쌍에 검토 전 pg_trgm 후보(B8)나 종 일치 L2(B9)가 있으면 지우고 L1로 대체한다(검토된 행은 보존,
개수 보고). 수명주기 규칙은 link_sync와 같다.
KB 토큰 형식 오류(invalid_tokens)와 둘 이상의 균주에 걸린 기탁번호(conflicts)는 결과에 보고한다.

실행(루트): uv run --env-file .env python -m probiofit_backend.l1_link
env: DATABASE_URL
"""

import json
import os
from typing import Any

import sqlalchemy as sa

from probiofit_backend.link_sync import insert_links, reconcile, supersede
from probiofit_backend.strain_token import Strain, StrainMatcher


def load_strains(conn: sa.Connection) -> list[Strain]:
    rows = conn.execute(
        sa.text(
            "SELECT id, genus, species, subspecies, strain_designation, "
            "culture_collection_tokens, former_names FROM strain ORDER BY id"
        )
    ).all()
    return [
        Strain(
            r.id,
            r.genus,
            r.species,
            r.subspecies,
            r.strain_designation,
            tuple(r.culture_collection_tokens),
            tuple(r.former_names),
        )
        for r in rows
    ]


def load_matcher(conn: sa.Connection) -> StrainMatcher:
    return StrainMatcher(load_strains(conn))


def propose_l1_links(conn: sa.Connection) -> dict[str, Any]:
    matcher = load_matcher(conn)
    products = conn.execute(
        sa.text(
            "SELECT report_no, raw_material_text FROM product "
            "WHERE source = 'C003' AND raw_material_text IS NOT NULL ORDER BY report_no"
        )
    ).all()
    current: dict[tuple[str, str], str] = {}
    for p in products:
        for m in matcher.match(p.raw_material_text):
            current[(p.report_no, m.strain_id)] = m.matched_source_string

    sync = reconcile(conn, "C003_token", current)
    # 같은 (제품, 균주)의 검토 전 trgm 후보(B8)·종 일치 L2(B9)는 L1 정확 일치로 대체한다.
    # 사람이 이미 본 행은 남기고 L1을 만들지 않으며 개수만 보고한다(UNIQUE (product_id, strain_id)).
    superseded, blocked = supersede(conn, ("trgm_candidate", "C003_species"), set(current))
    inserted = insert_links(conn, "L1", "C003_token", current)
    return {
        "products": len(products),
        "l1_matches": len(current),
        "inserted": inserted,
        **sync,
        "superseded_weaker": superseded,
        "blocked_by_reviewed": blocked,
        "invalid_tokens": matcher.invalid_tokens,
        "conflicts": matcher.conflicts,
    }


def main() -> None:
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            counts = propose_l1_links(conn)
    finally:
        engine.dispose()
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
