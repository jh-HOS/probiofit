"""C003 표본 kb_L1_rate 측정과 L2·L3 커버리지 분석(SESSION_PLAN B9, PRD §4.5 D-1 ②·D-2, PBF-D01).

표본은 B2 token_present_rate와 같다(token_rate.draw_sample: 같은 틀·시드·최대 200건, 분모 n 공유).
kb_L1_rate = 원재료(RAWMTRL_NM)가 KB 균주와 L1 정확 일치(strain_token.StrainMatcher, l1_link와 같은
규칙)하는 제품 ÷ n. 판정은 token_rate.verdict(20%/5%, n<50 상한). KB 균주(strain 행)가 0개면 산출
불가로 기록한다(KB가 생긴 뒤 재측정).

커버리지 분석(내부 전용, 판정 없음): L1이 아닌 제품 중 KB 학명과 종 일치(L2,
species_match)하는 제품,
그것도 아니고 KB 속만 언급(L3)하는 제품 수. L3는 이 보고서에만 있고 연결 행·KB·UI에는 없다(G-2).
결과는 backend/contracts/pbf-d01-gates.json의 gates.kb_L1_rate에 쓴다(token_present_rate는 보존).

실행(루트): uv run --env-file .env python -m probiofit_backend.kb_rate [--out 경로]
env: DATABASE_URL
"""

import argparse
import datetime as dt
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from probiofit_backend import token_rate
from probiofit_backend.l1_link import load_strains
from probiofit_backend.l2_link import load_species_matcher
from probiofit_backend.species_match import SpeciesMatcher
from probiofit_backend.strain_token import StrainMatcher


def measure(
    rows: list[dict], l1: StrainMatcher, l2: SpeciesMatcher, kb_strains: int
) -> dict[str, Any]:
    """rows: 신고번호당 하나로 중복 제거한 C003 원천 행."""
    frame_size, sample = token_rate.draw_sample(rows)
    levels: dict[str, str] = {}
    l1_hits: list[dict] = []
    for r in sample:
        text = r.get("RAWMTRL_NM")
        if hits := l1.match(text):
            levels[r["PRDLST_REPORT_NO"]] = "L1"
            l1_hits.append(
                {"report_no": r["PRDLST_REPORT_NO"], "strain_ids": [h.strain_id for h in hits]}
            )
        elif l2.match(text):
            levels[r["PRDLST_REPORT_NO"]] = "L2"
        elif l2.genus_mentioned(text):
            levels[r["PRDLST_REPORT_NO"]] = "L3"
    n = len(sample)
    count = Counter(levels.values())
    rate = count["L1"] / n if n and kb_strains else None
    return {
        "frame_size": frame_size,
        "n": n,
        "seed": token_rate.SEED,
        "kb_strains": kb_strains,
        "l1_hits": count["L1"],
        "kb_L1_rate": rate,
        "l1_basis": "C003 토큰 정확 일치만(수작업 L1 제외). "
        "D-5의 '수작업 포함 L1 제품 수'는 따로 센다",
        "verdict": token_rate.verdict(rate, n),
        "small_sample": n < token_rate.SAMPLE_MAX,
        "hit_examples": sorted(l1_hits, key=lambda h: h["report_no"]),
        "coverage_internal": {
            "note": "백엔드 분석 전용(D-2). L2는 L1이 아닌 제품, L3는 L1·L2가 아닌 제품. "
            "KB·UI 제외",
            "l2_species_only": count["L2"],
            "l3_genus_only": count["L3"],
            "no_kb_name": n - len(levels),
        },
    }


def write_gate(out: Path, result: dict[str, Any], run_id: int | None) -> None:
    record = (
        json.loads(out.read_text(encoding="utf-8"))
        if out.exists()
        else {"dataset_id": "PBF-D01", "gates": {}}
    )
    record["gates"]["kb_L1_rate"] = {
        "measured_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "source_ingest_run": run_id,
        **result,
        "thresholds": {"normal": 0.20, "caution": 0.05, "small_n": token_rate.SMALL_N},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="C003 kb_L1_rate(PBF-D01 게이트)와 L2·L3 커버리지")
    ap.add_argument("--out", default="backend/contracts/pbf-d01-gates.json")
    args = ap.parse_args(argv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.connect() as conn:
            rows = token_rate.load_latest(conn)
            strains = load_strains(conn)
            l2 = load_species_matcher(conn)
            run_id = conn.execute(
                sa.text(
                    "SELECT max(id) FROM ingest_run WHERE source_id = 'S3' AND mode = 'full' "
                    "AND status = 'completed'"
                )
            ).scalar()
    finally:
        engine.dispose()
    if run_id is None:
        raise SystemExit("완료된 C003 전체 수집(ingest_run)이 없습니다. 먼저 c003 full")
    result = measure(rows, StrainMatcher(strains), l2, len(strains))
    write_gate(Path(args.out), result, run_id)
    keys = ("frame_size", "n", "kb_strains", "l1_hits", "kb_L1_rate", "verdict")
    print(json.dumps({k: result[k] for k in keys}, ensure_ascii=False))


if __name__ == "__main__":
    main()
