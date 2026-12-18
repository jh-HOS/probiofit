"""검수 보조 API(C7): 변경 전후 diff와 골든 시나리오 미리보기(TS 엔진 브리지) 스냅숏.

스냅숏 갱신: UPDATE_SNAPSHOTS=1 uv run pytest backend/tests/test_review.py
"""

import copy
import json
import os
import shutil
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi import HTTPException
from fastapi.testclient import TestClient
from probiofit_backend.api import create_app
from probiofit_backend.review import apply_drafts, load_base_kb

SNAP = Path(__file__).parent / "snapshots"
FAKE_ENGINE = Path(__file__).parent / "fixtures" / "fake_engine.mjs"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node 없음")


def match_snapshot(name: str, value) -> None:
    path = SNAP / f"{name}.json"
    text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        path.write_text(text, encoding="utf-8", newline="\n")
    assert path.exists(), f"스냅숏 없음: {path.name}(UPDATE_SNAPSHOTS=1로 생성)"
    assert json.loads(text) == json.loads(path.read_text(encoding="utf-8"))


def base_approval() -> dict:
    return copy.deepcopy(load_base_kb()["approvals"][0])  # appr-notified-lrh


def d(i, section, key, action="upsert", payload=None, status="draft"):
    return {"id": i, "section": section, "entity_key": key, "action": action,
            "payload": payload, "status": status}  # fmt: skip


def test_apply_drafts_does_not_touch_base():
    base = load_base_kb()
    snapshot = copy.deepcopy(base)
    after, changes = apply_drafts(
        base, [d(1, "approvals", "appr-notified-lrh", payload=base_approval())]
    )
    assert base == snapshot
    assert after == base  # 같은 값으로 upsert
    assert changes[0]["kind"] == "unchanged" and changes[0]["fields"] == []


@pytest.mark.parametrize(
    ("drafts", "code"),
    [
        ([d(1, "strains", "x", "delete"), d(2, "strains", "x", "delete")], 409),  # 같은 대상
        ([d(1, "strains", "nope", "delete")], 409),  # 삭제 대상 없음
        ([d(1, "approvals", "appr-other", payload=base_approval())], 422),  # payload 키 불일치
    ],
)
def test_apply_drafts_rejects(drafts, code):
    with pytest.raises(HTTPException) as err:
        apply_drafts(load_base_kb(), drafts)
    assert err.value.status_code == code


@pytest.fixture
def client(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield TestClient(create_app(eng), base_url="http://localhost")
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE draft_event, draft CASCADE"))
    eng.dispose()


@pytest.fixture
def draft_ids(client):
    """인정 이름 수정 + 인정 추가 + 인정 삭제. 첫 초안만 검수 요청 상태."""
    edited = {**base_approval(), "ingredient_name": "수정된 예제 원료명"}
    added = {**base_approval(), "id": "appr-new", "domains": ["D1"]}
    bodies = [
        {"section": "approvals", "entity_key": "appr-notified-lrh", "action": "upsert",
         "payload": edited},
        {"section": "approvals", "entity_key": "appr-new", "action": "upsert", "payload": added},
        {"section": "approvals", "entity_key": "appr-notified-lac", "action": "delete"},
    ]  # fmt: skip
    ids = [client.post("/drafts", json={**b, "author": "r2"}).json()["id"] for b in bodies]
    client.post(f"/drafts/{ids[0]}/transitions", json={"to": "in_review", "actor": "r2"})
    return ids


def test_diff_snapshot(client, draft_ids):
    r = client.post("/review/diff", json={"draft_ids": draft_ids})
    assert r.status_code == 200
    body = r.json()
    for ch, i in zip(body["changes"], draft_ids, strict=True):
        assert ch.pop("draft_id") == i  # DB id는 실행마다 달라 스냅숏에서 뺀다
    assert [c["kind"] for c in body["changes"]] == ["changed", "added", "removed"]
    match_snapshot("review_diff", body)


def test_diff_rejects_missing_and_withdrawn(client, draft_ids):
    assert client.post("/review/diff", json={"draft_ids": [999999]}).status_code == 404
    client.post(f"/drafts/{draft_ids[1]}/transitions", json={"to": "withdrawn", "actor": "r2"})
    assert client.post("/review/diff", json={"draft_ids": draft_ids}).status_code == 409


SCENARIOS = [{"id": "d1", "input": {"domains": ["D1"]}}, {"id": "d2", "input": {"domains": ["D2"]}}]


@needs_node
def test_preview_snapshot_with_engine_double(client, draft_ids, monkeypatch):
    monkeypatch.setenv("PROBIOFIT_ENGINE_MODULE", str(FAKE_ENGINE))
    r = client.post("/review/preview", json={"draft_ids": draft_ids, "scenarios": SCENARIOS})
    assert r.status_code == 200
    body = r.json()
    assert body["base_digest"] != body["after_digest"]
    assert [x["changed"] for x in body["results"]] == [True, False]
    match_snapshot("review_preview", body)


ADULT = {
    "age_gate": "adult", "age": 35, "sex": "female", "pregnancy": "none", "diagnoses": [],
    "domains": ["D1"], "diet": [], "medications": [],
    "safety": {k: False for k in ("immunocompromised", "central_line", "hospitalized_or_acute",
                                  "short_bowel", "heart_valve", "recent_surgery")},
}  # fmt: skip
REAL_SCENARIOS = [
    {"id": "p-d1", "input": ADULT},
    {"id": "hs-4", "input": {**ADULT, "safety": {**ADULT["safety"], "short_bowel": True}}},
]


@needs_node
def test_preview_snapshot_with_real_engine(client, draft_ids):
    """실제 TS 엔진(F4 recommend). 예제 KB 균주는 candidate라 not_verified로 제외된다."""
    r = client.post("/review/preview", json={"draft_ids": draft_ids, "scenarios": REAL_SCENARIOS})
    assert r.status_code == 200
    body = r.json()
    assert [x["before"]["status"] for x in body["results"]] == ["ok", "hard_stop"]
    match_snapshot("review_preview_engine", body)


@needs_node
def test_preview_engine_without_recommend_is_501(client, draft_ids, monkeypatch, tmp_path):
    old = tmp_path / "old_engine.mjs"
    old.write_text('export const ENGINE_VERSION = "0.0.0";\n', encoding="utf-8")
    monkeypatch.setenv("PROBIOFIT_ENGINE_MODULE", str(old))
    r = client.post("/review/preview", json={"draft_ids": draft_ids, "scenarios": SCENARIOS})
    assert r.status_code == 501
    assert r.json()["detail"] == {"code": "engine_not_ready", "engine_version": "0.0.0"}


def test_preview_without_scenarios_needs_golden(client, draft_ids, monkeypatch, tmp_path):
    monkeypatch.setenv("PROBIOFIT_GOLDEN", str(tmp_path / "none.json"))
    r = client.post("/review/preview", json={"draft_ids": draft_ids})
    assert r.status_code == 422


@needs_node
def test_preview_broken_engine_output_is_502(client, draft_ids, monkeypatch, tmp_path):
    bad = tmp_path / "bad_engine.mjs"
    bad.write_text("export function recommend() { return 1n; }\n", encoding="utf-8")  # BigInt
    monkeypatch.setenv("PROBIOFIT_ENGINE_MODULE", str(bad))
    r = client.post("/review/preview", json={"draft_ids": draft_ids, "scenarios": SCENARIOS})
    assert r.status_code == 502
