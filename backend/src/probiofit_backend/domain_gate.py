"""I-0040 도메인별 개별인정형 원료 수(SESSION_PLAN B3, PRD §7.1·§11.2 게이트 (2), PBF-D02).

대상: raw_record(S4). 인정번호가 원천에서 유일하지 않으므로(서로 다른 원료가 같은 번호) 원료 1건의
키는 (인정번호, 업체명, 원료명)이고, 키마다 가장 최근 수집본을 쓴다.
도메인: 기능성 내용(FNCLTY_CN) 키워드 → D1 배변·장, D2 혈당, D3 콜레스테롤, D4 체지방(§5 표).
한 원료가 여러 도메인에 들 수 있다. 균주 원료: 원료명(APLC_RAWMTRL_NM)이 D-1 키워드(token_rate)나
추가 속명에 걸리고, 발효물(프로바이오틱스 표기 없음)이 아닌 것.
축소 도메인: D2~D4 중 균주 원료 수(서로 다른 원료명)가 가장 적은 도메인. 동률이면 결정하지 않고
후보만 남긴다(§7.1의 다른 기준인 검수 가능한 균주 RCT 수는 아직 없다).

실행(루트): uv run --env-file .env python -m probiofit_backend.domain_gate [--out 경로]
env: DATABASE_URL
"""

import argparse
import datetime as dt
import json
import os
import re
from collections import Counter
from pathlib import Path

import sqlalchemy as sa

from probiofit_backend.token_rate import KEYWORD_RE

FIELDS = [
    "HF_FNCLTY_MTRAL_RCOGN_NO",
    "PRMS_DT",
    "BSSH_NM",
    "INDUTY_NM",
    "ADDR",
    "APLC_RAWMTRL_NM",
    "FNCLTY_CN",
    "DAY_INTK_CN",
    "IFTKN_ATNT_MATR_CN",
]
DOMAIN_PATTERNS = {
    "D1": r"배변|변비|(?<![가-힣])장\s*(내|건강|기능|운동)",
    "D2": r"혈당",
    "D3": r"콜레스테롤",
    "D4": r"체지방",
}
DOMAIN_RE = {d: re.compile(p) for d, p in DOMAIN_PATTERNS.items()}
EXTRA_STRAIN_RE = re.compile(
    r"Bacillus coagulans|Weissella|(?<![A-Za-z])(?-i:[LB])\.\s?[a-z]{4,}", re.IGNORECASE
)
FERMENTED_RE = re.compile("발효")
REDUCIBLE = ("D2", "D3", "D4")
DEFAULT_DROP = "D4"


def domains(function_text: str | None) -> list[str]:
    text = function_text or ""
    return [d for d, rx in DOMAIN_RE.items() if rx.search(text)]


def is_strain_ingredient(name: str | None) -> bool:
    text = name or ""
    if not (KEYWORD_RE.search(text) or EXTRA_STRAIN_RE.search(text)):
        return False
    return "프로바이오틱스" in text or not FERMENTED_RE.search(text)


def is_blank(text: str | None) -> bool:
    return (text or "").strip() in ("", "-", ".")


def quality(rows: list[dict], api_total: int | None = None) -> dict:
    """§4.6 Integration 검사: 필드 누락, 인정번호 중복. 행 수 ≠ API 총수면 지난 수집본이 섞임."""
    ids = Counter(r.get("HF_FNCLTY_MTRAL_RCOGN_NO") for r in rows)
    return {
        "rows": len(rows),
        "rows_match_api_total": api_total is None or len(rows) == api_total,
        "missing_field_rows": sum(1 for r in rows if any(f not in r for f in FIELDS)),
        "duplicate_recognition_no": sorted(k for k, n in ids.items() if n > 1),
        "blank_function_text": sum(1 for r in rows if is_blank(r.get("FNCLTY_CN"))),
    }


