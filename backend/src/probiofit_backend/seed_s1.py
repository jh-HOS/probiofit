"""S1 고시형 프로바이오틱스 19종 수동 시드(SESSION_PLAN B4, PRD §4.1 S1, F-2, PBF-D03).

입력(backend/seeds/s1/): notified_item.csv(19종 공통 기능성 문구·주의사항·출처 1행),
notified_species.csv(원문 표기와 현행 학명 19행), species_mapping.csv(2021 재분류 구→현행).
적재 전 검사: 19행, id·현행 학명 중복 없음, 원문 표기가 학명 정규화로 current_name이 되는지.
approval(type=notified, level=species, source=mfds_code, domains={D1})과 species_mapping에 넣고,
종마다 종 수준 strain 행(id sp-…, strain_designation NULL, 식약처 고시 목록이라 새 행은 verified,
기존 kb_status는 보존)과 approval_strain(link_basis notified_species)도 넣는다.
학명·이전 학명·표시명은 CSV가 기준이라 매번 덮어쓴다. 재실행은 멱등이다.

실행(루트): uv run --env-file .env python -m probiofit_backend.seed_s1 [--dir 경로]
env: DATABASE_URL
"""

import argparse
import csv
import json
import os
from dataclasses import dataclass
from pathlib import Path

import sqlalchemy as sa

from probiofit_backend.ingest_gate import check_ingest
from probiofit_backend.species import SpeciesNormalizer

SOURCE_ID = "S1"
EXPECTED_SPECIES = 19
DEFAULT_DIR = Path("backend/seeds/s1")


class SeedError(ValueError):
    pass


def species_strain_id(notified_id: str) -> str:
    return "sp-" + notified_id.removeprefix("notified-")


def parse_species(current_name: str) -> tuple[str, str, str | None]:
    """'X y' 또는 'X y subsp. z' → (속, 종, 아종)."""
    parts = current_name.split()
    if len(parts) == 2:
        return parts[0], parts[1], None
    if len(parts) == 4 and parts[2] == "subsp.":
        return parts[0], parts[1], parts[3]
    raise SeedError(f"학명 형식 오류: {current_name}")


@dataclass(frozen=True)
class Seed:
    item: dict[str, str]
    species: list[dict[str, str]]
    mapping: dict[str, str]
    mapping_source: dict[str, str]


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_seed(folder: Path) -> Seed:
    items = _rows(folder / "notified_item.csv")
    if len(items) != 1:
        raise SeedError(f"notified_item.csv는 1행이어야 함({len(items)}행)")
    rows = _rows(folder / "species_mapping.csv")
    mapping = {r["old_name"]: r["current_name"] for r in rows}
    sources = {r["old_name"]: r["source"] for r in rows}
    return Seed(items[0], _rows(folder / "notified_species.csv"), mapping, sources)


def validate(seed: Seed) -> None:
    sp = seed.species
    if len(sp) != EXPECTED_SPECIES:
        raise SeedError(f"고시형 종은 {EXPECTED_SPECIES}행이어야 함({len(sp)}행)")
    for col in ("id", "current_name"):
        values = [r[col] for r in sp]
        dup = sorted({v for v in values if values.count(v) > 1})
        if dup:
            raise SeedError(f"{col} 중복: {dup}")
    norm = SpeciesNormalizer(seed.mapping, [r["current_name"] for r in sp])
    bad = []
    for r in sp:
        try:
            got = norm.normalize(r["notice_name"])
        except ValueError as exc:  # UnknownName·AmbiguousName
            got = f"오류({exc})"
        if got != r["current_name"]:
            bad.append(f"{r['notice_name']} → {got} ≠ {r['current_name']}")
    if bad:
        raise SeedError("원문 표기 정규화 불일치: " + "; ".join(bad))
    for col in ("function_text_raw", "caution_text_raw", "source_url", "checked_at"):
        if not seed.item.get(col, "").strip():
            raise SeedError(f"notified_item.csv {col} 비어 있음")


def _upsert_species_strain(conn: sa.Connection, seed: Seed, r: dict[str, str]) -> None:
    cur = r["current_name"]
    genus, species, sub = parse_species(cur)
    former = [r["notice_name"]] if r["notice_name"] != cur else []
    former += [old for old, new in seed.mapping.items() if new == cur and old not in former]
    sid = species_strain_id(r["id"])
    conn.execute(
        sa.text(
            "INSERT INTO strain (id, genus, species, subspecies, strain_designation, "
            "former_names, display_name, kb_status) "
            "VALUES (:id, :genus, :species, :sub, NULL, :former, :display, 'verified') "
            "ON CONFLICT (id) DO UPDATE SET genus = EXCLUDED.genus, species = EXCLUDED.species, "
            "subspecies = EXCLUDED.subspecies, former_names = EXCLUDED.former_names, "
            "display_name = EXCLUDED.display_name"
        ),
        {
            "id": sid,
            "genus": genus,
            "species": species,
            "sub": sub,
            "former": former,
            "display": cur,
        },
    )
    conn.execute(
        sa.text(
            "INSERT INTO approval_strain (approval_id, strain_id, link_basis) "
            "VALUES (:a, :s, 'notified_species') "
            "ON CONFLICT (approval_id, strain_id) DO UPDATE SET link_basis = EXCLUDED.link_basis"
        ),
        {"a": r["id"], "s": sid},
    )


def load(conn: sa.Connection, seed: Seed) -> dict[str, int]:
    validate(seed)
    check_ingest(conn, SOURCE_ID)
    for old, cur in seed.mapping.items():
        conn.execute(
            sa.text(
                "INSERT INTO species_mapping (old_name, current_name, source) VALUES (:o, :c, :s) "
                "ON CONFLICT (old_name) DO UPDATE SET current_name = EXCLUDED.current_name, "
                "source = EXCLUDED.source"
            ),
            {"o": old, "c": cur, "s": seed.mapping_source[old]},
        )
    item = seed.item
    for r in seed.species:
        caution = item["caution_text_raw"]
        if r.get("note"):
            caution = f"{caution}; {r['note']}"
        conn.execute(
            sa.text(
                "INSERT INTO approval (id, type, recognition_no, ingredient_name, "
                "function_text_raw, caution_text_raw, level, source, domains) "
                "VALUES (:id, 'notified', NULL, :name, :fn, :caution, 'species', 'mfds_code', "
                "ARRAY['D1']) "
                "ON CONFLICT (id) DO UPDATE SET ingredient_name = EXCLUDED.ingredient_name, "
                "function_text_raw = EXCLUDED.function_text_raw, "
                "caution_text_raw = EXCLUDED.caution_text_raw, domains = EXCLUDED.domains"
            ),
            {
                "id": r["id"],
                "name": r["current_name"],
                "fn": item["function_text_raw"],
                "caution": caution,
            },
        )
        _upsert_species_strain(conn, seed, r)
    counts = (
        conn.execute(
            sa.text(
                "SELECT (SELECT count(*) FROM approval WHERE type = 'notified') AS notified, "
                "(SELECT count(*) FROM species_mapping) AS species_mapping, "
                "(SELECT count(*) FROM strain WHERE id LIKE 'sp-%') AS species_strains, "
                "(SELECT count(*) FROM approval_strain "
                "WHERE link_basis = 'notified_species') AS species_links"
            )
        )
        .mappings()
        .one()
    )
    return dict(counts)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="S1 고시형 19종 시드")
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = ap.parse_args(argv)
    seed = read_seed(args.dir)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            counts = load(conn, seed)
    finally:
        engine.dispose()
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
