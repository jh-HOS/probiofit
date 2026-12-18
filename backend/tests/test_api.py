"""내부 큐레이션 API(C1): 외부 바인딩 없음, Host 검사, 후보 status 편집. fixture는 conftest.py."""

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from probiofit_backend.api import create_app, is_loopback, serve


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.0.10", "example.com", ""])
def test_serve_refuses_external_bind(host):
    with pytest.raises(SystemExit, match="외부 바인딩 금지"):
        serve(host)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "127.0.0.2"])
def test_loopback_hosts(host):
    assert is_loopback(host)


def test_no_publish_endpoint():
    paths = set(create_app().openapi()["paths"])
    assert "/grades" in paths  # 포함된 라우터까지 본다
    assert not {p for p in paths if "publish" in p or "release" in p}


def test_rejects_foreign_host_header():
    client = TestClient(create_app(), base_url="http://evil.example")
    assert client.get("/health").status_code == 400
    assert TestClient(create_app(), base_url="http://127.0.0.1").get("/health").json() == {
        "status": "ok"
    }


def test_serves_admin_build_same_origin(tmp_path):
    (tmp_path / "index.html").write_text("<p>admin</p>", encoding="utf-8")
    client = TestClient(create_app(admin_dir=tmp_path), base_url="http://127.0.0.1")
    assert client.get("/admin/").text == "<p>admin</p>"
    assert (
        TestClient(create_app(admin_dir=tmp_path / "none"), base_url="http://127.0.0.1")
        .get("/admin/")
        .status_code
        == 404
    )


@pytest.fixture
def api(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    with eng.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO strain (id, genus, species, display_name) "
                "VALUES ('lgg', 'Lacticaseibacillus', 'rhamnosus', 'LGG')"
            )
        )
        c.execute(
            sa.text(
                "INSERT INTO product (report_no, name, company, chng_dt, strain_id_token_present) "
                "VALUES ('2020001', 'p', 'c', '2026-01-01', false)"
            )
        )
        c.execute(
            sa.text(
                "INSERT INTO product_strain_link (product_id, strain_id, match_level, source) "
                "VALUES ('2020001', 'lgg', 'L2', 'trgm_candidate')"
            )
        )
        c.execute(sa.text("INSERT INTO wgo_seed_row (strain_text) VALUES ('LGG'), ('BB-12')"))
    yield TestClient(create_app(eng), base_url="http://localhost")
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE product_strain_link, wgo_seed_row, product, strain CASCADE"))
    eng.dispose()


def test_list_filters_by_status(api):
    rows = api.get("/candidates/wgo_seed_row", params={"status": "pending"}).json()
    assert [r["strain_text"] for r in rows] == ["LGG", "BB-12"]
    assert api.get("/candidates/wgo_seed_row", params={"status": "approved"}).json() == []
    assert api.get("/candidates/strain").status_code == 422  # 후보 테이블 아님


def test_approve_records_reviewer_then_revert(api):
    link_id = api.get("/candidates/product_strain_link").json()[0]["id"]
    res = api.patch(
        f"/candidates/product_strain_link/{link_id}", json={"status": "approved", "reviewer": "r3"}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "approved" and body["reviewer"] == "r3" and body["reviewed_at"]

    back = api.patch(f"/candidates/product_strain_link/{link_id}", json={"status": "pending"})
    assert back.json()["reviewer"] is None and back.json()["reviewed_at"] is None


def test_decision_requires_reviewer(api):
    row_id = api.get("/candidates/wgo_seed_row").json()[0]["id"]
    res = api.patch(f"/candidates/wgo_seed_row/{row_id}", json={"status": "rejected"})
    assert res.status_code == 422


def test_unknown_row_404(api):
    res = api.patch("/candidates/wgo_seed_row/999999", json={"status": "pending"})
    assert res.status_code == 404
