"""초안·검수 상태 저장 API(C5): 초안 저장, 상태 전이, 작성자 ≠ 검수자, 이력, 발행 API 없음."""

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from probiofit_backend.api import create_app

FORBIDDEN = ("publish", "release", "approve", "merge", "deploy")


def test_no_publish_or_approve_endpoint():
    app = create_app()
    routes = {
        (path, method)
        for path, ops in app.openapi()["paths"].items()
        for method in ops
    }  # fmt: skip
    assert any(p.startswith("/drafts") for p, _ in routes)
    assert not [r for r in routes if any(w in r[0] for w in FORBIDDEN)]
    assert ("/drafts/{draft_id}", "delete") not in routes  # 초안·이력은 지우지 않는다


@pytest.fixture
def api(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield TestClient(create_app(eng), base_url="http://localhost"), eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE draft_event, draft CASCADE"))
    eng.dispose()


STRAIN = {
    "id": "lgg",
    "genus": "Lacticaseibacillus",
    "species": "rhamnosus",
    "subspecies": None,
    "strain_designation": None,
    "culture_collection_tokens": [],
    "former_names": [],
    "display_name": "LGG",
    "kb_status": "candidate",
    "contraindication_flags": [],
}


def _create(client, **over):
    body = {"section": "strains", "entity_key": "lgg", "action": "upsert",
            "payload": STRAIN, "author": "r3", **over}  # fmt: skip
    r = client.post("/drafts", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _move(client, did, to, actor, note=None):
    return client.post(f"/drafts/{did}/transitions", json={"to": to, "actor": actor, "note": note})


def test_draft_saved_and_reviewed_by_other(api):
    client, _ = api
    d = _create(client, note="별칭 추가")
    assert (d["status"], d["payload"], d["reviewer"]) == ("draft", STRAIN, None)
    edited = client.put(
        f"/drafts/{d['id']}/payload",
        json={"payload": {**STRAIN, "display_name": "LGG(ATCC 53103)"}, "actor": "r3"},
    )
    assert edited.status_code == 200 and edited.json()["payload"]["display_name"].startswith("LGG(")
    assert _move(client, d["id"], "in_review", "r3").status_code == 200
    r = _move(client, d["id"], "reviewed", "r2", "근거 확인")
    assert r.status_code == 200 and (r.json()["status"], r.json()["reviewer"]) == ("reviewed", "r2")
    detail = client.get(f"/drafts/{d['id']}").json()
    assert [(e["kind"], e["to_status"], e["actor"]) for e in detail["events"]] == [
        ("create", "draft", "r3"),
        ("edit", "draft", "r3"),
        ("transition", "in_review", "r3"),
        ("transition", "reviewed", "r2"),
    ]
    assert detail["events"][0]["payload"] == STRAIN  # 수정 전 값도 이력에 남는다


def test_author_cannot_review_own_draft(api):
    client, _ = api
    d = _create(client)
    _move(client, d["id"], "in_review", "r3")
    for to in ("reviewed", "changes_requested"):
        r = _move(client, d["id"], to, "r3")
        assert r.status_code == 422 and "작성자는" in r.json()["detail"]
    assert client.get(f"/drafts/{d['id']}").json()["status"] == "in_review"


def test_changes_requested_round_trip(api):
    client, _ = api
    d = _create(client)
    _move(client, d["id"], "in_review", "r3")
    assert _move(client, d["id"], "changes_requested", "r2", "PMID 누락").status_code == 200
    assert client.put(f"/drafts/{d['id']}/payload",
                      json={"payload": STRAIN, "actor": "r3"}).status_code == 200  # fmt: skip
    r = _move(client, d["id"], "in_review", "r3")
    assert r.status_code == 200 and r.json()["reviewer"] is None


@pytest.mark.parametrize(
    ("path", "to", "actor", "status"),
    [
        ([], "reviewed", "r2", 409),  # draft에서 바로 검수 완료 불가
        ([], "in_review", "r2", 422),  # 검수 요청은 작성자만
        ([("in_review", "r3"), ("reviewed", "r2")], "withdrawn", "r3", 409),  # 끝 상태
        ([("withdrawn", "r3")], "in_review", "r3", 409),
    ],
)
def test_illegal_transitions(api, path, to, actor, status):
    client, _ = api
    d = _create(client)
    for step_to, step_actor in path:
        assert _move(client, d["id"], step_to, step_actor).status_code == 200
    assert _move(client, d["id"], to, actor).status_code == status


def test_edit_rules(api):
    client, _ = api
    d = _create(client)
    assert client.put(f"/drafts/{d['id']}/payload",
                      json={"payload": STRAIN, "actor": "r2"}).status_code == 422  # fmt: skip
    _move(client, d["id"], "in_review", "r3")
    assert client.put(f"/drafts/{d['id']}/payload",
                      json={"payload": STRAIN, "actor": "r3"}).status_code == 409  # fmt: skip
    gone = _create(client, action="delete", payload=None)
    assert client.put(f"/drafts/{gone['id']}/payload",
                      json={"payload": STRAIN, "actor": "r3"}).status_code == 422  # fmt: skip


@pytest.mark.parametrize(
    "over",
    [
        {"action": "upsert", "payload": None},
        {"action": "delete", "payload": STRAIN},
        {"section": "status_file"},
        {"author": "  "},
        {"entity_key": ""},
    ],
)
def test_create_validation(api, over):
    client, _ = api
    body = {"section": "strains", "entity_key": "lgg", "action": "upsert",
            "payload": STRAIN, "author": "r3", **over}  # fmt: skip
    assert client.post("/drafts", json=body).status_code == 422


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"id": "lgg"}, "subspecies"),
        ({**STRAIN, "id": "LGG!"}, "$.id"),
        ({**STRAIN, "id": "other"}, "entity_key"),
    ],
)
def test_strain_schema_before_create_and_edit(api, payload, message):
    client, _ = api
    r = client.post(
        "/drafts",
        json={
            "section": "strains",
            "entity_key": "lgg",
            "action": "upsert",
            "author": "r3",
            "payload": payload,
        },
    )
    assert r.status_code == 422 and message in r.json()["detail"]
    assert client.get("/drafts").json() == []

    d = _create(client)
    path = f"/drafts/{d['id']}"
    before = client.get(path).json()
    r = client.put(f"{path}/payload", json={"actor": "r3", "payload": payload})
    assert r.status_code == 422 and message in r.json()["detail"]
    assert client.get(path).json() == before


