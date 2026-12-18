"""지식베이스 조회 API(D2): 균주 검색, 균주 1건 + 초안 상태, 쓰기 경로 없음."""

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from probiofit_backend.api import create_app


def test_strains_api_is_read_only():
    ops = create_app().openapi()["paths"]
    strain_methods = {m for p, o in ops.items() if p.startswith("/strains") for m in o}
    assert strain_methods == {"get"}


@pytest.fixture
def client(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    with eng.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO strain (id, genus, species, strain_designation, "
                "culture_collection_tokens, former_names, display_name) VALUES "
                "('lgg', 'Lacticaseibacillus', 'rhamnosus', 'GG', '{ATCC 53103}', "
                "'{Lactobacillus rhamnosus}', 'L. rhamnosus GG'), "
                "('bb12', 'Bifidobacterium', 'animalis', 'BB-12', '{}', '{}', 'B. animalis BB-12')"
            )
        )
    yield TestClient(create_app(eng), base_url="http://localhost")
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE draft_event, draft, strain CASCADE"))
    eng.dispose()


@pytest.mark.parametrize(
    ("q", "ids"),
    [
        ("", ["bb12", "lgg"]),
        ("atcc 53103", ["lgg"]),  # 기탁 번호
        ("LACTOBACILLUS", ["lgg"]),  # 이전 학명, 대소문자 무시
        ("bifidobacterium animalis", ["bb12"]),  # 학명
        ("%", []),  # 와일드카드는 글자 그대로
    ],
)
def test_search(client, q, ids):
    r = client.get("/strains", params={"q": q})
    assert r.status_code == 200
    assert [s["id"] for s in r.json()] == ids


def test_detail_with_drafts_latest_first(client):
    assert client.get("/strains/nope").status_code == 404
    strain = client.get("/strains/lgg").json()["strain"]
    for name in ("LGG v1", "LGG v2"):
        body = {"section": "strains", "entity_key": "lgg", "action": "upsert",
                "payload": {**strain, "display_name": name}, "author": "r5"}  # fmt: skip
        assert client.post("/drafts", json=body).status_code == 201
    d = client.get("/strains/lgg").json()
    assert d["strain"]["culture_collection_tokens"] == ["ATCC 53103"]
    assert [x["payload"]["display_name"] for x in d["drafts"]] == ["LGG v2", "LGG v1"]
    assert {x["status"] for x in d["drafts"]} == {"draft"}


def test_new_strain_draft_visible_before_publish(client):
    strain = client.get("/strains/lgg").json()["strain"]
    body = {
        "section": "strains",
        "entity_key": "new1",
        "action": "upsert",
        "payload": {**strain, "id": "new1", "display_name": "신규"},
        "author": "r5",
    }
    assert client.post("/drafts", json=body).status_code == 201
    d = client.get("/strains/new1").json()
    assert d["strain"] is None and len(d["drafts"]) == 1
