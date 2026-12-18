"""PubMed 메타데이터 수집 잡(SESSION_PLAN B6, PRD §4.1 S5, PBF-D04).

두 입력을 받는다. (1) 검색식: ESearch로 PMID를 찾고, 증분은 같은 검색식의 마지막 completed 실행
시작일(미 동부 날짜, PubMed edat 기준)보다 하루 앞부터 찾는다(경계 누락 방지, 겹침은 멱등).
(2) PMID 목록: S2 WGO 읽기 목록(B5) 또는 파일. 어느 쪽이든 ESummary 메타데이터(pubmed.META_KEYS)만
raw_record(S5, external_id=PMID)에 보관한다. 초록은 받지도 저장하지도 않는다. publication 행은
만들지 않는다: design·population은 2인 검증 필드(F-3)라 큐레이션에서 채우고,
여기서는 출판 유형 기반 design_suggestion만 남긴다.

같은 내용은 다시 넣지 않으므로 재실행은 멱등이다. 배치마다 커밋하고, 호출 한도에 걸리면 partial로
끝낸다. PMID 목록은 next_start(목록 내 위치)부터 재개한다. 검색식은 재검색하면 결과 순서가 바뀔 수
있으므로 처음부터 다시 실행한다(최대 51회, 멱등). 100회 초과는 미 동부 야간·주말에만 허용한다.

실행(루트, 앞에 uv run --env-file .env python -m probiofit_backend.pubmed_job):
  search "<검색식>" [--incremental] | pmids --from-wgo | pmids --file 경로
env: DATABASE_URL, NCBI_EMAIL(필수), NCBI_TOOL(기본 probiofit), NCBI_API_KEY(선택, 10 req/s)
"""

import argparse
import datetime as dt
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

import sqlalchemy as sa

from probiofit_backend.c003 import RunResult, _save
from probiofit_backend.ingest_gate import check_ingest, store_raw
from probiofit_backend.pubmed import (
    EASTERN,
    PEAK_CALL_LIMIT,
    SUMMARY_BATCH,
    PubMedClient,
    is_off_peak,
)

SOURCE_ID = "S5"


def wgo_pmids(conn: sa.Connection) -> list[str]:
    return list(
        conn.execute(
            sa.text("SELECT DISTINCT unnest(cited_pmids) AS p FROM wgo_seed_row ORDER BY p")
        ).scalars()
    )


def last_completed(conn: sa.Connection, term: str) -> dt.date | None:
    return conn.execute(
        sa.text(
            "SELECT max((started_at AT TIME ZONE 'America/New_York')::date) FROM ingest_run "
            "WHERE source_id = :s "
            "AND status = 'completed' AND params->>'term' = :t"
        ),
        {"s": SOURCE_ID, "t": term},
    ).scalar_one()


