"""제품 데이터 API(C8): 라벨 근거·표시 가능 상태·배지, 플래그 OFF면 KB에서 제외."""

import json
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from probiofit_backend.api import create_app
from probiofit_backend.kb_validate import validate_bytes
from probiofit_backend.products import NO_TOKEN_BADGE

EXAMPLE_KB = Path(__file__).resolve().parents[2] / "kb" / "examples" / "valid" / "minimal.kb.json"
OK = "'approved', 'r3', now()"


def test_products_api_is_read_only():
    ops = create_app().openapi()["paths"]
    assert {m for p, o in ops.items() if p.startswith("/products") for m in o} == {"get"}


@pytest.fixture
def client(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    with eng.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO strain (id, genus, species, strain_designation, "
                "culture_collection_tokens, former_names, display_name) VALUES "
                "('lrh-gg', 'Lacticaseibacillus', 'rhamnosus', 'GG', '{ATCC 53103}', '{}', 'LGG')"
            )
        )
        c.execute(
            sa.text(
                "INSERT INTO product (report_no, name, company, raw_material_text, chng_dt, "
                "strain_id_token_present) VALUES "
                "('2020-0001', '토큰 L1', '가사', 'LGG ATCC 53103', '2026-11-01', true), "
                "('2020-0002', '종 L2', '나사', 'L. rhamnosus', '2026-11-02', false), "
                "('2020-0003', '수작업 L1', '다사', 'L. rhamnosus', '2026-11-03', false), "
                "('2020-0004', 'L3 후보', '라사', 'rhamnosus?', '2026-11-04', false), "
                "('2020-0005', '연결 없음', '마사', NULL, '2026-11-05', false), "
                "('2020-0006', '비공개 L2', '바사', 'L. rhamnosus', '2026-11-06', false)"
            )
        )
        c.execute(
            sa.text(
                "INSERT INTO product_strain_link (product_id, strain_id, match_level, "
                "publishable, manual_source_url, matched_source_string, source, status, "
                "reviewer, reviewed_at) VALUES "
                f"('2020-0001', 'lrh-gg', 'L1', true, NULL, 'ATCC 53103', 'C003_token', {OK}), "
                "('2020-0002', 'lrh-gg', 'L2', false, NULL, NULL, 'C003_species', 'pending', "
                "NULL, NULL), "
                "('2020-0003', 'lrh-gg', 'L1', true, 'https://example.com/label', NULL, "
                f"'manual', {OK}), "
                # 승인된 L3도 KB에 들어가지 않는다(D-2, publishable은 0003 CHECK로 항상 false)
                "('2020-0004', 'lrh-gg', 'L3', false, 'https://example.com/l3', NULL, 'manual', "
                f"{OK}), "
                "('2020-0006', 'lrh-gg', 'L2', false, NULL, NULL, 'C003_species', 'pending', "
                "NULL, NULL)"
            )
        )
        # 종 일치 L2는 pending으로만 만들어지고(0012 트리거) 사람이 승인한다
        c.execute(
            sa.text(
                "UPDATE product_strain_link SET status = 'approved', reviewer = 'r3', "
                "reviewed_at = now(), publishable = (product_id = '2020-0002') "
                "WHERE source = 'C003_species'"
            )
        )
    yield TestClient(create_app(eng), base_url="http://localhost")
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE product_strain_link, product, strain CASCADE"))
    eng.dispose()


def test_display_state_and_badge(client):
    r = client.get("/products")
    assert r.status_code == 200
    got = {p["report_no"]: (p["displayable"], p["badge"], p["reasons"]) for p in r.json()}
    assert got == {
        "2020-0001": (True, None, []),  # 토큰 있음
        "2020-0002": (True, NO_TOKEN_BADGE, []),  # 토큰 없음, 수작업 L1 없음
        "2020-0003": (True, None, []),  # 수작업 L1이 배지를 없앤다
        "2020-0004": (False, NO_TOKEN_BADGE, ["승인·공개 가능한 L1/L2 연결 없음"]),
        "2020-0005": (False, NO_TOKEN_BADGE, ["균주 연결 없음"]),
        "2020-0006": (False, NO_TOKEN_BADGE, ["승인·공개 가능한 L1/L2 연결 없음"]),
    }
    one = client.get("/products/2020-0001").json()
    assert one["links"][0]["matched_source_string"] == "ATCC 53103"  # 라벨 근거


@pytest.mark.parametrize(
    ("params", "ids"),
    [
        ({"displayable": "true"}, ["2020-0001", "2020-0002", "2020-0003"]),
        ({"displayable": "false", "limit": 2}, ["2020-0004", "2020-0005"]),
        ({"q": "수작업"}, ["2020-0003"]),
        ({"q": "%"}, []),
    ],
)
def test_filters(client, params, ids):
    assert [p["report_no"] for p in client.get("/products", params=params).json()] == ids


def test_unknown_product_404(client):
    assert client.get("/products/9999-9999").status_code == 404


def test_flag_off_excludes_products_from_kb(client, monkeypatch):
    monkeypatch.delenv("FEATURE_PRODUCT_MATCH", raising=False)
    sec = client.get("/products/kb-section").json()
    assert sec == {"feature_product_match": False}
    kb = {**json.loads(EXAMPLE_KB.read_text(encoding="utf-8")), **sec}
    raw = json.dumps(kb, ensure_ascii=False).encode()
    assert validate_bytes(raw) == []
    assert b"product" not in raw.replace(b"feature_product_match", b"")  # AC-6.4


def test_flag_on_exports_only_displayable(client, monkeypatch):
    monkeypatch.setenv("FEATURE_PRODUCT_MATCH", "true")
    sec = client.get("/products/kb-section").json()
    assert [p["report_no"] for p in sec["products"]] == ["2020-0001", "2020-0002", "2020-0003"]
    assert {lk["match_level"] for lk in sec["product_strain_links"]} == {"L1", "L2"}
    assert "L3" not in json.dumps(sec)  # D-2: KB의 L3 0건
    assert all("raw_material_text" not in p for p in sec["products"])  # OQ-04 기본 대체안
    kb = {**json.loads(EXAMPLE_KB.read_text(encoding="utf-8")), **sec}
    assert validate_bytes(json.dumps(kb, ensure_ascii=False).encode()) == []
