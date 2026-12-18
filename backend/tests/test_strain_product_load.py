"""개별인정 균주 시드와 C003 → product 적재: I-0040 대조, 멱등, 수작업 보존, 유산균 틀."""

import pytest
import sqlalchemy as sa
from probiofit_backend import product_load, seed_strains
from probiofit_backend.ingest_gate import store_raw
from probiofit_backend.seed_strains import SeedError, read_rows, validate

ROWS = read_rows(seed_strains.DEFAULT_CSV)


def c003(no, name, raw, updated="20251101"):
    return {
        "PRDLST_REPORT_NO": no,
        "PRDLST_NM": name,
        "BSSH_NM": "가업체",
        "RAWMTRL_NM": raw,
        "LAST_UPDT_DTM": updated,
    }


def test_real_seed_rows_are_well_formed():
    assert len(ROWS) == 29
    bnr = next(r for r in ROWS if r["id"] == "lga-bnr17")
    assert bnr["display"] == "Lactobacillus gasseri BNR17"
    assert bnr["recognition_nos"] == ["2014-5", "2017-6"]
    sub = next(r for r in ROWS if r["id"] == "lla-cab701")
    assert sub["display"] == "Lactococcus lactis subsp. lactis CAB701"


@pytest.mark.parametrize(
    ("i0040", "msg"),
    [
        ({"2014-5": ["Lactobacillus gasseri BNR18"]}, "BNR17 없음"),
        ({}, "인정 2014-5"),
        ({"2014-5": ["Lactobacillus plantarum BNR17"]}, "gasseri"),
    ],
)
def test_seed_must_match_collected_i0040_name(i0040, msg):
    row = next(r for r in ROWS if r["id"] == "lga-bnr17")
    one = [{**row, "recognition_nos": ["2014-5"]}]
    with pytest.raises(SeedError, match=msg):
        validate(one, i0040)


def test_duplicate_id_is_rejected():
    with pytest.raises(SeedError, match="id 중복"):
        validate([ROWS[0], ROWS[0]], {})


def test_strain_seed_is_idempotent_and_keeps_curated_status(head_conn):
    row = next(r for r in ROWS if r["id"] == "lga-bnr17")
    seed = [{**row, "recognition_nos": ["2014-5"]}]
    store_raw(
        head_conn,
        "S4",
        "2014-5",
        {"HF_FNCLTY_MTRAL_RCOGN_NO": "2014-5", "APLC_RAWMTRL_NM": "Lactobacillus gasseri BNR17"},
    )
    assert seed_strains.load(head_conn, seed)["inserted"] == 1
    head_conn.execute(sa.text("UPDATE strain SET kb_status = 'verified' WHERE id = 'lga-bnr17'"))
    assert seed_strains.load(head_conn, seed) == {
        "seed_rows": 1,
        "inserted": 0,
        "strain_total": 1,
    }
    got = head_conn.execute(
        sa.text("SELECT kb_status, display_name FROM strain WHERE id = 'lga-bnr17'")
    ).one()
    assert tuple(got) == ("verified", "Lactobacillus gasseri BNR17")


def test_product_load_frame_idempotent_and_manual_kept(head_conn):
    store_raw(head_conn, "S3", "2020-1", c003("2020-1", "유산균A", "Lactobacillus gasseri BNR17"))
    store_raw(head_conn, "S3", "2020-2", c003("2020-2", "비타민C", "비타민C, 정제수"))
    store_raw(head_conn, "S3", "2020-3", c003("2020-3", "프로바이오틱스B", "L. rhamnosus GG"))
    head_conn.execute(
        sa.text(
            "INSERT INTO product (report_no, name, company, chng_dt, source, "
            "strain_id_token_present) VALUES ('2020-3', '수작업', '나', '2026-01-01', "
            "'manual', false)"
        )
    )
    first = product_load.load(head_conn)
    assert (first["frame"], first["inserted"], first["token_present"]) == (2, 1, 1)
    assert product_load.load(head_conn)["inserted"] == product_load.load(head_conn)["updated"] == 0

    store_raw(
        head_conn,
        "S3",
        "2020-1",
        c003("2020-1", "유산균A 리뉴얼", "Lactobacillus gasseri BNR17", "20261201"),
    )
    assert product_load.load(head_conn)["updated"] == 1
    rows = head_conn.execute(
        sa.text("SELECT report_no, name, chng_dt::text, source FROM product ORDER BY report_no")
    ).all()
    assert [tuple(r) for r in rows] == [
        ("2020-1", "유산균A 리뉴얼", "2026-12-01", "C003"),
        ("2020-3", "수작업", "2026-01-01", "manual"),
    ]
