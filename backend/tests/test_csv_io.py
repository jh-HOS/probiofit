"""후보 CSV 내보내기·가져오기(C6): 왕복 동일, status·reviewer만 반영, 나머지 거절."""

import csv
import io

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from probiofit_backend.api import create_app

SEED = [
    "INSERT INTO strain (id, genus, species, display_name) "
    "VALUES ('lgg', 'Lacticaseibacillus', 'rhamnosus', 'LGG')",
    "INSERT INTO publication (pmid, title, journal, year, design, population) "
    "VALUES ('123', 't', 'j', 2020, 'rct', 'adults')",
    "INSERT INTO evidence_link (strain_id, pmid, domain, strain_specificity, direction, "
    "outcome_level, population_pregnant, provenance) "
    "VALUES ('lgg', '123', 'D1', 'strain', 'benefit', 'primary', false, 'manual')",
    "INSERT INTO product (report_no, name, company, chng_dt, strain_id_token_present) "
    "VALUES ('2020001', 'p', 'c', '2026-01-01', false)",
    "INSERT INTO product_strain_link (product_id, strain_id, match_level, source, "
    "matched_source_string, candidate_score) VALUES ('2020001', 'lgg', 'L2', "
    "'trgm_candidate', '락토바실러스 \"GG\", 람노서스', 0.5151515)",
    "INSERT INTO wgo_seed_row (strain_text, cited_pmids) "
    "VALUES ('LGG, ATCC 53103', '{123,456}'), ('BB-12', '{}')",
]
CLEAN = (
    "TRUNCATE evidence_link, product_strain_link, wgo_seed_row, product, publication, "
    "strain CASCADE"
)


@pytest.fixture
def api(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    with eng.begin() as c:
        for q in SEED:
            c.execute(sa.text(q))
    yield TestClient(create_app(eng), base_url="http://localhost")
    with eng.begin() as c:
        c.execute(sa.text(CLEAN))
    eng.dispose()


TABLES = ["evidence_link", "product_strain_link", "wgo_seed_row"]


def rows(api, table):
    res = api.get(f"/csv/{table}")
    assert res.status_code == 200 and res.content.startswith(b"\xef\xbb\xbf")
    return list(csv.DictReader(io.StringIO(res.content.decode("utf-8-sig"), newline="")))


def to_csv(rs):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rs[0]), lineterminator="\r\n")
    w.writeheader()
    w.writerows(rs)
    return buf.getvalue().encode("utf-8")


def post(api, table, body):
    return api.post(f"/csv/{table}", content=body, headers={"content-type": "text/csv"})


@pytest.mark.parametrize("table", TABLES)
def test_round_trip_is_identical(api, table):
    before = api.get(f"/csv/{table}").content
    assert post(api, table, before).json() == {"rows": len(rows(api, table)), "changed": 0}
    assert api.get(f"/csv/{table}").content == before


def test_export_escapes_text_and_arrays(api):
    link = rows(api, "product_strain_link")[0]
    assert link["matched_source_string"] == '락토바실러스 "GG", 람노서스'
    assert link["reviewer"] == "" and link["publishable"] == "false"
    assert [r["cited_pmids"] for r in rows(api, "wgo_seed_row")] == ['["123", "456"]', "[]"]


def test_status_change_applies_like_patch(api):
    rs = rows(api, "product_strain_link")
    rs[0].update(status="approved", reviewer="r3")
    assert post(api, "product_strain_link", to_csv(rs)).json()["changed"] == 1
    after = rows(api, "product_strain_link")[0]
    assert after["status"] == "approved" and after["reviewer"] == "r3" and after["reviewed_at"]
    after.update(status="pending")  # 되돌리면 검수 기록 해제(PATCH와 같음)
    post(api, "product_strain_link", to_csv([after]))
    back = rows(api, "product_strain_link")[0]
    assert (back["status"], back["reviewer"], back["reviewed_at"]) == ("pending", "", "")


def test_table_without_reviewer_column(api):
    rs = rows(api, "evidence_link")
    rs[0]["status"] = "rejected"
    assert post(api, "evidence_link", to_csv(rs)).status_code == 200
    assert rows(api, "evidence_link")[0]["status"] == "rejected"


def edited(api, table, **over):
    rs = rows(api, table)
    rs[0].update(over)
    return to_csv(rs)


@pytest.mark.parametrize(
    "table, over, msg",
    [
        ("wgo_seed_row", {"strain_text": "바뀜"}, "수정 불가 열 변경 strain_text"),
        ("wgo_seed_row", {"id": "999999"}, "없음"),
        ("wgo_seed_row", {"status": "approved"}, "reviewer가 필요"),
        ("evidence_link", {"status": "done"}, "Input should be"),
        ("product_strain_link", {"reviewed_at": "2026-01-01T00:00:00+00:00"}, "reviewed_at"),
    ],
)  # fmt: skip
def test_rejects_whole_file(api, table, over, msg):
    before = api.get(f"/csv/{table}").content
    rs = rows(api, table)
    if table == "wgo_seed_row":  # 정상 변경 1행을 섞어도 전부 거절되는지
        rs[1].update(status="rejected", reviewer="r3")
    rs[0].update(over)
    res = post(api, table, to_csv(rs))
    assert res.status_code == 422 and msg in str(res.json()["detail"])
    assert api.get(f"/csv/{table}").content == before


@pytest.mark.parametrize(
    "body, msg",
    [
        (b"id,status\r\n1,pending\r\n", "헤더는"),
        ("﻿id,strain_text,normalized_strain_id,mapped_domain,cited_pmids,status,reviewer\r\n"
         "1,x\r\n".encode(), "열 개수"),
        ("가".encode("cp949"), "UTF-8"),
    ],
)  # fmt: skip
def test_rejects_malformed(api, body, msg):
    res = post(api, "wgo_seed_row", body)
    assert res.status_code == 422 and msg in str(res.json()["detail"])


def test_duplicate_id_and_unknown_table(api):
    rs = rows(api, "wgo_seed_row")
    res = post(api, "wgo_seed_row", to_csv([rs[0], rs[0]]))
    assert res.status_code == 422 and "중복" in str(res.json()["detail"])
    assert api.get("/csv/strain").status_code == 422
