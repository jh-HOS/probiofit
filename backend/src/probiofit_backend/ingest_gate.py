"""적재 게이트(PRD §4 서두 상태표, §4.4).

판정 규칙은 DB 함수 ingest_gate()(마이그레이션 0004)에만 있다. 수집 잡과 수동 CSV 시드는
적재 전에 check_ingest()를 부르고, raw_record에는 store_raw()로 넣는다. raw_record는
트리거로도 같은 함수를 검사하므로 이 모듈을 거치지 않은 INSERT도 거부된다.
"""

import hashlib
import json
from typing import Any

import sqlalchemy as sa


class IngestDenied(Exception):
    """source_registry가 적재를 허용하지 않는 소스."""


def check_ingest(conn: sa.Connection, source_id: str) -> None:
    reason = conn.execute(sa.text("SELECT ingest_gate(:s)"), {"s": source_id}).scalar_one()
    if reason is not None:
        raise IngestDenied(reason)


def canonical_sha256(payload: Any) -> str:
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def store_raw(conn: sa.Connection, source_id: str, external_id: str, payload: Any) -> bool:
    """원천 응답 1건을 보관한다. 같은 내용이 이미 있으면 False(멱등)."""
    check_ingest(conn, source_id)
    row = conn.execute(
        sa.text(
            "INSERT INTO raw_record (source_id, external_id, payload, content_sha256) "
            "VALUES (:s, :e, CAST(:p AS jsonb), :h) "
            "ON CONFLICT (source_id, external_id, content_sha256) DO NOTHING RETURNING id"
        ),
        {
            "s": source_id,
            "e": external_id,
            "p": json.dumps(payload, ensure_ascii=False),
            "h": canonical_sha256(payload),
        },
    ).first()
    return row is not None
