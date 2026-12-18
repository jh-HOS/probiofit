"""적재 게이트(SESSION_PLAN A4): 미확인·거부 소스 적재 거부. fixture는 conftest.py."""

import pytest
import sqlalchemy as sa
from probiofit_backend.ingest_gate import IngestDenied, check_ingest, store_raw


def _set(conn, source_id: str, ingest: str, note: str | None = None) -> None:
    conn.execute(
        sa.text(
            "UPDATE source_registry SET ingest_allowed = :i, evidence_note = :n "
            "WHERE source_id = :s"
        ),
        {"i": ingest, "n": note, "s": source_id},
    )


def test_seeded_registry(head_conn):
    rows = head_conn.execute(
        sa.text("SELECT source_id, ingest_allowed, fallback_mode FROM source_registry")
    ).all()
    got = {r.source_id: (r.ingest_allowed, r.fallback_mode) for r in rows}
    assert set(got) == {f"S{i}" for i in range(1, 12)}  # S11 I0030(0016)
    # S2는 L-S2 확인(0009)으로 restricted + evidence_note 범위, 나머지는 미확인.
    assert got.pop("S2") == ("restricted", "reading_list_only")
    assert all(ingest == "unverified" for ingest, _ in got.values())
    assert got["S1"][1] == "ids_links_only"
    assert got["S3"][1] == "names_ids_links"
    assert got["S4"][1] == "ids_links_only"
    assert got["S11"][1] == "exclude"


@pytest.mark.parametrize("source_id", ["S1", "S2", "S3", "S4", "S5"])
def test_unverified_required_sources_ingest(head_conn, source_id):
    check_ingest(head_conn, source_id)


@pytest.mark.parametrize("source_id", ["S6", "S7", "S8", "S9", "S10"])
def test_unverified_other_sources_rejected(head_conn, source_id):
    with pytest.raises(IngestDenied, match="unverified"):
        check_ingest(head_conn, source_id)


def test_unregistered_source_rejected(head_conn):
    with pytest.raises(IngestDenied, match="unregistered"):
        check_ingest(head_conn, "S99")


def test_denied_rejected_even_for_required(head_conn):
    _set(head_conn, "S3", "denied")
    with pytest.raises(IngestDenied, match="denied"):
        check_ingest(head_conn, "S3")


def test_restricted_needs_scope_note(head_conn):
    _set(head_conn, "S6", "restricted", "  ")
    with pytest.raises(IngestDenied, match="restricted"):
        check_ingest(head_conn, "S6")
    _set(head_conn, "S6", "restricted", "공공 영역, 팀 요약과 URL만")
    check_ingest(head_conn, "S6")


def test_confirmed_allows_any_registered(head_conn):
    _set(head_conn, "S7", "confirmed")
    check_ingest(head_conn, "S7")


def test_store_raw_idempotent(head_conn):
    assert store_raw(head_conn, "S3", "2020001", {"PRDLST_NM": "p", "n": 1})
    assert not store_raw(head_conn, "S3", "2020001", {"n": 1, "PRDLST_NM": "p"})
    assert store_raw(head_conn, "S3", "2020001", {"PRDLST_NM": "p", "n": 2})  # 내용 변경
    count = head_conn.execute(sa.text("SELECT count(*) FROM raw_record")).scalar_one()
    assert count == 2


def test_store_raw_rejects_gated_source(head_conn):
    with pytest.raises(IngestDenied):
        store_raw(head_conn, "S6", "x", {})


def test_trigger_blocks_direct_insert(head_conn, rejects):
    err = rejects(
        head_conn,
        "INSERT INTO raw_record (source_id, external_id, payload, content_sha256) "
        "VALUES ('S9', 'x', '{}', repeat('0', 64))",
    )
    assert "ingest denied" in err


def test_s6_s7_skipped_with_b11_record(head_conn):
    # B11(0013): 권한 미확인이라 건너뜀 기록만, 적재는 계속 거부.
    rows = head_conn.execute(
        sa.text(
            "SELECT source_id, ingest_allowed, fallback_mode, checked_by, checked_at::text, "
            "evidence_note "
            "FROM source_registry WHERE source_id IN ('S6', 'S7') ORDER BY source_id"
        )
    ).all()
    assert [(r.ingest_allowed, r.fallback_mode, r.checked_by) for r in rows] == [
        ("unverified", "exclude", "B11")
    ] * 2
    assert [r.checked_at for r in rows] == [None, "2026-12-10"]  # S6은 읽지 못해 미확인
    assert "403" in rows[0].evidence_note and "건너뜀" in rows[1].evidence_note
    for source_id in ("S6", "S7"):
        with pytest.raises(IngestDenied, match="unverified"):
            check_ingest(head_conn, source_id)
