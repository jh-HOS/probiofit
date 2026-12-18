"""등급 레코드 API(C2): 2인 평가 → 조정, 평가자 ≠ 조정자, 결합값 일치, append-only."""

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from probiofit_backend.api import create_app

GRADES = {
    "design": "A",
    "sample_size": "B",
    "consistency": "A",
    "relevance": "A",
    "specificity": "A",
    "population": "A",
}


@pytest.fixture
def api(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    with eng.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO strain (id, genus, species, display_name) "
                "VALUES ('lgg', 'Lacticaseibacillus', 'rhamnosus', 'LGG'), "
                "('bb12', 'Bifidobacterium', 'animalis', 'BB-12')"
            )
        )
        c.execute(
            sa.text(
                "INSERT INTO publication (pmid, title, journal, year, design, population) "
                "VALUES ('111', 't', 'j', 2020, 'rct', 'adults')"
            )
        )
    yield TestClient(create_app(eng), base_url="http://localhost")
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE grade_assessment, grade, publication, strain CASCADE"))
    eng.dispose()


def _assess(api, grader, strain="lgg", domain="D1", **grades):
    body = {
        "strain_id": strain,
        "domain": domain,
        "grader_id": grader,
        "criterion_grades": {**GRADES, **grades},
    }
    r = api.post("/grades/assessments", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _adjudicate(api, ids, **over):
    body = {
        "assessment_ids": ids,
        "adjudicator_id": "r2",
        "criterion_grades": GRADES,
        "pmids": ["111"],
        "rationale": "표본 크기 B",
        "kb_version": "0.9.0",
        **over,
    }
    return api.post("/grades", json=body)


def test_two_graders_then_adjudicator(api):
    ids = [_assess(api, "r3"), _assess(api, "r5", sample_size="C")]
    r = _adjudicate(api, ids)
    assert r.status_code == 201, r.text
    g = r.json()
    assert (g["final_grade"], g["grader_ids"], g["adjudicator_id"]) == ("B", ["r3", "r5"], "r2")
    assert g["rubric_version"] == "1.1" and g["is_current"] and g["pmids"] == ["111"]
    detail = api.get(f"/grades/{g['id']}").json()
    assert [a["grader_id"] for a in detail["assessments"]] == ["r3", "r5"]
    assert detail["assessments"][1]["criterion_grades"]["sample_size"] == "C"  # 2인 값 보존
    assert api.get("/grades/assessments", params={"open_only": True}).json() == []


def test_one_open_assessment_per_grader(api):
    _assess(api, "r3")
    body = {"strain_id": "lgg", "domain": "D1", "grader_id": "r3", "criterion_grades": GRADES}
    assert api.post("/grades/assessments", json=body).status_code == 409


@pytest.mark.parametrize("adjudicator", ["r3", " r5 "])
def test_adjudicator_must_not_be_grader(api, adjudicator):
    r = _adjudicate(api, [_assess(api, "r3"), _assess(api, "r5")], adjudicator_id=adjudicator)
    assert r.status_code == 422 and "조정자는 평가자가 아니어야" in r.json()["detail"]


def test_assessments_must_share_strain_domain(api):
    r = _adjudicate(api, [_assess(api, "r3"), _assess(api, "r5", domain="D2")])
    assert r.status_code == 422 and "(균주, 도메인)" in r.json()["detail"]


@pytest.mark.parametrize(
    ("over", "status", "match"),
    [
        ({"final_grade": "A"}, 422, "결합값 B"),
        ({"caps_applied": ["species_only"], "final_grade": "B"}, 422, "결합값 C"),
        ({"pmids": []}, 422, "PMID가 1개 이상"),
        ({"pmids": ["999"]}, 422, "publication에 없는 PMID"),
        ({"rationale": "  "}, 422, None),
        ({"caps_applied": ["sponsored"]}, 422, None),
        ({"criterion_grades": {**GRADES, "sponsor": "A"}}, 422, None),
    ],
)
def test_adjudication_rejects(api, over, status, match):
    ids = [_assess(api, "r3"), _assess(api, "r5")]
    r = _adjudicate(api, ids, **over)
    assert r.status_code == status
    if match:
        assert match in r.json()["detail"]
    assert api.get("/grades").json() == []


def test_insufficient_needs_no_pmid_and_caps_apply(api):
    ids = [_assess(api, "r3"), _assess(api, "r5")]
    cg = {**GRADES, "design": "insufficient"}
    r = _adjudicate(api, ids, criterion_grades=cg, pmids=[])
    assert r.status_code == 201 and r.json()["final_grade"] == "insufficient"
    ids = [_assess(api, "r3", strain="bb12"), _assess(api, "r5", strain="bb12")]
    r = _adjudicate(api, ids, caps_applied=["multi_strain"])
    assert r.status_code == 201 and r.json()["final_grade"] == "C"


def test_regrade_appends_and_keeps_history(api):
    first = _adjudicate(api, [_assess(api, "r3"), _assess(api, "r5")]).json()
    used = _adjudicate(api, [_assess(api, "r1"), _assess(api, "r4")])
    second = used.json()
    assert used.status_code == 201
    current = api.get("/grades", params={"strain_id": "lgg"}).json()
    assert [g["id"] for g in current] == [second["id"]]
    history = api.get("/grades", params={"strain_id": "lgg", "current_only": False}).json()
    assert [(g["id"], g["is_current"]) for g in history] == [
        (first["id"], False),
        (second["id"], True),
    ]
    reuse = _adjudicate(
        api, [a["id"] for a in api.get(f"/grades/{first['id']}").json()["assessments"]]
    )
    assert reuse.status_code == 409


def test_unknown_assessment_and_grade(api):
    assert _adjudicate(api, [_assess(api, "r3"), 999999]).status_code == 404
    assert api.get("/grades/999999").status_code == 404


def test_assessment_rows_are_append_only(api, db_url, rejects):
    aid = _assess(api, "r3")
    eng = sa.create_engine(db_url)
    with eng.connect() as c, c.begin():
        rejects(c, "UPDATE grade_assessment SET note = 'x' WHERE id = :i", i=aid)
        rejects(c, "DELETE FROM grade_assessment WHERE id = :i", i=aid)
    eng.dispose()
