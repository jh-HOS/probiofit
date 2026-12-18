"""C003 표본 token_present_rate 측정(SESSION_PLAN B2, PRD §4.5 D-1, PBF-D01 게이트).

표본 틀: raw_record(S3) 중 PRDLST_NM 또는 RAWMTRL_NM이 프로바이오틱스 키워드에 걸리는 제품.
신고번호(external_id)마다 가장 최근 수집본 하나만 쓰고, 고정 시드로 최대 200건 비복원 추출한다.
token_present_rate = RAWMTRL_NM에 균주 ID 텍스트(기탁번호 또는 알려진 균주 코드)가 있는 제품 ÷ n.
판정: ≥ 20% 정상 / 5% 이상 주의 / 미만 위험.
n < 50이면 "주의"보다 좋게 내리지 않고, n = 0이면 산출 불가.
kb_L1_rate(KB 균주와 L1 일치)는 kb_rate(B9)가 같은 표본으로 잰다. L1 매칭 정규화는 B7 몫이다.

실행(루트): uv run --env-file .env python -m probiofit_backend.token_rate [--out 경로]
env: DATABASE_URL
"""

import argparse
import datetime as dt
import json
import os
import random
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import sqlalchemy as sa

SAMPLE_MAX = 200
SEED = 20261209  # 고정 시드(재현용). 바꾸면 결과 파일에 남는다.
SMALL_N = 50

# §4.5 D-1 키워드 집합: 한글 표기 + 2021 재분류 속 목록(대소문자 무시, 부분 일치).
KEYWORDS = [
    "프로바이오틱스",
    "유산균",
    "비피더스",
    "락토바실러스",
    "Lactobacillus",
    "Lacticaseibacillus",
    "Lactiplantibacillus",
    "Limosilactobacillus",
    "Ligilactobacillus",
    "Latilactobacillus",
    "Levilactobacillus",
    "Lentilactobacillus",
    "Bifidobacterium",
    "Streptococcus thermophilus",
    "Lactococcus",
    "Saccharomyces",
]
KEYWORD_RE = re.compile("|".join(re.escape(k) for k in KEYWORDS), re.IGNORECASE)

# §4.5 D-1 토큰 패턴: 기탁번호 + 알려진 균주 코드 사전(큐레이터가 관리, 시작은 PRD 예시).
ACCESSION_RE = re.compile(r"(ATCC|DSM|KCTC|KCCM|CGMCC|NCIMB|LMG|CNCM)\s*[A-Z]?-?\s*\d+")
KNOWN_CODES = ["GG", "LGG", "BB-12", "BB12", "HN019"]
CODE_RE = re.compile(
    r"(?<![A-Za-z0-9])(" + "|".join(re.escape(c) for c in KNOWN_CODES) + r")(?![A-Za-z0-9])"
)


def in_frame(row: dict) -> bool:
    return bool(KEYWORD_RE.search(f"{row.get('PRDLST_NM') or ''} {row.get('RAWMTRL_NM') or ''}"))


def strain_tokens(raw_material: str | None) -> list[str]:
    """RAWMTRL_NM에서 찾은 균주 ID 텍스트(없으면 빈 목록)."""
    text = raw_material or ""
    return [m.group(0) for m in ACCESSION_RE.finditer(text)] + [
        m.group(1) for m in CODE_RE.finditer(text)
    ]


def verdict(rate: float | None, n: int) -> str:
    if n == 0 or rate is None:
        return "산출 불가"
    v = "정상" if rate >= 0.20 else "주의" if rate >= 0.05 else "위험"
    return "주의" if v == "정상" and n < SMALL_N else v


@dataclass
class Measurement:
    frame_size: int
    n: int
    seed: int
    hits: int
    token_present_rate: float | None
    verdict: str
    small_sample: bool
    hit_examples: list[dict]


def draw_sample(
    rows: list[dict], seed: int = SEED, sample_max: int = SAMPLE_MAX
) -> tuple[int, list[dict]]:
    """(표본 틀 크기, 표본). kb_rate(B9)도 같은 표본을 쓴다."""
    frame = sorted((r for r in rows if in_frame(r)), key=lambda r: r["PRDLST_REPORT_NO"])
    return len(frame), random.Random(seed).sample(frame, min(sample_max, len(frame)))


def measure(rows: list[dict], seed: int = SEED, sample_max: int = SAMPLE_MAX) -> Measurement:
    """rows: 신고번호당 하나로 중복 제거한 C003 원천 행."""
    frame_size, sample = draw_sample(rows, seed, sample_max)
    hit_rows = [(r, strain_tokens(r.get("RAWMTRL_NM"))) for r in sample]
    hit_rows = [(r, t) for r, t in hit_rows if t]
    n = len(sample)
    rate = len(hit_rows) / n if n else None
    return Measurement(
        frame_size=frame_size,
        n=n,
        seed=seed,
        hits=len(hit_rows),
        token_present_rate=rate,
        verdict=verdict(rate, n),
        small_sample=n < sample_max,
        hit_examples=[
            {"report_no": r["PRDLST_REPORT_NO"], "tokens": t}
            for r, t in sorted(hit_rows, key=lambda x: x[0]["PRDLST_REPORT_NO"])
        ],
    )


def load_latest(conn: sa.Connection) -> list[dict]:
    """신고번호마다 가장 최근 수집본."""
    rows = conn.execute(
        sa.text(
            "SELECT DISTINCT ON (external_id) payload FROM raw_record "
            "WHERE source_id = 'S3' ORDER BY external_id, fetched_at DESC, id DESC"
        )
    ).scalars()
    return list(rows)


def gate_record(m: Measurement, run_id: int | None) -> dict:
    return {
        "dataset_id": "PBF-D01",
        "gates": {
            "token_present_rate": {
                "measured_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                "source_ingest_run": run_id,
                "keywords": KEYWORDS,
                "accession_pattern": ACCESSION_RE.pattern,
                "known_codes": KNOWN_CODES,
                **asdict(m),
                "thresholds": {"normal": 0.20, "caution": 0.05, "small_n": SMALL_N},
            }
        },
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="C003 token_present_rate(PBF-D01 게이트)")
    ap.add_argument("--out", default="backend/contracts/pbf-d01-gates.json")
    args = ap.parse_args(argv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.connect() as conn:
            rows = load_latest(conn)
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
    record = gate_record(measure(rows), run_id)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    g = record["gates"]["token_present_rate"]
    print(
        json.dumps(
            {k: g[k] for k in ("frame_size", "n", "hits", "token_present_rate", "verdict")},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
