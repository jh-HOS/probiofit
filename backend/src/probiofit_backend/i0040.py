"""I-0040 개별인정형 원료 인정현황 수집 잡(SESSION_PLAN B3, PRD §4.1 S4).

증분 키가 없으므로 매번 전체를 받아 raw_record(S4)에 인정번호(HF_FNCLTY_MTRAL_RCOGN_NO)로
보관한다. 같은 내용은 다시 넣지 않으므로 바뀐 인정 건만 새 행이 된다(인정번호로 diff).
수집 루프·ingest_run 기록·partial 재개는 C003과 같은 c003.collect를 쓴다.

실행(루트): uv run --env-file .env python -m probiofit_backend.i0040 [--start N]
env: DATABASE_URL, FOODSAFETY_API_KEY
"""

import argparse
import json
import os
from dataclasses import asdict

import sqlalchemy as sa

from probiofit_backend.c003 import collect
from probiofit_backend.foodsafety import FoodSafetyClient

SOURCE_ID = "S4"
SERVICE = "I-0040"
ID_KEY = "HF_FNCLTY_MTRAL_RCOGN_NO"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="I-0040 전체 수집(raw_record S4)")
    ap.add_argument("--start", type=int, default=1, help="재개 위치(partial의 next_start)")
    ap.add_argument("--max-calls", type=int, default=10, help="이번 실행 호출 한도")
    args = ap.parse_args(argv)

    client = FoodSafetyClient(
        os.environ.get("FOODSAFETY_API_KEY", ""), SERVICE, max_calls=args.max_calls
    )
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        res = collect(engine, client, "full", start=args.start, source_id=SOURCE_ID, id_key=ID_KEY)
    finally:
        engine.dispose()
    print(json.dumps(asdict(res), ensure_ascii=False))


if __name__ == "__main__":
    main()
