"""상태 파일 편집 API(D7): 켜기 시도 차단, 끄기·되돌리기 허용, 파일은 쓰지 않음."""

import json

import pytest
from fastapi.testclient import TestClient
from probiofit_backend import status_validate
from probiofit_backend.api import create_app

OK = {"schema_version": "0", "halted": False, "product_match_disabled": False, "notice": None}


@pytest.fixture
def published(tmp_path, monkeypatch):
    path = tmp_path / "status.json"
    path.write_text(json.dumps(OK), encoding="utf-8")
    monkeypatch.setattr(status_validate, "PUBLISHED", path)
    return path


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROBIOFIT_CHANNELS_DIR", str(tmp_path / "channels"))
    return TestClient(create_app(admin_dir=tmp_path / "none"), base_url="http://localhost")


@pytest.mark.parametrize(
    "key", ["product_match_enabled", "feature_product_match", "enable", "resume_at"]
)
def test_enable_attempt_is_blocked(client, published, key):
    before = published.read_text(encoding="utf-8")
    r = client.post("/status-file/check", json={**OK, key: True})
    assert r.status_code == 422
    assert f"켜기 시도 차단: '{key}'" in r.json()["detail"]
    assert published.read_text(encoding="utf-8") == before  # 어떤 경우에도 파일을 쓰지 않는다


def test_schema_violation_is_rejected(client, published):
    r = client.post("/status-file/check", json={**OK, "halted": "yes", "notice": "가" * 201})
    assert r.status_code == 422
    assert "halted" in r.json()["detail"] and "notice" in r.json()["detail"]
    assert client.post("/status-file/check", json=[OK]).status_code == 422  # 객체가 아님


def test_turning_off_returns_content_and_changes(client, published):
    r = client.post(
        "/status-file/check",
        json={"notice": "점검 중입니다", "product_match_disabled": True, "halted": True,
              "schema_version": "0"},
    )  # fmt: skip
    assert r.status_code == 200
    body = r.json()
    assert body["path"] == "web/public/status.json"
    assert list(json.loads(body["content"])) == list(OK)  # 키 순서 고정
    assert body["content"].endswith("}\n")
    assert [c["field"] for c in body["changes"]] == ["halted", "product_match_disabled", "notice"]
    assert body["changes"][0] == {"field": "halted", "from": False, "to": True}
    assert json.loads(published.read_text(encoding="utf-8")) == OK


def test_lifting_halt_is_allowed(client, published):
    """false로 되돌리기는 빌드 상태로 복귀일 뿐 켜기가 아니다(E4 사용자 결정)."""
    published.write_text(json.dumps({**OK, "halted": True}), encoding="utf-8")
    r = client.post("/status-file/check", json=OK)
    assert r.status_code == 200
    assert r.json()["changes"] == [{"field": "halted", "from": True, "to": False}]


def test_unchanged_has_no_changes(client, published):
    assert client.post("/status-file/check", json=OK).json()["changes"] == []


def test_get_current_and_build_flags(client, published, tmp_path):
    web = tmp_path / "channels" / "web"
    web.mkdir(parents=True)
    (web / "build-manifest.json").write_text(
        json.dumps({"channel": "web", "kb_version": "0.1.0", "feature_product_match": False,
                    "source_commit": None}),
        encoding="utf-8",
    )  # fmt: skip
    body = client.get("/status-file").json()
    assert body["current"] == OK and body["errors"] == []
    assert body["builds"]["web"]["feature_product_match"] is False
    assert body["builds"]["web"]["mode"] == "dev"
    assert body["builds"]["ios"] is None


def test_invalid_published_file_is_reported(client, published):
    published.write_text(json.dumps({**OK, "product_match_enabled": True}), encoding="utf-8")
    body = client.get("/status-file").json()
    assert body["current"] is None and body["errors"]
    r = client.post("/status-file/check", json=OK)  # 발행본이 깨져도 고치는 PR은 만들 수 있다
    assert r.status_code == 200 and len(r.json()["changes"]) == 3
    assert r.json()["current_errors"]  # 깨진 발행본이라는 사실을 검사 결과에도 담는다


@pytest.mark.parametrize(
    "patch",
    [
        {"halted": "Additional properties"},
        {"product_match_disabled": {"Additional properties": 1}},
        {"notice": "Additional properties" + "x" * 300},
        {"notice": "   "},
        {"notice": " 점검 "},
    ],
)
def test_values_cannot_smuggle_past_the_check(client, published, patch):
    """오류 메시지 문구를 값에 넣어도, 공백 공지도 통과하지 못한다(리뷰 HIGH 회귀)."""
    assert client.post("/status-file/check", json={**OK, **patch}).status_code == 422