def measure(rows: list[dict]) -> dict:
    strain = [r for r in rows if is_strain_ingredient(r.get("APLC_RAWMTRL_NM"))]
    per: dict[str, dict] = {}
    for d in DOMAIN_PATTERNS:
        hit_all = [r for r in rows if d in domains(r.get("FNCLTY_CN"))]
        hit = [r for r in strain if d in domains(r.get("FNCLTY_CN"))]
        per[d] = {
            "all_ingredients": len({r["APLC_RAWMTRL_NM"] for r in hit_all}),
            "all_recognitions": len(hit_all),
            "strain_ingredients": len({r["APLC_RAWMTRL_NM"] for r in hit}),
            "strain_recognitions": len(hit),
            "strain_examples": sorted(
                f"{r['HF_FNCLTY_MTRAL_RCOGN_NO']} {r['APLC_RAWMTRL_NM']}" for r in hit
            ),
        }
    low = min(per[d]["strain_ingredients"] for d in REDUCIBLE)
    tied = [d for d in REDUCIBLE if per[d]["strain_ingredients"] == low]
    return {
        "strain_ingredient_total": len({r["APLC_RAWMTRL_NM"] for r in strain}),
        "strain_blank_function_text": sum(1 for r in strain if is_blank(r.get("FNCLTY_CN"))),
        "domains": per,
        "drop_candidates": tied,
        "drop_domain": tied[0] if len(tied) == 1 else None,
    }


def load_latest(conn: sa.Connection) -> list[dict]:
    """(인정번호, 업체명, 원료명)마다 가장 최근 수집본."""
    rows = conn.execute(
        sa.text(
            "SELECT DISTINCT ON (external_id, payload->>'BSSH_NM', payload->>'APLC_RAWMTRL_NM') "
            "payload FROM raw_record WHERE source_id = 'S4' ORDER BY external_id, "
            "payload->>'BSSH_NM', payload->>'APLC_RAWMTRL_NM', fetched_at DESC, id DESC"
        )
    ).scalars()
    return list(rows)


def gate_record(rows: list[dict], run: dict, decision: str | None = None) -> dict:
    return {
        "dataset_id": "PBF-D02",
        "gates": {
            "domain_distribution": {
                "measured_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                "source_ingest_run": run["id"],
                "api_total_count": run["api_total_count"],
                "domain_patterns": DOMAIN_PATTERNS,
                "strain_name_rule": "token_rate.KEYWORDS 또는 "
                + EXTRA_STRAIN_RE.pattern
                + ", 단 '발효'가 들면 '프로바이오틱스' 표기가 있을 때만",
                "quality": quality(rows, run["api_total_count"]),
                **measure(rows),
                "rule": "D2~D4 중 strain_ingredients 최소를 축소, 동률이면 drop_domain=null",
                "default_drop": DEFAULT_DROP,
                "decision": decision,
            }
        },
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="I-0040 도메인 분포(PBF-D02 게이트)")
    ap.add_argument("--out", default="backend/contracts/pbf-d02-gates.json")
    ap.add_argument("--decision", help="사람이 내린 축소 결정(동률·보류 사유 포함)을 그대로 기록")
    args = ap.parse_args(argv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.connect() as conn:
            rows = load_latest(conn)
            run = (
                conn.execute(
                    sa.text(
                        "SELECT id, api_total_count FROM ingest_run WHERE source_id = 'S4' "
                        "AND status = 'completed' ORDER BY id DESC LIMIT 1"
                    )
                )
                .mappings()
                .first()
            )
    finally:
        engine.dispose()
    if run is None:
        raise SystemExit("완료된 I-0040 수집(ingest_run)이 없습니다. 먼저 i0040")
    record = gate_record(rows, dict(run), args.decision)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    g = record["gates"]["domain_distribution"]
    summary = {d: v["strain_ingredients"] for d, v in g["domains"].items()}
    print(
        json.dumps(
            {
                "strain_ingredients": summary,
                "drop": g["drop_domain"],
                "candidates": g["drop_candidates"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
