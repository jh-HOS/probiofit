"""C003 품목제조신고(원재료) 수집 잡(SESSION_PLAN B1, PRD §4.1 S3).

원재료 필터가 없으므로 전체·증분으로 받아 raw_record(S3)에 원천 그대로 보관한다. 제품·균주
연결(product, product_strain_link)은 B2·B7에서 만든다. 같은 내용은 다시 넣지 않으므로 재실행은
멱등이다. 페이지마다 커밋하고, 호출 한도에 걸리면 partial로 끝내고 next_start부터 재개한다.

실행(루트): uv run --env-file .env python -m probiofit_backend.c003 full|incremental
env: DATABASE_URL, FOODSAFETY_API_KEY
"""

import argparse
import datetime as dt
import json
import os
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

import sqlalchemy as sa

from probiofit_backend.foodsafety import MAX_PAGE, FoodSafetyClient
from probiofit_backend.ingest_gate import check_ingest, store_raw

SOURCE_ID = "S3"
SERVICE = "C003"
INCREMENTAL_MAX_DAYS = 7  # ERROR-303: 호출일 기준 최대 7일
INCREMENTAL_DEFAULT_DAYS = 6  # §4.1: 6일마다 증분


@dataclass
class RunResult:
    run_id: int
    status: str
    api_total_count: int | None
    calls: int
    fetched: int
    inserted: int
    next_start: int | None


def incremental_since(today: dt.date, since: str | None) -> str:
    if since is None:
        return (today - dt.timedelta(days=INCREMENTAL_DEFAULT_DAYS)).strftime("%Y%m%d")
    day = dt.datetime.strptime(since, "%Y%m%d").date()
    if not 0 <= (today - day).days <= INCREMENTAL_MAX_DAYS:
        raise ValueError(f"CHNG_DT {since}: 오늘 기준 {INCREMENTAL_MAX_DAYS}일 이내만 가능")
    return since


def collect(
    engine: sa.Engine,
    client: FoodSafetyClient,
    mode: str,
    *,
    since: str | None = None,
    start: int = 1,
    page_size: int = MAX_PAGE,
    today: dt.date | None = None,
    source_id: str = SOURCE_ID,
    id_key: str = "PRDLST_REPORT_NO",
    keep: Callable[[dict[str, Any]], bool] | None = None,
) -> RunResult:
    """식품안전나라 페이지 수집 공용 루프. I-0040(S4)·I0030(S11)도 쓴다.

    keep이 있으면 그 행만 적재한다(fetched는 받은 전체, inserted는 새로 넣은 행).
    """
    if mode not in ("full", "incremental"):
        raise ValueError(f"mode {mode}")
    params = None
    if mode == "incremental":
        params = {"CHNG_DT": incremental_since(today or dt.date.today(), since)}

    with engine.begin() as conn:
        check_ingest(conn, source_id)  # API를 부르기 전에 게이트부터
        run_id = conn.execute(
            sa.text(
                "INSERT INTO ingest_run (source_id, mode, params) "
                "VALUES (:s, :m, CAST(:p AS jsonb)) RETURNING id"
            ),
            {"s": source_id, "m": mode, "p": json.dumps({"start": start, **(params or {})})},
        ).scalar_one()

    res = RunResult(run_id, "running", None, 0, 0, 0, None)
    idx = start
    try:
        while True:
            if client.remaining <= 0:
                res.status, res.next_start = "partial", idx
                break
            page = client.fetch(idx, idx + page_size - 1, params)
            res.api_total_count, res.calls = page.total, client.calls
            with engine.begin() as conn:
                for row in page.rows:
                    if keep is not None and not keep(row):
                        continue
                    res.inserted += store_raw(conn, source_id, row[id_key], row)
                res.fetched += len(page.rows)
                _save(conn, res)
            # 진행 상황은 stderr(결과 JSON은 stdout). 백그라운드면 /tasks·출력 파일로 본다.
            print(
                f"[{client.service}] {min(idx + page_size - 1, page.total)}/{page.total} "
                f"호출 {res.calls} 받음 {res.fetched} 적재 {res.inserted}",
                file=sys.stderr,
                flush=True,
            )
            idx += page_size
            if not page.rows or idx > page.total:
                res.status = "completed"
                break
    except Exception as exc:
        res.status, res.next_start = "failed", idx
        with engine.begin() as conn:
            _save(conn, res, error=str(exc))
        raise
    with engine.begin() as conn:
        _save(conn, res)
    return res


def _save(conn: sa.Connection, res: RunResult, error: str | None = None) -> None:
    conn.execute(
        sa.text(
            "UPDATE ingest_run SET status = :status, api_total_count = :api_total_count, "
            "calls = :calls, fetched = :fetched, inserted = :inserted, next_start = :next_start, "
            "error = :error, "
            "finished_at = CASE WHEN :status = 'running' THEN NULL ELSE now() END "
            "WHERE id = :run_id"
        ),
        {**asdict(res), "error": error},
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="C003 수집(raw_record S3)")
    ap.add_argument("mode", choices=["full", "incremental"])
    ap.add_argument("--since", help="증분 기준일 YYYYMMDD(기본 6일 전, 최대 7일)")
    ap.add_argument("--start", type=int, default=1, help="재개 위치(partial의 next_start)")
    ap.add_argument("--max-calls", type=int, default=90, help="이번 실행 호출 한도(시간당 100회)")
    args = ap.parse_args(argv)

    client = FoodSafetyClient(
        os.environ.get("FOODSAFETY_API_KEY", ""), SERVICE, max_calls=args.max_calls
    )
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        res = collect(engine, client, args.mode, since=args.since, start=args.start)
    finally:
        engine.dispose()
    print(json.dumps(asdict(res), ensure_ascii=False))


if __name__ == "__main__":
    main()