def collect(
    engine: sa.Engine,
    client: PubMedClient,
    *,
    term: str | None = None,
    pmids: list[str] | None = None,
    incremental: bool = False,
    start: int = 1,
    today: dt.date | None = None,
    now: dt.datetime | None = None,
) -> RunResult:
    if (term is None) == (pmids is None):
        raise ValueError("term과 pmids 중 하나만")
    if incremental and term is None:
        raise ValueError("증분은 검색식에만")
    if start < 1 or (term is not None and start != 1):
        raise ValueError("start는 1 이상, 검색식은 처음부터(1)만")
    planned = client.max_calls
    if pmids is not None:  # 나눠 실행해도 총량으로 판정
        planned = max(planned, -(-len(set(pmids)) // SUMMARY_BATCH))
    if planned > PEAK_CALL_LIMIT and not is_off_peak(now or dt.datetime.now(dt.UTC)):
        raise ValueError(f"{PEAK_CALL_LIMIT}회 초과 작업은 미 동부 21~05시·주말에만(NCBI 정책)")
    today = today or dt.datetime.now(EASTERN).date()

    params: dict[str, object] = {"start": start}
    mindate = maxdate = None
    with engine.begin() as conn:
        check_ingest(conn, SOURCE_ID)  # API를 부르기 전에 게이트부터
        if term is not None:
            params["term"] = term
            if incremental:
                since = last_completed(conn, term)
                if since is None:
                    raise ValueError("이 검색식의 completed 실행이 없음: 먼저 전체 수집")
                since -= dt.timedelta(days=1)
                mindate, maxdate = f"{since:%Y/%m/%d}", f"{today:%Y/%m/%d}"
                params |= {"mindate": mindate, "maxdate": maxdate}
        else:
            params["pmid_count"] = len(pmids or [])
        run_id = conn.execute(
            sa.text(
                "INSERT INTO ingest_run (source_id, mode, params) "
                "VALUES (:s, :m, CAST(:p AS jsonb)) RETURNING id"
            ),
            {
                "s": SOURCE_ID,
                "m": "incremental" if incremental else "full",
                "p": json.dumps(params, ensure_ascii=False),
            },
        ).scalar_one()

    res = RunResult(run_id, "running", None, 0, 0, 0, None)
    idx = start - 1
    try:
        if term is not None:
            _, ids = client.esearch(term, mindate, maxdate)
        else:
            ids = list(dict.fromkeys(pmids or []))
        res.api_total_count, res.calls = len(ids), client.calls
        while idx < len(ids):
            if client.remaining <= 0:
                res.status, res.next_start = "partial", idx + 1
                break
            batch = ids[idx : idx + SUMMARY_BATCH]
            docs = client.esummary(batch)
            res.calls = client.calls
            missing = sorted(set(batch) - {d["pmid"] for d in docs})
            if missing:
                print(f"[PubMed] ESummary에 없는 PMID: {missing}", file=sys.stderr, flush=True)
            with engine.begin() as conn:
                for meta in docs:
                    res.inserted += store_raw(conn, SOURCE_ID, meta["pmid"], meta)
                res.fetched += len(docs)
                _save(conn, res)
            idx += SUMMARY_BATCH
            print(
                f"[PubMed] {min(idx, len(ids))}/{len(ids)} 호출 {res.calls} "
                f"받음 {res.fetched} 적재 {res.inserted}",
                file=sys.stderr,
                flush=True,
            )
        else:
            res.status = "completed"
    except Exception as exc:
        res.status, res.next_start = "failed", idx + 1
        with engine.begin() as conn:
            _save(conn, res, error=str(exc))
        raise
    with engine.begin() as conn:
        _save(conn, res)
    return res


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="PubMed 메타데이터 수집(raw_record S5)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("term")
    s.add_argument("--incremental", action="store_true")
    p = sub.add_parser("pmids")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--from-wgo", action="store_true", help="S2 WGO 읽기 목록의 PMID")
    g.add_argument("--file", type=Path, help="한 줄에 PMID 1개")
    for sp in (s, p):
        sp.add_argument("--start", type=int, default=1, help="재개 위치(partial의 next_start)")
        sp.add_argument("--max-calls", type=int, default=PEAK_CALL_LIMIT)
    args = ap.parse_args(argv)

    client = PubMedClient(
        os.environ.get("NCBI_TOOL", "probiofit"),
        os.environ.get("NCBI_EMAIL", ""),
        os.environ.get("NCBI_API_KEY") or None,
        max_calls=args.max_calls,
    )
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        if args.cmd == "search":
            res = collect(
                engine, client, term=args.term, incremental=args.incremental, start=args.start
            )
        else:
            if args.from_wgo:
                with engine.connect() as conn:
                    ids = wgo_pmids(conn)
            else:
                ids = [x.strip() for x in args.file.read_text("utf-8").split() if x.strip()]
            res = collect(engine, client, pmids=ids, start=args.start)
    finally:
        engine.dispose()
    print(json.dumps(asdict(res), ensure_ascii=False))


if __name__ == "__main__":
    main()
