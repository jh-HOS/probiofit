"""제품 데이터 API(SESSION_PLAN C8, PRD F-6·부록 C.2 P1 제품 데이터). localhost 전용, 읽기만.

제품마다 라벨 근거(product_strain_link)와 표시 가능 상태를 보여 준다. 연결 status 편집은
/candidates/product_strain_link, 발행은 승인된 PR 머지(E1)다.

표시 가능 연결: status=approved, publishable, match_level L1·L2(L3는 항상 비공개).
L1 근거는 C003 정확 토큰 일치 또는 수작업 기록(manual_source_url + reviewer)만 DB 제약으로 허용된다.
표시 가능 제품: 표시 가능 연결이 1개 이상.
배지(AC-6.7): strain_id_token_present = false이고 승인된 수작업 L1 연결이 없으면 단다.

KB 구간(GET /products/kb-section): env FEATURE_PRODUCT_MATCH가 "true"가 아니면(기본 OFF)
제품 키 자체를 내보내지 않는다(F-6 OFF일 때 KB 제외, AC-6.4). ON이면 표시 가능 제품·연결만
KB 스키마 형태로 내보낸다. 원재료 문자열(raw_material_text)은 OQ-04 기본 대체안
(names_ids_links)에 따라 KB에 넣지 않는다. 매칭 근거 문자열(matched_source_string)만 남긴다.
"""

import os
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query

from probiofit_backend.api import Conn

PRODUCT_COLS = (
    "report_no, name, company, raw_material_text, chng_dt, source, strain_id_token_present"
)
LINK_COLS = (
    "id, product_id, strain_id, match_level, publishable, manual_source_url, "
    "matched_source_string, source, status, reviewer, reviewed_at"
)
NO_TOKEN_BADGE = "신고 원재료에서 균주 번호 확인 안 됨"
# link_displayable과 같은 조건의 SQL(목록 필터·KB 구간용)
SHOWN_SQL = (
    "EXISTS (SELECT 1 FROM product_strain_link l WHERE l.product_id = product.report_no "
    "AND l.status = 'approved' AND l.publishable AND l.match_level IN ('L1', 'L2'))"
)

router = APIRouter(prefix="/products", tags=["products"])


def feature_product_match() -> bool:
    return os.environ.get("FEATURE_PRODUCT_MATCH", "").strip().lower() == "true"


def link_displayable(link: dict[str, Any]) -> bool:
    return (
        link["status"] == "approved" and link["publishable"] and link["match_level"] in ("L1", "L2")
    )


def display_state(product: dict[str, Any], links: list[dict[str, Any]]) -> dict[str, Any]:
    """표시 가능 여부, 이유, 배지. links는 이 제품의 연결 전부."""
    shown = [lk for lk in links if link_displayable(lk)]
    manual_l1 = any(lk["match_level"] == "L1" and lk["source"] == "manual" for lk in shown)
    reasons = []
    if not links:
        reasons.append("균주 연결 없음")
    elif not shown:
        reasons.append("승인·공개 가능한 L1/L2 연결 없음")
    return {
        "displayable": bool(shown),
        "reasons": reasons,
        "badge": None if product["strain_id_token_present"] or manual_l1 else NO_TOKEN_BADGE,
        "displayable_link_ids": [lk["id"] for lk in shown],
    }


def _links(c: sa.Connection, report_nos: list[str]) -> dict[str, list[dict[str, Any]]]:
    rows = c.execute(
        sa.text(
            f"SELECT {LINK_COLS} FROM product_strain_link WHERE product_id = ANY(:ids) "
            "ORDER BY product_id, strain_id"
        ),
        {"ids": report_nos},
    )
    out: dict[str, list[dict[str, Any]]] = {r: [] for r in report_nos}
    for r in rows:
        out[r.product_id].append(dict(r._mapping))
    return out


def _with_state(c: sa.Connection, products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    links = _links(c, [p["report_no"] for p in products])
    return [
        {**p, "links": links[p["report_no"]], **display_state(p, links[p["report_no"]])}
        for p in products
    ]


@router.get("")
def list_products(
    c: Conn,
    q: Annotated[str, Query(max_length=100)] = "",
    displayable: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    """신고번호·제품명·업체명 부분 일치(대소문자 무시). displayable로 표시 가능 여부 필터."""
    esc = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows = c.execute(
        sa.text(
            f"SELECT {PRODUCT_COLS} FROM product "
            "WHERE lower(concat_ws(' ', report_no, name, company)) LIKE :like "
            f"AND (CAST(:d AS boolean) IS NULL OR {SHOWN_SQL} = :d) "
            "ORDER BY report_no LIMIT :limit"
        ),
        {"like": f"%{esc}%", "d": displayable, "limit": limit},
    )
    return _with_state(c, [dict(r._mapping) for r in rows])


@router.get("/kb-section")
def kb_section(c: Conn) -> dict[str, Any]:
    """KB에 들어갈 제품 구간. OFF면 feature_product_match만 있고 제품 키는 없다."""
    if not feature_product_match():
        return {"feature_product_match": False}
    rows = c.execute(
        sa.text(f"SELECT {PRODUCT_COLS} FROM product WHERE {SHOWN_SQL} ORDER BY report_no")
    )
    items = _with_state(c, [dict(r._mapping) for r in rows])
    products = [
        {
            "report_no": p["report_no"],
            "name": p["name"],
            "company": p["company"],
            "chng_dt": p["chng_dt"].isoformat(),
            "strain_id_token_present": p["strain_id_token_present"],
        }
        for p in items
    ]
    links = [
        {
            k: v
            for k, v in lk.items()
            if k not in ("id", "reviewer", "reviewed_at") and v not in (None, "")
        }
        for p in items
        for lk in p["links"]
        if link_displayable(lk)
    ]
    return {"feature_product_match": True, "products": products, "product_strain_links": links}


@router.get("/{report_no}")
def get_product(report_no: str, c: Conn) -> dict[str, Any]:
    row = c.execute(
        sa.text(f"SELECT {PRODUCT_COLS} FROM product WHERE report_no = :r"), {"r": report_no}
    ).first()
    if row is None:
        raise HTTPException(404, f"product report_no={report_no} 없음")
    return _with_state(c, [dict(row._mapping)])[0]
