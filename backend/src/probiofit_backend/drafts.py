"""초안·검수 상태 저장 API(SESSION_PLAN C5, PRD 부록 C.2·C.3). localhost 전용, 로그인 없음.

C.3 흐름 "초안 → 검수 → 승인 → 테스트 → 발행" 중 앞의 둘만 여기서 저장한다.
승인은 git PR 리뷰, 발행은 승인된 PR 머지 후 재빌드다. 그래서 승인·발행 API는 없다.

상태 전이(행위자는 기록용, 서버 권한 검사 없음):
  draft             → in_review(작성자), withdrawn(작성자)
  in_review         → reviewed·changes_requested(작성자가 아닌 검수자), withdrawn(작성자)
  changes_requested → in_review(작성자), withdrawn(작성자)
  reviewed·withdrawn은 끝 상태. reviewed 초안은 PR로 옮긴다.
payload 수정은 작성자가 draft·changes_requested 상태에서만 한다.
"""

import json
from functools import lru_cache
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException
from jsonschema import Draft202012Validator
from pydantic import BaseModel, StringConstraints, model_validator

from probiofit_backend.api import Conn
from probiofit_backend.kb_validate import load_validator, schema_errors

Section = Literal[
    "strains", "approvals", "warnings", "display", "products", "product_strain_links",
]  # fmt: skip
Status = Literal["draft", "in_review", "changes_requested", "reviewed", "withdrawn"]
PersonId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]

# (현재 상태, 다음 상태) → 행위자 조건: "author"(작성자) 또는 "other"(작성자가 아닌 사람)
TRANSITIONS: dict[tuple[str, str], str] = {
    ("draft", "in_review"): "author",
    ("draft", "withdrawn"): "author",
    ("in_review", "reviewed"): "other",
    ("in_review", "changes_requested"): "other",
    ("in_review", "withdrawn"): "author",
    ("changes_requested", "in_review"): "author",
    ("changes_requested", "withdrawn"): "author",
}
EDITABLE = {"draft", "changes_requested"}

COLS = "id, section, entity_key, action, payload, author, status, reviewer, created_at, updated_at"
EVENT_COLS = "id, kind, from_status, to_status, actor, note, payload, at"

router = APIRouter(prefix="/drafts", tags=["drafts"])


class DraftIn(BaseModel):
    section: Section
    entity_key: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    action: Literal["upsert", "delete"]
    payload: dict[str, Any] | None = None
    author: PersonId
    note: Note | None = None

    @model_validator(mode="after")
    def payload_matches_action(self) -> "DraftIn":
        if (self.action == "upsert") != (self.payload is not None):
            raise ValueError("upsert에는 payload가 필요하고 delete에는 payload가 없어야 합니다")
        return self


class EditIn(BaseModel):
    payload: dict[str, Any]
    actor: PersonId
    note: Note | None = None


class TransitionIn(BaseModel):
    to: Status
    actor: PersonId
    note: Note | None = None


@lru_cache(maxsize=1)
def _strain_validator() -> Draft202012Validator:
    return load_validator(definition="strain")


def _check_strain_payload(section: str, entity_key: str, payload: dict[str, Any] | None) -> None:
    if section != "strains" or payload is None:
        return
    errors = schema_errors(payload, _strain_validator())
    if errors:
        raise HTTPException(422, "균주 payload: " + " / ".join(errors))
    if payload["id"] != entity_key:
        raise HTTPException(422, "균주 payload.id는 entity_key와 일치해야 합니다")


def _json(v: dict[str, Any] | None) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False)


def _event(
    c: sa.Connection,
    draft_id: int,
    kind: str,
    frm: str | None,
    to: str,
    actor: str,
    note: str | None,
    payload: dict[str, Any] | None = None,
) -> None:
    c.execute(
        sa.text(
            "INSERT INTO draft_event "
            "(draft_id, kind, from_status, to_status, actor, note, payload) "
            "VALUES (:d, :k, :f, :t, :a, :n, CAST(:p AS jsonb))"
        ),
        {"d": draft_id, "k": kind, "f": frm, "t": to, "a": actor, "n": note, "p": _json(payload)},
    )


