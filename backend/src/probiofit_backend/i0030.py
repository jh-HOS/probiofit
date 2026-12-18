"""I0030 건강기능식품 품목제조신고 사항(제품 상세) 수집 잡(S11, 사용자 결정 2026-12-16).

식품안전나라 포털 상세 화면과 같은 내용(제품명·업체명·기능성·섭취 방법·주의사항·기준규격·
보관 방법·성상·유통기한 등)을 공식 Open API로 받는다. 포털은 긁지 않는다. 원재료 필터가 없어
전체를 받되, 제품명·원재료·기능성·기준규격에 유산균 키워드(token_rate.KEYWORDS)가 있는 행만
raw_record(S11)에 원천 그대로 보관한다. 같은 내용은 다시 넣지 않으므로 재실행은 멱등이고,
호출 한도에 걸리면 partial로 끝나 --start <next_start>로 재개한다. C003 원재료와 합친 최신본은
뷰 product_detail. 공개 KB에는 넣지 않는다(source_registry S11 fallback_mode exclude).

실행(루트): uv run --env-file .env python -m probiofit_backend.i0030 [--start N]
env: DATABASE_URL, FOODSAFETY_API_KEY(식품안전나라에서 I0030 활용신청 필요)
"""

import argparse
import json
import os
from dataclasses import asdict
from typing import Any

import sqlalchemy as sa

from probiofit_backend.c003 import collect
from probiofit_backend.foodsafety import FoodSafetyClient
from probiofit_backend.token_rate import KEYWORD_RE

SOURCE_ID = "S11"
SERVICE = "I0030"
ID_KEY = "PRDLST_REPORT_NO"
SEARCH_FIELDS = ("PRDLST_NM", "RAWMTRL_NM", "PRIMARY_FNCLTY", "STDR_STND")


def is_probiotic(row: dict[str, Any]) -> bool:
    return bool(KEYWORD_RE.search(" ".join(str(row.get(f) or "") for f in SEARCH_FIELDS)))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="I0030 제품 상세 수집(raw_record S11, 유산균만)")
    ap.add_argument("--start", type=int, default=1, help="재개 위치(partial의 next_start)")
    ap.add_argument("--max-calls", type=int, default=90, help="이번 실행 호출 한도(시간당 100회)")
    args = ap.parse_args(argv)

    client = FoodSafetyClient(
        os.environ.get("FOODSAFETY_API_KEY", ""), SERVICE, max_calls=args.max_calls
    )
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        res = collect(
            engine,
            client,
            "full",
            start=args.start,
            source_id=SOURCE_ID,
            id_key=ID_KEY,
            keep=is_probiotic,
        )
    finally:
        engine.dispose()
    print(json.dumps(asdict(res), ensure_ascii=False))


if __name__ == "__main__":
    main()
