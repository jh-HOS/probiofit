"""B5 WGO PMID 읽기 목록: 실제 CSV 검사, 적재·멱등, WGO 텍스트·등급 미복사, 잘못된 입력 거부."""

import pytest
import sqlalchemy as sa
from alembic import command
from probiofit_backend.seed_s2 import DEFAULT_CSV, SeedError, load, read_seed, validate

ROWS = read_seed(DEFAULT_CSV)


def test_real_seed_is_valid_d1_only():
    validate(ROWS)
    assert len(ROWS) == 38
    assert {r["mapped_domain"] for r in ROWS} == {"D1"}


def test_extra_wgo_text_column_is_rejected(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("pmid,mapped_domain,wgo_ref,wgo_evidence_level_text\n1,D1,67,2\n", "utf-8")
    with pytest.raises(SeedError, match="열은"):
        read_seed(p)


@pytest.mark.parametrize(
    ("rows", "msg"),
    [
        ([], "행이 없음"),
        ([{"pmid": "PMID1", "mapped_domain": "D1", "wgo_ref": "1"}], "형식"),
        ([{"pmid": "123\n", "mapped_domain": "D1", "wgo_ref": "1"}], "형식"),
        ([{"pmid": "1", "mapped_domain": "D1", "wgo_ref": "1"}] * 2, "중복"),
        ([{"pmid": "1", "mapped_domain": "none", "wgo_ref": "1"}], "D1~D4"),
    ],
)
def test_invalid_rows_are_rejected(rows, msg):
    with pytest.raises(SeedError, match=msg):
        validate(rows)


@pytest.fixture
def engine(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE wgo_seed_row"))
    eng.dispose()


def test_load_is_idempotent_and_copies_no_wgo_text_or_grade(engine):
    with engine.begin() as c:
        first = load(c, ROWS)
    with engine.begin() as c:
        again = load(c, ROWS)
        texts = c.execute(
            sa.text(
                "SELECT count(*) FROM wgo_seed_row WHERE strain_text IS NOT NULL "
                "OR indication_text IS NOT NULL OR wgo_evidence_level_text IS NOT NULL "
                "OR cardinality(cited_refs) > 0 OR status <> 'pending'"
            )
        ).scalar_one()
        grades = c.execute(sa.text("SELECT count(*) FROM grade")).scalar_one()
    assert first == {"input": 38, "inserted": 38, "reading_list_rows": 38}
    assert again == {"input": 38, "inserted": 0, "reading_list_rows": 38}
    assert (texts, grades) == (0, 0)


def test_db_rejects_wgo_text_on_reading_list_row(engine):
    with (
        pytest.raises(sa.exc.IntegrityError, match="wgo_seed_row_reading_list"),
        engine.begin() as c,
    ):
        c.execute(
            sa.text(
                "INSERT INTO wgo_seed_row (cited_pmids, wgo_evidence_level_text) "
                "VALUES (ARRAY['1'], '2')"
            )
        )


def test_load_requires_reading_list_mode(engine):
    with engine.begin() as c:
        c.execute(sa.text("UPDATE source_registry SET fallback_mode = 'none' WHERE source_id='S2'"))
    try:
        with pytest.raises(SeedError, match="reading_list_only"), engine.begin() as c:
            load(c, ROWS)
    finally:
        with engine.begin() as c:
            c.execute(
                sa.text(
                    "UPDATE source_registry SET fallback_mode = 'reading_list_only' "
                    "WHERE source_id = 'S2'"
                )
            )
