"""자동 제품-균주 연결의 수명주기 공용 규칙(l1_link B7, l2_link B9).

current = 이번 실행에서 일치한 (제품, 균주) → 원문 근거 문자열.
- reconcile: 이 출처의 기존 연결 중 더 이상 일치하지 않는 것은 reviewer 없는 pending이면 지우고,
  approved면 pending·publishable false로 되돌려 다시 검토하게 한다
  (바뀐 배합에 균주 주장을 남기지 않음).
  아직 일치하는 pending은 근거 문자열을 최신 원문으로 맞춘다.
- supersede: 같은 쌍의 더 약한 출처 연결 중 검토 전(pending, reviewer 없음)은 지워 대체하고,
  사람이 본 행은 남긴다(UNIQUE (product_id, strain_id)라 그 쌍에는 새 연결이 생기지 않음).
"""

import sqlalchemy as sa

Pair = tuple[str, str]


def reconcile(conn: sa.Connection, source: str, current: dict[Pair, str]) -> dict[str, int]:
    existing = conn.execute(
        sa.text(
            "SELECT id, product_id, strain_id, status, reviewer, matched_source_string "
            "FROM product_strain_link WHERE source = :src"
        ),
        {"src": source},
    ).all()
    removed = reopened = refreshed = 0
    for link in existing:
        now = current.get((link.product_id, link.strain_id))
        if now is None and link.status == "pending" and link.reviewer is None:
            conn.execute(sa.text("DELETE FROM product_strain_link WHERE id = :i"), {"i": link.id})
            removed += 1
        elif now is None and link.status == "approved":
            conn.execute(
                sa.text(
                    "UPDATE product_strain_link SET status = 'pending', publishable = false "
                    "WHERE id = :i"
                ),
                {"i": link.id},
            )
            reopened += 1
        elif now is not None and link.status == "pending" and link.matched_source_string != now:
            conn.execute(
                sa.text("UPDATE product_strain_link SET matched_source_string = :m WHERE id = :i"),
                {"m": now, "i": link.id},
            )
            refreshed += 1
    return {
        "removed_pending": removed,
        "reopened_approved": reopened,
        "refreshed_pending": refreshed,
    }


def supersede(conn: sa.Connection, weaker: tuple[str, ...], pairs: set[Pair]) -> tuple[int, int]:
    """(대체한 검토 전 행 수, 사람이 봐서 남긴 행 수)."""
    rows = conn.execute(
        sa.text(
            "SELECT id, product_id, strain_id, status, reviewer FROM product_strain_link "
            "WHERE source = ANY(:src)"
        ),
        {"src": list(weaker)},
    ).all()
    superseded = blocked = 0
    for link in rows:
        if (link.product_id, link.strain_id) not in pairs:
            continue
        if link.status == "pending" and link.reviewer is None:
            conn.execute(sa.text("DELETE FROM product_strain_link WHERE id = :i"), {"i": link.id})
            superseded += 1
        else:
            blocked += 1
    return superseded, blocked


def insert_links(conn: sa.Connection, level: str, source: str, current: dict[Pair, str]) -> int:
    inserted = 0
    for (product_id, strain_id), source_string in sorted(current.items()):
        inserted += conn.execute(
            sa.text(
                "INSERT INTO product_strain_link (product_id, strain_id, match_level, "
                "publishable, matched_source_string, source, status) "
                "VALUES (:p, :s, :lvl, false, :m, :src, 'pending') "
                "ON CONFLICT (product_id, strain_id) DO NOTHING"
            ),
            {"p": product_id, "s": strain_id, "lvl": level, "m": source_string, "src": source},
        ).rowcount
    return inserted
