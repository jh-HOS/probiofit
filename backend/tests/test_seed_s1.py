"""B4 고시형 19종 시드: 실제 CSV 검사, 19행 적재·멱등, 적재 게이트, 잘못된 시드 거부."""

import dataclasses

import pytest
import sqlalchemy as sa
from alembic import command
from probiofit_backend.ingest_gate import IngestDenied
from probiofit_backend.seed_s1 import (
    DEFAULT_DIR,
    SeedError,
    load,
    parse_species,
    read_seed,
    species_strain_id,
    validate,
)
from probiofit_backend.species import SpeciesNormalizer

SEED = read_seed(DEFAULT_DIR)


def test_real_seed_is_valid_and_every_old_name_maps_to_a_notified_species():
    validate(SEED)
    current = {r["current_name"] for r in SEED.species}
    assert set(SEED.mapping.values()) <= current
    norm = SpeciesNormalizer(SEED.mapping, current)
    for old, cur in SEED.mapping.items():
        assert norm.normalize(old) == cur


@pytest.mark.parametrize(
    ("change", "msg"),
    [
        (lambda sp: sp[:-1], "19행"),
        (lambda sp: [*sp[:-1], {**sp[-1], "id": sp[0]["id"]}], "id 중복"),
        (lambda sp: [{**sp[0], "current_name": "Lactobacillus casei"}, *sp[1:]], "불일치"),
    ],
)
def test_invalid_seed_is_rejected(change, msg):
    bad = dataclasses.replace(SEED, species=change(list(SEED.species)))
    with pytest.raises(SeedError, match=msg):
        validate(bad)


@pytest.fixture
def engine(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    yield eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE approval, species_mapping, strain CASCADE"))
        c.execute(sa.text("UPDATE source_registry SET ingest_allowed = 'unverified'"))
    eng.dispose()


def test_load_is_idempotent(engine):
    with engine.begin() as c:
        first = load(c, SEED)
    with engine.begin() as c:
        again = load(c, SEED)
        row = (
            c.execute(sa.text("SELECT * FROM approval WHERE id = 'notified-l-rhamnosus'"))
            .mappings()
            .one()
        )
        ef = c.execute(
            sa.text("SELECT caution_text_raw FROM approval WHERE id = 'notified-e-faecium'")
        ).scalar_one()
        src = c.execute(
            sa.text("SELECT source FROM species_mapping WHERE old_name = 'Lactobacillus casei'")
        ).scalar_one()
    assert src.startswith("Zheng et al. 2020")  # CSV 출처가 그대로 들어간다
    assert (
        first
        == again
        == {
            "notified": 19,
            "species_mapping": 7,
            "species_strains": 19,
            "species_links": 19,
        }
    )
    assert (row["type"], row["level"], row["source"], row["recognition_no"]) == (
        "notified",
        "species",
        "mfds_code",
        None,
    )
    assert row["ingredient_name"] == "Lacticaseibacillus rhamnosus"
    assert "배변활동" in row["function_text_raw"] and "항생제 내성" in ef


def test_gate_blocks_seed(engine):
    with engine.begin() as c:
        c.execute(
            sa.text("UPDATE source_registry SET ingest_allowed = 'denied' WHERE source_id = 'S1'")
        )
    with engine.begin() as c, pytest.raises(IngestDenied):
        load(c, SEED)


def test_parse_species_and_id():
    assert parse_species("Lactobacillus acidophilus") == ("Lactobacillus", "acidophilus", None)
    assert parse_species("Bifidobacterium animalis subsp. lactis") == (
        "Bifidobacterium",
        "animalis",
        "lactis",
    )
    assert species_strain_id("notified-b-animalis-lactis") == "sp-b-animalis-lactis"
    with pytest.raises(SeedError, match="학명 형식"):
        parse_species("Lactobacillus")


def test_species_strain_rows_links_domains_and_kb_status(engine):
    with engine.begin() as c:
        load(c, SEED)
        c.execute(sa.text("UPDATE strain SET kb_status = 'candidate' WHERE id = 'sp-l-casei'"))
    with engine.begin() as c:
        load(c, SEED)
        casei = c.execute(sa.text("SELECT * FROM strain WHERE id = 'sp-l-casei'")).mappings().one()
        sub = (
            c.execute(sa.text("SELECT * FROM strain WHERE id = 'sp-b-animalis-lactis'"))
            .mappings()
            .one()
        )
        link = c.execute(
            sa.text(
                "SELECT strain_id, link_basis FROM approval_strain "
                "WHERE approval_id = 'notified-l-casei'"
            )
        ).one()
        doms = c.execute(sa.text("SELECT DISTINCT domains FROM approval")).scalars().all()
    assert casei["kb_status"] == "candidate"  # 기존 값 보존
    assert casei["strain_designation"] is None
    assert casei["former_names"] == ["Lactobacillus casei"]  # 원문과 같으면 중복 없이 매핑 구명
    assert (sub["subspecies"], sub["kb_status"], sub["display_name"]) == (
        "lactis",
        "verified",
        "Bifidobacterium animalis subsp. lactis",
    )
    assert tuple(link) == ("sp-l-casei", "notified_species")
    assert doms == [["D1"]]
