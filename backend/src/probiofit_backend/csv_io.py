"""후보 테이블 CSV 내보내기·가져오기(SESSION_PLAN C6, PRD §4.2 AR-S3 축소 시 대체 경로).

대시보드 화면이 밀리면 CSV를 스프레드시트로 열어 status·reviewer만 고쳐 다시 넣는다.
- GET  /csv/{table}: 후보 목록 열 전부, id 순.
  NULL은 빈 칸, 배열은 JSON, UTF-8 BOM(엑셀 한글).
- POST /csv/{table}: 본문은 같은 형식의 CSV. 바꿀 수 있는 열은 status·reviewer뿐이다.
  다른 열이 DB와 다르거나, 헤더가 다르거나, 없는 id·중복 id가 있으면
  아무것도 적용하지 않고 거절한다.
  status 변경은 PATCH /candidates와 같은 규칙(set_status)을 탄다. 발행은 하지 않는다.
"""

import csv
import io
import json
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import TypeAdapter, ValidationError

from probiofit_backend.api import (
    CANDIDATE_TABLES,
    HAS_REVIEWER,
    Conn,
    Status,
    StatusChange,
    Table,
    set_status,
)

router = APIRouter(prefix="/csv", tags=["csv"])
STATUS = TypeAdapter(Status)
EDITABLE = {"status", "reviewer"}
MAX_BYTES = 5_000_000


def render(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v)


def current_rows(c: sa.Connection, table: str) -> list[dict[str, str]]:
    cols = CANDIDATE_TABLES[table]
    rows = c.execute(sa.text(f"SELECT {', '.join(cols)} FROM {table} ORDER BY id"))
    return [{k: render(v) for k, v in r._mapping.items()} for r in rows]


@router.get("/{table}")
def export_csv(table: Table, c: Conn) -> Response:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CANDIDATE_TABLES[table], lineterminator="\r\n")
    w.writeheader()
    w.writerows(current_rows(c, table))
    return Response(
        ("﻿" + buf.getvalue()).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{table}.csv"'},
    )


def parse(raw: bytes, table: str) -> list[dict[str, str]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "UTF-8 CSV가 아닙니다") from None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if tuple(reader.fieldnames or ()) != CANDIDATE_TABLES[table]:
        raise HTTPException(422, f"헤더는 {','.join(CANDIDATE_TABLES[table])} 이어야 합니다")
    rows = list(reader)
    if any(None in r or None in r.values() for r in rows):
        raise HTTPException(422, "열 개수가 헤더와 다른 행이 있습니다")
    return rows


@router.post("/{table}")
async def import_csv(table: Table, request: Request, c: Conn) -> dict[str, int]:
    raw = await request.body()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "CSV가 너무 큽니다")
    rows = parse(raw, table)
    db = {r["id"]: r for r in current_rows(c, table)}
    errors: list[str] = []
    changes: list[tuple[int, StatusChange]] = []
    seen: set[str] = set()
    for n, row in enumerate(rows, start=2):  # 1행은 헤더
        rid = row["id"]
        if rid in seen:
            errors.append(f"{n}행: id={rid} 중복")
            continue
        seen.add(rid)
        cur = db.get(rid)
        if cur is None:
            errors.append(f"{n}행: id={rid} 없음(행 추가는 지원하지 않음)")
            continue
        locked = [k for k in row if k not in EDITABLE and row[k] != cur[k]]
        if locked:
            errors.append(f"{n}행: 수정 불가 열 변경 {','.join(locked)}")
            continue
        if all(row[k] == cur[k] for k in EDITABLE if k in row):
            continue
        try:
            if table in HAS_REVIEWER:
                body = StatusChange(status=row["status"], reviewer=row["reviewer"] or None)
            else:  # 검수자 열이 없는 테이블: status 값만 검사(기록할 곳이 없음)
                body = StatusChange.model_construct(status=STATUS.validate_python(row["status"]))
        except ValidationError as exc:
            errors.append(f"{n}행: {exc.errors()[0]['msg']}")
            continue
        changes.append((int(rid), body))
    if errors:
        raise HTTPException(422, errors[:50])
    for rid, body in changes:
        set_status(c, table, rid, body)
    return {"rows": len(rows), "changed": len(changes)}
