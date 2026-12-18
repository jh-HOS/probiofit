"""S2 WGO 2023 PMID 읽기 목록 시드(SESSION_PLAN B5, PRD §4.1 S2, §4.4 L-S2, §4.6 iii).

L-S2 결과 S2는 reading_list_only다(마이그레이션 0009). 입력 CSV는 pmid, mapped_domain, wgo_ref
세 열만 받는다. wgo_ref는 가이드라인 참고문헌 번호로 git 추적용이며 DB에 넣지 않는다. 균주 표기·
적응증·근거 수준 열이 있으면 거부한다(WGO 텍스트 저장·등급 복사 방지). PMID 1개당 wgo_seed_row
1행(status pending)을 만들고, 같은 PMID 행이 이미 있으면 건너뛰므로 재실행은 멱등이다.

PMID는 2026-12-10 PubMed ECitMatch로 찾고 ESummary로 저자·연도·제목을 원 문헌과 대조했다.
D1 관련 절만 담았다: 성인 IBS(참고문헌 67~89), 성인 기능성 변비(90~101), 소아 기능성 복통·IBS
(171~175). 94(EFSA 의견서)와 97(일본 학술지)은 PubMed에 없어 뺐다. D2~D4는 WGO가 다루지 않는다.

실행(루트): uv run --env-file .env python -m probiofit_backend.seed_s2 [--csv 경로]
env: DATABASE_URL
"""

import argparse
import csv
import json
import os
import re
from pathlib import Path

import sqlalchemy as sa

from probiofit_backend.ingest_gate import check_ingest

SOURCE_ID = "S2"
COLUMNS = ["pmid", "mapped_domain", "wgo_ref"]
DOMAINS = {"D1", "D2", "D3", "D4"}
PMID = re.compile(r"^[1-9][0-9]{0,8}$")
DEFAULT_CSV = Path("backend/seeds/s2/wgo_reading_list.csv")


class SeedError(ValueError):
    pass


def read_seed(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise SeedError(f"열은 {COLUMNS}만 허용(받음 {reader.fieldnames})")
        return list(reader)


def validate(rows: list[dict[str, str]]) -> None:
    if not rows:
        raise SeedError("행이 없음")
    pmids = [r["pmid"] for r in rows]
    bad = [p for p in pmids if not PMID.fullmatch(p)]
    if bad:
        raise SeedError(f"PMID 형식 오류: {bad}")
    dup = sorted({p for p in pmids if pmids.count(p) > 1})
    if dup:
        raise SeedError(f"PMID 중복: {dup}")
    bad = [r["pmid"] for r in rows if r["mapped_domain"] not in DOMAINS]
    if bad:
        raise SeedError(f"mapped_domain은 D1~D4: {bad}")


def load(conn: sa.Connection, rows: list[dict[str, str]]) -> dict[str, int]:
    validate(rows)
    check_ingest(conn, SOURCE_ID)
    mode = conn.execute(
        sa.text("SELECT fallback_mode FROM source_registry WHERE source_id = :s"), {"s": SOURCE_ID}
    ).scalar_one()
    if mode != "reading_list_only":
        raise SeedError(f"S2 fallback_mode가 reading_list_only가 아님({mode})")
    inserted = 0
    for r in rows:
        inserted += conn.execute(
            sa.text(
                "INSERT INTO wgo_seed_row (strain_text, mapped_domain, cited_pmids) "
                "SELECT NULL, :d, ARRAY[:p] WHERE NOT EXISTS (SELECT 1 FROM wgo_seed_row "
                "WHERE strain_text IS NULL AND cited_pmids = ARRAY[:p])"
            ),
            {"d": r["mapped_domain"], "p": r["pmid"]},
        ).rowcount
    total = conn.execute(
        sa.text("SELECT count(*) FROM wgo_seed_row WHERE strain_text IS NULL")
    ).scalar_one()
    return {"input": len(rows), "inserted": inserted, "reading_list_rows": total}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="S2 WGO PMID 읽기 목록 시드")
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = ap.parse_args(argv)
    rows = read_seed(args.csv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            counts = load(conn, rows)
    finally:
        engine.dispose()
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
