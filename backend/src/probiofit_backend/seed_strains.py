"""개별인정 균주 시드: 식약처 I-0040 균주 원료에서 균주명이 분명한 것만 strain 표에 넣는다.

입력 backend/seeds/strains/individual_strains.csv(사람이 docs/individual-strains.md에서 정리).
제외: 균주명 없는 복합물(드시모네·AB-LIFE·리스펙타 등), 열처리배양건조물(사균), D1~D4 밖 기능성만
있는 원료. 적재 전 검사: id·(학명, 균주명) 중복 없음, 인정번호마다 수집된 I-0040 원료명에 종소명과
균주명이 들어 있어야 한다(오타·잘못된 번호 차단). 새 행은 kb_status candidate, 이미 있는 행은
이름 필드만 갱신하고 kb_status·금기 표시는 보존한다. 재실행 멱등. 공개는 근거 연결·검수·발행 뒤다.

실행(루트): uv run --env-file .env python -m probiofit_backend.seed_strains [--csv 경로]
env: DATABASE_URL
"""

import argparse
import csv
import json
import os
import re
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from probiofit_backend.ingest_gate import check_ingest

SOURCE_ID = "S4"
DEFAULT_CSV = Path("backend/seeds/strains/individual_strains.csv")
COLUMNS = [
    "id",
    "genus",
    "species",
    "subspecies",
    "strain_designation",
    "former_names",
    "recognition_nos",
]


class SeedError(ValueError):
    pass


def _key(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.lower())


def read_rows(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise SeedError(f"열이 {COLUMNS}이어야 함({reader.fieldnames})")
        rows = list(reader)
    out = []
    for r in rows:
        sub = r["subspecies"].strip() or None
        name = f"{r['genus']} {r['species']}" + (f" subsp. {sub}" if sub else "")
        out.append(
            {
                "id": r["id"].strip(),
                "genus": r["genus"].strip(),
                "species": r["species"].strip(),
                "subspecies": sub,
                "designation": r["strain_designation"].strip(),
                "former": [x.strip() for x in r["former_names"].split("|") if x.strip()],
                "display": f"{name} {r['strain_designation'].strip()}",
                "recognition_nos": [x.strip() for x in r["recognition_nos"].split("|") if x],
            }
        )
    return out


def validate(rows: list[dict[str, Any]], i0040: dict[str, list[str]]) -> None:
    """i0040: 인정번호 → 수집된 원료명 목록(같은 번호에 원료가 여럿일 수 있음)."""
    if not rows:
        raise SeedError("균주 행이 없음")
    for key in ("id", "display"):
        values = [r[key] for r in rows]
        dup = sorted({v for v in values if values.count(v) > 1})
        if dup:
            raise SeedError(f"{key} 중복: {dup}")
    bad = []
    for r in rows:
        if not r["designation"] or not r["recognition_nos"]:
            bad.append(f"{r['id']}: 균주명·인정번호 필수")
            continue
        for no in r["recognition_nos"]:
            names = i0040.get(no, [])
            if not any(
                r["species"] in n.lower() and _key(r["designation"]) in _key(n) for n in names
            ):
                bad.append(f"{r['id']}: 인정 {no} 원료명에 {r['species']} {r['designation']} 없음")
    if bad:
        raise SeedError("I-0040 대조 실패: " + "; ".join(bad))


def load_i0040(conn: sa.Connection) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    rows = conn.execute(
        sa.text(
            "SELECT DISTINCT payload->>'HF_FNCLTY_MTRAL_RCOGN_NO' AS no, "
            "payload->>'APLC_RAWMTRL_NM' AS name FROM raw_record WHERE source_id = :s"
        ),
        {"s": SOURCE_ID},
    )
    for no, name in rows:
        if no and name:
            out.setdefault(no, []).append(name)
    return out


def load(conn: sa.Connection, rows: list[dict[str, Any]]) -> dict[str, int]:
    check_ingest(conn, SOURCE_ID)
    validate(rows, load_i0040(conn))
    before = conn.execute(sa.text("SELECT count(*) FROM strain")).scalar()
    for r in rows:
        conn.execute(
            sa.text(
                "INSERT INTO strain (id, genus, species, subspecies, strain_designation, "
                "former_names, display_name) "
                "VALUES (:id, :genus, :species, :subspecies, :designation, :former, :display) "
                "ON CONFLICT (id) DO UPDATE SET genus = EXCLUDED.genus, "
                "species = EXCLUDED.species, subspecies = EXCLUDED.subspecies, "
                "strain_designation = EXCLUDED.strain_designation, "
                "former_names = EXCLUDED.former_names, display_name = EXCLUDED.display_name"
            ),
            r,
        )
    after = conn.execute(sa.text("SELECT count(*) FROM strain")).scalar()
    return {"seed_rows": len(rows), "inserted": after - before, "strain_total": after}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="개별인정 균주 시드")
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = ap.parse_args(argv)
    rows = read_rows(args.csv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            result = load(conn, rows)
    finally:
        engine.dispose()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
