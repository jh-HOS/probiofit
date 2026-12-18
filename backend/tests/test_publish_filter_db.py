"""발행 필터 CLI와 DB 등록부(B12). PROBIOFIT_TEST_ADMIN_URL이 없으면 건너뛴다."""

import json
from pathlib import Path

from alembic import command
from probiofit_backend.publish_filter import (
    effective_mode,
    filter_kb,
    load_product_sources,
    load_registry,
    main,
)

FIXTURE = Path(__file__).parent / "fixtures" / "publish_filter_kb.json"


def test_db_registry_publishes_with_fixture_kb(
    head_conn, db_url, alembic_cfg, tmp_path, monkeypatch, capsys
):
    """현재 등록부: S3·S1·S4 기본 모드로 필터를 거쳐 발행되고, S5 인용 경고는 막힌다."""
    registry = load_registry(head_conn)
    assert effective_mode(registry["S3"]) == "names_ids_links"
    assert effective_mode(registry["S5"]) == "exclude"
    assert load_product_sources(head_conn) == {}
    kb = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert "publications" not in filter_kb(kb, registry)

    command.upgrade(alembic_cfg, "head")
    monkeypatch.setenv("DATABASE_URL", db_url)
    path, out_path = tmp_path / "kb.json", tmp_path / "out.json"
    kb["warnings"][0]["citation"]["type"] = "pubmed"
    path.write_text(json.dumps(kb, ensure_ascii=False), encoding="utf-8")
    assert main([str(path)]) == 1
    assert "인용 소스 S5가 exclude" in capsys.readouterr().err

    kb["warnings"][0]["citation"]["type"] = "team_policy"
    path.write_text(json.dumps(kb, ensure_ascii=False), encoding="utf-8")
    assert main([str(path), "--out", str(out_path)]) == 0
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert out["schema_version"] == "1"
    assert "raw_material_text" not in json.dumps(out)
