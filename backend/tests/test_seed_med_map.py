"""B10 약 카테고리 매핑: 7개 전부·ATC 그룹·엔진 값 대응, 출처 team, 적재 멱등, 입력 거부."""

import re
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from probiofit_backend.seed_med_map import (
    ATC_GROUPS,
    DEFAULT_CSV,
    ENGINE_CATEGORY,
    SeedError,
    load,
    read_seed,
    validate,
)

ROWS = read_seed(DEFAULT_CSV)
ENGINE_INPUT = Path("engine/src/input.ts")


def engine_medications() -> set[str]:
    block = re.search(r"MEDICATIONS = \[(.*?)\]", ENGINE_INPUT.read_text("utf-8"), re.S)
    assert block
    return set(re.findall(r'"([a-z_]+)"', block.group(1)))


def test_real_seed_covers_all_seven_categories():
    validate(ROWS)
    assert len(ATC_GROUPS) == 7
    assert {r["med_category"] for r in ROWS} == set(ATC_GROUPS)
    assert len(ROWS) == 41


def test_categories_map_to_every_engine_medication_except_other():
    assert set(ENGINE_CATEGORY) == set(ATC_GROUPS)
    assert set(ENGINE_CATEGORY.values()) == engine_medications() - {"other"}


def test_source_column_is_not_accepted_from_csv(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text(
        "med_category,ingredient_name,ingredient_code,source\nantibiotic,amoxicillin,J01CA04,DUR\n",
        "utf-8",
    )
    with pytest.raises(SeedError, match="열은"):
        read_seed(p)


def row(cat="antibiotic", name="amoxicillin", code="J01CA04"):
    return {"med_category": cat, "ingredient_name": name, "ingredient_code": code}


def full(*extra):
    return [*ROWS, *extra]


@pytest.mark.parametrize(
    ("rows", "msg"),
    [
        ([], "행이 없음"),
        ([row()], "성분이 없는 카테고리"),
        (full(row(cat="other")), "모르는 카테고리"),
        (full(row(name="Amoxicillin")), "INN"),
        (full(row(name="아목시실린")), "INN"),
        (full(row(code="J01CA4")), "형식"),
        (full(row(name="metformin x", code="A10BA02")), "ATC 그룹"),
        (full(row(cat="high_dose_steroid", name="betamethasone", code="D07AC01")), "ATC 그룹"),
        (full(row()), "중복"),
    ],
)
def test_invalid_rows_are_rejected(rows, msg):
    with pytest.raises(SeedError, match=msg):
        validate(rows)


@pytest.fixture
def engine(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE med_category_map"))
    eng.dispose()


def test_load_is_idempotent_with_team_source(engine):
    with engine.begin() as c:
        first = load(c, ROWS)
    with engine.begin() as c:
        again = load(c, ROWS)
        sources = c.execute(
            sa.text("SELECT DISTINCT source, source_row_id FROM med_category_map")
        ).all()
        uncoded = c.execute(
            sa.text("SELECT count(*) FROM med_category_map WHERE ingredient_code IS NULL")
        ).scalar_one()
    assert first == {"input": 41, **counts(inserted=41), "team_rows": 41, "categories": 7}
    assert again == {"input": 41, **counts(), "team_rows": 41, "categories": 7}
    assert sources == [("team", None)]
    assert uncoded == 0


def counts(inserted=0, updated=0, skipped_non_team=0, deleted=0):
    return {
        "inserted": inserted,
        "updated": updated,
        "skipped_non_team": skipped_non_team,
        "deleted": deleted,
    }


def test_csv_is_authority_for_team_rows_and_dur_rows_are_kept(engine):
    with engine.begin() as c:
        load(c, ROWS)
        c.execute(
            sa.text(
                "UPDATE med_category_map SET ingredient_code = 'J01CA01' "
                "WHERE ingredient_name = 'amoxicillin'"
            )
        )
        c.execute(
            sa.text(
                "INSERT INTO med_category_map (med_category, ingredient_name, ingredient_code) "
                "VALUES ('antibiotic', 'penicillin', 'J01CE01')"
            )
        )
        c.execute(
            sa.text(
                "UPDATE med_category_map SET source = 'DUR', source_row_id = 'D1', "
                "ingredient_code = NULL WHERE ingredient_name = 'cefaclor'"
            )
        )
        result = load(c, ROWS)
        amox, cefaclor_src, penicillin = c.execute(
            sa.text(
                "SELECT (SELECT ingredient_code FROM med_category_map "
                "WHERE ingredient_name = 'amoxicillin'), "
                "(SELECT source FROM med_category_map WHERE ingredient_name = 'cefaclor'), "
                "(SELECT count(*) FROM med_category_map WHERE ingredient_name = 'penicillin')"
            )
        ).one()
    assert result == {
        "input": 41,
        **counts(updated=1, skipped_non_team=1, deleted=1),
        "team_rows": 40,
        "categories": 7,
    }
    assert (amox, cefaclor_src, penicillin) == ("J01CA04", "DUR", 0)


def test_map_is_not_referenced_by_kb_engine_or_web_code():
    # 백엔드 전용·KB 미배포·경고 출처 인용 금지(§4.1 S7): 시드 밖 코드가 테이블을 읽지 않는다.
    roots = [Path("engine/src"), Path("web/src"), Path("admin/src"), Path("backend/src")]
    assert all(r.is_dir() for r in roots)
    allowed = {Path("backend/src/probiofit_backend/seed_med_map.py")}
    hits = [
        p
        for root in roots
        for p in root.rglob("*")
        if p.suffix in {".py", ".ts", ".tsx", ".js", ".mjs"}
        and p not in allowed
        and "med_category_map" in p.read_text("utf-8")
    ]
    assert hits == []