def _locked(c: sa.Connection, draft_id: int) -> dict[str, Any]:
    row = c.execute(
        sa.text(f"SELECT {COLS} FROM draft WHERE id = :id FOR UPDATE"), {"id": draft_id}
    ).first()
    if row is None:
        raise HTTPException(404, f"draft id={draft_id} 없음")
    return dict(row._mapping)


@router.post("", status_code=201)
def create_draft(body: DraftIn, c: Conn) -> dict[str, Any]:
    _check_strain_payload(body.section, body.entity_key, body.payload)
    row = c.execute(
        sa.text(
            "INSERT INTO draft (section, entity_key, action, payload, author) "
            f"VALUES (:s, :k, :a, CAST(:p AS jsonb), :au) RETURNING {COLS}"
        ),
        {
            "s": body.section,
            "k": body.entity_key,
            "a": body.action,
            "p": _json(body.payload),
            "au": body.author,
        },  # fmt: skip
    ).one()
    _event(c, row.id, "create", None, "draft", body.author, body.note, body.payload)
    return dict(row._mapping)


@router.get("")
def list_drafts(
    c: Conn,
    section: Section | None = None,
    status: Status | None = None,
    author: str | None = None,
) -> list[dict[str, Any]]:
    rows = c.execute(
        sa.text(
            f"SELECT {COLS} FROM draft "
            "WHERE (CAST(:s AS text) IS NULL OR section = :s) "
            "AND (CAST(:st AS text) IS NULL OR status = :st) "
            "AND (CAST(:au AS text) IS NULL OR author = :au) ORDER BY id"
        ),
        {"s": section, "st": status, "au": author},
    )
    return [dict(r._mapping) for r in rows]


@router.get("/{draft_id}")
def get_draft(draft_id: int, c: Conn) -> dict[str, Any]:
    row = c.execute(sa.text(f"SELECT {COLS} FROM draft WHERE id = :id"), {"id": draft_id}).first()
    if row is None:
        raise HTTPException(404, f"draft id={draft_id} 없음")
    events = c.execute(
        sa.text(f"SELECT {EVENT_COLS} FROM draft_event WHERE draft_id = :id ORDER BY id"),
        {"id": draft_id},
    )
    return {**dict(row._mapping), "events": [dict(e._mapping) for e in events]}


@router.put("/{draft_id}/payload")
def edit_payload(draft_id: int, body: EditIn, c: Conn) -> dict[str, Any]:
    d = _locked(c, draft_id)
    if d["action"] != "upsert":
        raise HTTPException(422, "delete 초안에는 payload가 없습니다")
    if d["status"] not in EDITABLE:
        raise HTTPException(409, f"{d['status']} 상태에서는 수정할 수 없습니다")
    if body.actor != d["author"]:
        raise HTTPException(422, "payload는 작성자만 수정합니다")
    _check_strain_payload(d["section"], d["entity_key"], body.payload)
    row = c.execute(
        sa.text(
            "UPDATE draft SET payload = CAST(:p AS jsonb), updated_at = now() "
            f"WHERE id = :id RETURNING {COLS}"
        ),
        {"p": _json(body.payload), "id": draft_id},
    ).one()
    _event(c, draft_id, "edit", d["status"], d["status"], body.actor, body.note, body.payload)
    return dict(row._mapping)


@router.post("/{draft_id}/transitions")
def transition(draft_id: int, body: TransitionIn, c: Conn) -> dict[str, Any]:
    d = _locked(c, draft_id)
    who = TRANSITIONS.get((d["status"], body.to))
    if who is None:
        raise HTTPException(409, f"{d['status']} → {body.to} 전이는 허용되지 않습니다")
    is_author = body.actor == d["author"]
    if who == "author" and not is_author:
        raise HTTPException(422, f"{body.to}는 작성자만 요청합니다")
    if who == "other" and is_author:
        raise HTTPException(422, "작성자는 자기 초안을 검수할 수 없습니다")
    if body.to in {"in_review", "reviewed"}:
        _check_strain_payload(d["section"], d["entity_key"], d["payload"])
    reviewer = body.actor if who == "other" else None
    row = c.execute(
        sa.text(
            "UPDATE draft SET status = :to, reviewer = :r, updated_at = now() "
            f"WHERE id = :id RETURNING {COLS}"
        ),
        {"to": body.to, "r": reviewer, "id": draft_id},
    ).one()
    _event(c, draft_id, "transition", d["status"], body.to, body.actor, body.note)
    return dict(row._mapping)
