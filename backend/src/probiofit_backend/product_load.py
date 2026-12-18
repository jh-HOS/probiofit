"""C003 원천 → product 표 적재(유산균 제품만, 내부 전용).

raw_record(S3)에서 신고번호마다 최신 수집본을 골라(`token_rate.load_latest`), B2 표본 틀과
같은 유산균 키워드 조건(`token_rate.in_frame`)에 걸리는 행만 product(source C003)로 upsert한다.
chng_dt는 응답의 최종 수정일 LAST_UPDT_DTM(증분 조회 키 CHNG_DT와 같은 날짜), 균주 ID 토큰
여부는 D-1 정의(`token_rate.strain_tokens`). 수작업(manual) 제품은 덮어쓰지 않고, 틀에서 빠진
제품도 지우지 않는다(연결 이력 보존). 재실행은 멱등. 노출은 연결 검수·발행을 거쳐야 한다.

실행(루트): uv run --env-file .env python -m probiofit_backend.product_load
env: DATABASE_URL
"""

import datetime as dt
import json
import os
from typing import Any

import sqlalchemy as sa

from probiofit_backend.ingest_gate import check_ingest
from probiofit_backend.token_rate import in_frame, load_latest, strain_tokens

SOURCE_ID = "S3"


def to_product(row: dict[str, Any]) -> dict[str, Any]:
    raw = (row.get("RAWMTRL_NM") or "").strip() or None
    return {
        "report_no": row["PRDLST_REPORT_NO"],
        "name": row["PRDLST_NM"].strip(),
        "company": row["BSSH_NM"].strip(),
        "raw": raw,
        "chng_dt": dt.datetime.strptime(row["LAST_UPDT_DTM"], "%Y%m%d").date(),
        "token": bool(strain_tokens(raw)),
    }


def load(conn: sa.Connection) -> dict[str, int]:
    check_ingest(conn, SOURCE_ID)
    products = [to_product(r) for r in load_latest(conn) if in_frame(r)]
    before = conn.execute(sa.text("SELECT count(*) FROM product WHERE source = 'C003'")).scalar()
    changed = 0
    for p in products:
        changed += conn.execute(
            sa.text(
                "INSERT INTO product (report_no, name, company, raw_material_text, chng_dt, "
                "source, strain_id_token_present) "
                "VALUES (:report_no, :name, :company, :raw, :chng_dt, 'C003', :token) "
                "ON CONFLICT (report_no) DO UPDATE SET name = EXCLUDED.name, "
                "company = EXCLUDED.company, raw_material_text = EXCLUDED.raw_material_text, "
                "chng_dt = EXCLUDED.chng_dt, "
                "strain_id_token_present = EXCLUDED.strain_id_token_present "
                "WHERE product.source = 'C003' AND (product.name, product.company, "
                "product.raw_material_text, product.chng_dt, product.strain_id_token_present) "
                "IS DISTINCT FROM (EXCLUDED.name, EXCLUDED.company, EXCLUDED.raw_material_text, "
                "EXCLUDED.chng_dt, EXCLUDED.strain_id_token_present)"
            ),
            p,
        ).rowcount
    after = conn.execute(sa.text("SELECT count(*) FROM product WHERE source = 'C003'")).scalar()
    return {
        "frame": len(products),
        "inserted": after - before,
        "updated": changed - (after - before),
        "c003_total": after,
        "token_present": sum(p["token"] for p in products),
    }


def main() -> None:
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            result = load(conn)
    finally:
        engine.dispose()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