def test_invalid_legacy_strain_can_be_returned_and_repaired(api):
    client, eng = api
    d = _create(client)
    did = d["id"]
    assert _move(client, did, "in_review", "r3").status_code == 200
    # 검증 도입 전에 검수 요청된 불완전한 초안을 재현한다.
    with eng.begin() as c:
        c.execute(sa.text("UPDATE draft SET payload = '{}' WHERE id = :id"), {"id": did})
    path = f"/drafts/{did}"
    before = client.get(path).json()
    assert _move(client, did, "reviewed", "r2").status_code == 422
    assert client.get(path).json() == before
    assert _move(client, did, "changes_requested", "r2").status_code == 200
    assert _move(client, did, "in_review", "r3").status_code == 422
    assert client.put(f"{path}/payload", json={"actor": "r3", "payload": STRAIN}).status_code == 200
    assert _move(client, did, "in_review", "r3").status_code == 200
    assert _move(client, did, "reviewed", "r2").status_code == 200


def test_list_filters_and_404(api):
    client, _ = api
    _create(client)
    _create(client, section="warnings", entity_key="hs-1", author="r1")
    assert [d["section"] for d in client.get("/drafts", params={"author": "r1"}).json()] == [
        "warnings"
    ]
    assert len(client.get("/drafts", params={"status": "draft"}).json()) == 2
    assert client.get("/drafts/999999").status_code == 404
    assert _move(client, 999999, "in_review", "r3").status_code == 404


def test_db_guards(api, rejects):
    client, eng = api
    d = _create(client)
    with eng.connect() as c, c.begin():
        rejects(c, "UPDATE draft_event SET note = 'x' WHERE draft_id = :i", i=d["id"])
        rejects(c, "DELETE FROM draft_event WHERE draft_id = :i", i=d["id"])
        rejects(
            c, "UPDATE draft SET status = 'reviewed', reviewer = author WHERE id = :i", i=d["id"]
        )
