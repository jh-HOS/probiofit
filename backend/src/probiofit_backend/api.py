"""내부 큐레이션 API 골격(SESSION_PLAN C1, PRD §4.2 AR-S3, NFR-10).

localhost 전용, 로그인 없음. 실제 승인은 git PR 리뷰이고, 이 API는 후보 테이블의 status
(pending/approved/rejected) 초안 편집만 한다. 발행 API는 없다.

외부 노출 방지 두 겹:
- serve()는 루프백 주소가 아니면 시작하지 않는다(외부 바인딩 금지).
- TrustedHostMiddleware로 Host가 localhost·127.0.0.1이 아닌 요청을 400으로 거절한다
  (DNS 리바인딩으로 브라우저가 로컬 API를 부르는 경우 차단).

실행(루트): uv run --env-file .env python -m probiofit_backend.api
"""

import argparse
import ipaddress
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, model_validator

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
# 관리자 대시보드 정적 빌드(npm run build -w admin). 같은 출처로 서빙해 CORS를 열지 않는다.
ADMIN_DIR = Path(__file__).resolve().parents[3] / "admin" / "out"

# 후보 테이블과 목록에 보여 줄 열. 테이블명은 이 허용 목록에서만 SQL에 들어간다.
CANDIDATE_TABLES: dict[str, tuple[str, ...]] = {
    "evidence_link": (
        "id", "strain_id", "pmid", "domain", "strain_specificity", "direction",
        "outcome_level", "provenance", "status",
    ),
    "product_strain_link": (
        "id", "product_id", "strain_id", "match_level", "publishable", "source",
        "matched_source_string", "candidate_score", "status", "reviewer", "reviewed_at",
    ),
    "wgo_seed_row": (
        "id", "strain_text", "normalized_strain_id", "mapped_domain", "cited_pmids",
        "status", "reviewer",
    ),
}  # fmt: skip
HAS_REVIEWER = {"product_strain_link", "wgo_seed_row"}
HAS_REVIEWED_AT = {"product_strain_link"}

Status = Literal["pending", "approved", "rejected"]
Table = Literal["evidence_link", "product_strain_link", "wgo_seed_row"]


class StatusChange(BaseModel):
    status: Status
    reviewer: str | None = None

    @model_validator(mode="after")
    def reviewer_for_decision(self) -> "StatusChange":
        if self.status != "pending" and not (self.reviewer and self.reviewer.strip()):
            raise ValueError("approved/rejected에는 reviewer가 필요합니다")
        return self


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def get_conn(request: Request) -> Iterator[sa.Connection]:
    """요청마다 트랜잭션 1개. 엔진이 없으면 DATABASE_URL로 처음 한 번 만든다."""
    state = request.app.state
    if state.engine is None:
        state.engine = sa.create_engine(os.environ["DATABASE_URL"])
    with state.engine.begin() as c:
        yield c


# scope="function": 응답을 보내기 전에 커밋한다(기본 "request"는 응답 뒤 커밋이라
# 직후 조회가 이전 상태를 읽고, 커밋 실패도 성공 응답으로 나간다)
Conn = Annotated[sa.Connection, Depends(get_conn, scope="function")]


def create_app(engine: sa.Engine | None = None, admin_dir: Path = ADMIN_DIR) -> FastAPI:
    from probiofit_backend.csv_io import router as csv_router
    from probiofit_backend.drafts import router as drafts_router
    from probiofit_backend.grades import router as grades_router
    from probiofit_backend.kb_read import router as kb_router
    from probiofit_backend.ops_status import router as ops_router
    from probiofit_backend.products import router as products_router
    from probiofit_backend.review import router as review_router
    from probiofit_backend.status_edit import router as status_router

    app = FastAPI(title="ProBio Fit 내부 큐레이션 API", docs_url="/docs", redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    app.state.engine = engine
    app.include_router(grades_router)
    app.include_router(drafts_router)
    app.include_router(csv_router)
    app.include_router(kb_router)
    app.include_router(products_router)
    app.include_router(review_router)
    app.include_router(ops_router)
    app.include_router(status_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if admin_dir.is_dir():  # 빌드가 없으면 API만 띄운다
        from fastapi.staticfiles import StaticFiles

        app.mount("/admin", StaticFiles(directory=admin_dir, html=True), name="admin")

    @app.get("/candidates/{table}")
    def list_candidates(
        table: Table,
        c: Conn,
        status: Status | None = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[dict[str, Any]]:
        cols = ", ".join(CANDIDATE_TABLES[table])
        rows = c.execute(
            sa.text(
                f"SELECT {cols} FROM {table} "
                "WHERE CAST(:status AS text) IS NULL OR status = :status "
                "ORDER BY id LIMIT :limit OFFSET :offset"
            ),
            {"status": status, "limit": limit, "offset": offset},
        )
        return [dict(r._mapping) for r in rows]

    @app.patch("/candidates/{table}/{row_id}")
    def change_status(table: Table, row_id: int, body: StatusChange, c: Conn) -> dict[str, Any]:
        row = set_status(c, table, row_id, body)
        if row is None:
            raise HTTPException(404, f"{table} id={row_id} 없음")
        return row

    return app


def set_status(c: sa.Connection, table: str, row_id: int, body: StatusChange) -> dict | None:
    """후보 1행의 status 변경(PATCH와 CSV 가져오기 공용). 행이 없으면 None."""
    sets = ["status = :status"]
    if table in HAS_REVIEWER:
        sets.append("reviewer = :reviewer")
    if table in HAS_REVIEWED_AT:
        sets.append("reviewed_at = CASE WHEN :status = 'pending' THEN NULL ELSE now() END")
    reviewer = None if body.status == "pending" else body.reviewer  # 되돌리면 검수 기록 해제
    try:
        row = c.execute(
            sa.text(
                f"UPDATE {table} SET {', '.join(sets)} WHERE id = :id "
                f"RETURNING {', '.join(CANDIDATE_TABLES[table])}"
            ),
            {"status": body.status, "reviewer": reviewer, "id": row_id},
        ).first()
    except sa.exc.IntegrityError as exc:
        raise HTTPException(409, f"DB 제약 위반: {exc.orig}") from None
    return None if row is None else dict(row._mapping)


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    if not is_loopback(host):
        raise SystemExit(f"외부 바인딩 금지(NFR-10): {host}. 127.0.0.1 또는 localhost만 허용")
    import uvicorn

    uvicorn.run(create_app(), host=host, port=port)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="내부 큐레이션 API(localhost 전용)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    serve(a.host, a.port)
