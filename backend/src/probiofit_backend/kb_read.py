"""지식베이스 조회 API(SESSION_PLAN D2, PRD 부록 C.2 지식베이스). localhost 전용, 읽기만.

균주 검색과 균주 1건 + 그 균주의 초안(검수 상태). 편집은 /drafts로 초안을 저장할 뿐
strain 테이블을 직접 바꾸지 않는다(발행은 승인된 PR 머지).
"""

from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query

from probiofit_backend.api import Conn

STRAIN_COLS = (
    "id, genus, species, subspecies, strain_designation, culture_collection_tokens, "
    "former_names, display_name, kb_status, contraindication_flags"
)
DRAFT_COLS = "id, action, payload, author, status, reviewer, created_at, updated_at"

router = APIRouter(prefix="/strains", tags=["kb"])


@router.get("")
def search_strains(
    c: Conn,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    """id·표시명·학명·균주 표기·기탁 번호·이전 학명에서 부분 일치(대소문자 무시)."""
    esc = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    like = f"%{esc}%"
    rows = c.execute(
        sa.text(
            f"SELECT {STRAIN_COLS} FROM strain WHERE lower(concat_ws(' ', id, display_name, "
            "genus || ' ' || species, subspecies, strain_designation, "
            "array_to_string(culture_collection_tokens, ' '), "
            "array_to_string(former_names, ' '))) LIKE :like ORDER BY id LIMIT :limit"
        ),
        {"like": like, "limit": limit},
    )
    return [dict(r._mapping) for r in rows]


@router.get("/{strain_id}")
def get_strain(strain_id: str, c: Conn) -> dict[str, Any]:
    """균주 1건과 그 균주의 초안 목록(최신 먼저). 초안 이력은 GET /drafts/{id}."""
    row = c.execute(
        sa.text(f"SELECT {STRAIN_COLS} FROM strain WHERE id = :id"), {"id": strain_id}
    ).first()
    drafts = c.execute(
        sa.text(
            f"SELECT {DRAFT_COLS} FROM draft WHERE section = 'strains' AND entity_key = :id "
            "ORDER BY id DESC"
        ),
        {"id": strain_id},
    )
    drafts = [dict(d._mapping) for d in drafts]
    if row is None and not drafts:
        raise HTTPException(404, f"strain id={strain_id} 없음")
    return {"strain": None if row is None else dict(row._mapping), "drafts": drafts}
