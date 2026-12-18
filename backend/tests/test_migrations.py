"""빈 DB에서 마이그레이션 왕복과 핵심 제약(SESSION_PLAN A3). fixture는 conftest.py."""

import pytest
import sqlalchemy as sa
from alembic import command

TABLES = {
    "source_registry", "raw_record", "species_mapping", "strain", "publication", "approval",
    "approval_strain", "product", "med_category_map", "nih_ods_note", "evidence_link", "grade",
    "product_strain_link", "warning", "wgo_seed_row", "kb_snapshot", "ingest_run",
    "grade_assessment", "draft", "draft_event", "store_review",
}  # fmt: skip


def _tables(url: str) -> set[str]:
    eng = sa.create_engine(url)
    try:
        return set(sa.inspect(eng).get_table_names()) - {"alembic_version"}
    finally:
        eng.dispose()


def test_round_trip(db_url, alembic_cfg):
    assert _tables(db_url) == set()
    command.upgrade(alembic_cfg, "head")
    assert _tables(db_url) == TABLES
    command.downgrade(alembic_cfg, "base")
    assert _tables(db_url) == set()
    command.upgrade(alembic_cfg, "head")
    assert _tables(db_url) == TABLES


def test_no_abstract_column(head_conn):
    cols = {c["name"] for c in sa.inspect(head_conn).get_columns("publication")}
    assert not {c for c in cols if "abstract" in c}


@pytest.fixture
def conn(head_conn):
    head_conn.execute(
        sa.text(
            "INSERT INTO strain (id, genus, species, display_name) "
            "VALUES ('lgg', 'Lacticaseibacillus', 'rhamnosus', 'LGG')"
        )
    )
    head_conn.execute(
        sa.text(
            "INSERT INTO product (report_no, name, company, chng_dt, strain_id_token_present) "
            "VALUES ('2020001', 'p', 'c', '2026-01-01', false)"
        )
    )
    return head_conn


LINK = (
    "INSERT INTO product_strain_link (product_id, strain_id, match_level, publishable, source) "
    "VALUES ('2020001', 'lgg', :lvl, :pub, :src)"
)


def test_product_link_rules(conn, rejects):
    rejects(conn, LINK, lvl="L3", pub=True, src="C003_token")
    rejects(conn, LINK, lvl="L1", pub=False, src="trgm_candidate")
    rejects(conn, LINK, lvl="L2", pub=False, src="manual")  # manual_source_url 필요
    rejects(conn, LINK, lvl="L1", pub=False, src="C003_species")  # 종 일치는 L2만(0012)
    rejects(conn, LINK, lvl="L3", pub=False, src="C003_species")
    rejects(conn, LINK, lvl="L2", pub=False, src="C003_token")  # 토큰 일치는 L1만(0012)
    conn.execute(sa.text(LINK), {"lvl": "L2", "pub": False, "src": "trgm_candidate"})
    status = conn.execute(sa.text("SELECT status FROM product_strain_link")).scalar_one()
    assert status == "pending"
    rejects(conn, "UPDATE product_strain_link SET status = 'approved'")  # 검수자 기록 필요


GRADE = (
    "INSERT INTO grade (strain_id, domain, criterion_grades, final_grade, grader_ids, "
    "adjudicator_id, rubric_version, kb_version, pmids) VALUES ('lgg', 'D1', "
    '\'{"design":"A","sample_size":"A","consistency":"A","relevance":"A",'
    '"specificity":"A","population":"A"}\', \'A\', :graders, :adj, \'1.1\', \'0.9.0\', :pmids)'
)


def test_grade_rules(conn, rejects):
    p = ["111"]
    rejects(conn, GRADE, graders=["r1", "r3"], adj="r1", pmids=p)  # 평가자 = 조정자
    rejects(conn, GRADE, graders=["r1", "r1"], adj=None, pmids=p)
    rejects(conn, GRADE, graders=["r1", "r3"], adj="r2", pmids=[])  # AC-3.1 PMID 없음
    conn.execute(sa.text(GRADE), {"graders": ["r1", "r3"], "adj": "r2", "pmids": p})
    rejects(conn, GRADE, graders=["r1", "r3"], adj=None, pmids=p)  # is_current 중복
    rejects(conn, "UPDATE grade SET final_grade = 'B'")
    rejects(conn, "DELETE FROM grade")
    conn.execute(sa.text("UPDATE grade SET is_current = false"))
    conn.execute(sa.text(GRADE), {"graders": ["r1", "r3"], "adj": None, "pmids": p})


def test_warning_rejects_dur_citation(conn, rejects):
    rejects(
        conn,
        "INSERT INTO warning (id, rule_id, text, source_ref, citation_type, citation_title, "
        "citation_checked_at, citation_attribution) "
        "VALUES ('w1', 'SW-1', 't', 'ref', 'dur', 't', '2026-12-09', 'a')",
    )
