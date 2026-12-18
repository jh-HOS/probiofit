"""C003 제품 × KB 균주 L2 종 일치 연결 생성(SESSION_PLAN B9, PRD F-6 L2, §4.5 D-2).

product(source C003)의 raw_material_text에서 species_match.SpeciesMatcher로 KB 균주 학명과 정확히
같은 학명을 찾아 product_strain_link(match_level L2, source C003_species, matched_source_string =
일치한 학명 원문)를 status pending·publishable false로 만든다. 확정·공개는 사람이 한다. UI에서는
L2 카드마다 L2_NOTICE가 붙는다(엔진 products.ts).

- 같은 쌍에 다른 연결(L1·수작업·검토된 후보·rejected)이 이미 있으면 만들지 않는다.
  L1이 L2보다 앞선다(l1_link는 검토 전 L2를 지우고 L1로 대체한다).
- 제품에 같은 종(속·종·아종) 균주의 L1(이번 토큰 일치, 또는 rejected 아닌 기존 L1)이 있으면 그 종의
  다른 KB 균주로 L2를 만들지 않는다(GG로 확인된 제품에 "HN001과 같은 종, 균주 미확인"은 틀린 주장).
- 같은 쌍의 검토 전 pg_trgm 후보(B8)는 정확한 종 일치로 대체한다(검토된 후보는 보존, 개수 보고).
- 원재료가 바뀌면 link_sync.reconcile 규칙으로 정리한다. 재실행은 멱등이다.
- L3(속)는 만들지 않는다. 속 커버리지는 kb_rate 보고서에서만 센다(KB·UI 제외).

실행 순서: l1_link → l2_link → trgm_candidates(앞 단계가 같은 쌍을 차지해야 약한 연결이 끼지 않음).
실행(루트): uv run --env-file .env python -m probiofit_backend.l2_link
env: DATABASE_URL
"""

import json
import os
from typing import Any

import sqlalchemy as sa

from probiofit_backend.l1_link import load_strains
from probiofit_backend.link_sync import insert_links, reconcile, supersede
from probiofit_backend.species_match import SpeciesMatcher
from probiofit_backend.strain_token import StrainMatcher


def load_species_matcher(conn: sa.Connection) -> SpeciesMatcher:
    rows = conn.execute(sa.text("SELECT old_name, current_name FROM species_mapping")).all()
    mapping = {old: current for old, current in rows}
    return SpeciesMatcher(load_strains(conn), mapping)


def _confirmed_species(conn: sa.Connection, products: list, l1: StrainMatcher) -> dict:
    """제품 → L1로 확인된 균주들의 종 키 집합."""
    species = {
        r.id: (r.genus.lower(), r.species, r.subspecies)
        for r in conn.execute(sa.text("SELECT id, genus, species, subspecies FROM strain"))
    }
    out: dict[str, set] = {}
    for p in products:
        for m in l1.match(p.raw_material_text):
            out.setdefault(p.report_no, set()).add(species[m.strain_id])
    for r in conn.execute(
        sa.text(
            "SELECT product_id, strain_id FROM product_strain_link "
            "WHERE match_level = 'L1' AND status <> 'rejected'"
        )
    ):
        out.setdefault(r.product_id, set()).add(species[r.strain_id])
    return out


def propose_l2_links(conn: sa.Connection) -> dict[str, Any]:
    strains = load_strains(conn)
    matcher = load_species_matcher(conn)
    products = conn.execute(
        sa.text(
            "SELECT report_no, raw_material_text FROM product "
            "WHERE source = 'C003' AND raw_material_text IS NOT NULL ORDER BY report_no"
        )
    ).all()
    confirmed = _confirmed_species(conn, products, StrainMatcher(strains))
    key = {s.id: (s.genus.lower(), s.species, s.subspecies) for s in strains}
    current: dict[tuple[str, str], str] = {}
    skipped = 0
    for p in products:
        for m in matcher.match(p.raw_material_text):
            if key[m.strain_id] in confirmed.get(p.report_no, set()):
                skipped += 1
                continue
            current[(p.report_no, m.strain_id)] = m.matched_source_string

    sync = reconcile(conn, "C003_species", current)
    superseded, blocked = supersede(conn, ("trgm_candidate",), set(current))
    inserted = insert_links(conn, "L2", "C003_species", current)
    return {
        "products": len(products),
        "l2_matches": len(current),
        "inserted": inserted,
        **sync,
        "skipped_same_species_l1": skipped,
        "superseded_weaker": superseded,
        "blocked_by_reviewed": blocked,
    }


def main() -> None:
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            counts = propose_l2_links(conn)
    finally:
        engine.dispose()
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
