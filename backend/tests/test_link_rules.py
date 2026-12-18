"""제품-균주 연결 검증 규칙: 원재료 원문 대조로 approve / reject / review."""

import pytest
from probiofit_backend.link_rules import (
    APPROVE,
    REJECT,
    REVIEW,
    Context,
    local_item,
    rec_nos,
    verify_l1,
    verify_l2,
    verify_trgm,
)
from probiofit_backend.species_match import SpeciesMatcher
from probiofit_backend.strain_token import Strain

Q180 = Strain(
    "lpl-q180", "Lactiplantibacillus", "plantarum", None, "Q180", (), ("Lactobacillus plantarum",)
)
CJ = Strain(
    "lpl-cjlp133",
    "Lactiplantibacillus",
    "plantarum",
    None,
    "CJLP133",
    (),
    ("Lactobacillus plantarum",),
)
NK175 = Strain("bbi-nk175", "Bifidobacterium", "bifidum", None, "NK175")
CAB = Strain("lla-cab701", "Lactococcus", "lactis", "lactis", "CAB701")
GENERA = frozenset({"lactobacillus", "lactiplantibacillus", "bifidobacterium", "lactococcus",
                    "lacticaseibacillus", "bacillus"})  # fmt: skip


def ctx(s, recs=(), same_species_l1=False):
    return Context(
        strain=s,
        recognition_nos=frozenset(recs),
        other_rec_nos=frozenset({"2013-11"}),
        other_designations=frozenset({"CJLP133", "Q180", "NK175"} - {s.strain_designation}),
        l1_same_species_others=same_species_l1,
        known_genera=GENERA,
    )


def test_rec_nos_normalized():
    assert rec_nos("과채유래유산균(L.plantarum CJLP133)(기능성원료인정제2013-011호)") == {"2013-11"}


def test_l1_token_with_own_recognition_no_approved():
    t = "과채유래유산균(L.plantarum CJLP133)(기능성원료인정제2013-11호), 덱스트린"
    v = verify_l1(t, "L.plantarum CJLP133", ctx(CJ, {"2013-11"}))
    assert (v.decision, v.rule) == (APPROVE, "L1-TOKEN+REC")


def test_l1_other_recognition_no_goes_to_review():
    t = "과채유래유산균(L.plantarum CJLP133)(제2020-1호)"
    assert verify_l1(t, None, ctx(CJ, {"2013-11"})).rule == "L1-REC-MISMATCH"


def test_l1_token_gone_rejected():
    assert verify_l1("덱스트린", "L.plantarum CJLP133", ctx(CJ)).decision == REJECT


def sp(s):
    return SpeciesMatcher([s], {"Lactobacillus plantarum": "Lactiplantibacillus plantarum"})


def test_l2_notified_generic_species_approved():
    t = "Lactiplantibacillus plantarum(고시형), 덱스트린"
    v = verify_l2(t, None, ctx(Q180), sp(Q180))
    assert (v.decision, v.rule) == (APPROVE, "L2-SPECIES")


def test_l2_only_in_other_recognized_material_rejected():
    t = "과채유래유산균(Lactobacillus plantarum)(제2013-11호)"
    assert verify_l2(t, None, ctx(Q180), sp(Q180)).rule == "L2-OTHER-REC"


def test_l2_own_recognized_material_goes_to_review():
    t = "식물유산균(Lactobacillus plantarum)(제2013-11호)"
    assert verify_l2(t, None, ctx(Q180, {"2013-11"}), sp(Q180)).decision == REVIEW


def test_l2_with_same_species_l1_rejected():
    t = "Lactiplantibacillus plantarum(고시형)"
    assert verify_l2(t, None, ctx(Q180, same_species_l1=True), sp(Q180)).decision == REJECT


@pytest.mark.parametrize(
    ("text", "item", "strain", "decision", "rule"),
    [
        ("Lactobacillus plantarum 1%, 덱스트린", "Lactobacillus plantarum 1%", Q180, APPROVE,
         "TRGM-SPECIES"),
        ("Lacticaseibacillus casei(고시형)", "Lacticaseibacillus casei", NK175, REJECT,
         "TRGM-OTHER-GENUS"),
        ("Bifidobacterium longum(고시형)", "Bifidobacterium longum", NK175, REJECT,
         "TRGM-OTHER-SPECIES"),
        ("Lactococcus lactis(고시형)", "Lactococcus lactis", CAB, REJECT, "TRGM-SUBSP-UNSPECIFIED"),
        ("Lactobacillus plantarum 사균체", "Lactobacillus plantarum 사균체", Q180, REJECT,
         "TRGM-NONLIVE"),
        ("유산균배양액분말(Lactobacillus plantarum)", "Lactobacillus plantarum", Q180, REJECT,
         "TRGM-NONLIVE"),
        ("L. plantarum LC27과 B. longum LC67", "L. plantarum LC27과 B. longum LC67", Q180, REJECT,
         "TRGM-OTHER-STRAIN"),
        ("LACTOBACILLUS PLANTRUM 100", "LACTOBACILLUS PLANTRUM 100", Q180, REVIEW, "TRGM-TYPO"),
        ("Bifidobacteriumbifidum분말", "Bifidobacteriumbifidum분말", NK175, APPROVE,
         "TRGM-SPECIES"),
    ],
)  # fmt: skip
def test_trgm_rules(text, item, strain, decision, rule):
    v = verify_trgm(text, item, ctx(strain))
    assert (v.decision, v.rule) == (decision, rule)


def test_trgm_same_species_l1_rejected():
    v = verify_trgm("Lactobacillus plantarum", "Lactobacillus plantarum", ctx(Q180, (), True))
    assert v.rule == "TRGM-SAME-SPECIES-L1"


def test_local_item_shrinks_unclosed_parenthesis():
    t = "혼합분말(Streptococcus thermophilus 22%, Lactobacillus plantarum 5%, " + "덱스트린, " * 40
    assert local_item(t, "Lactobacillus plantarum").strip() == "Lactobacillus plantarum 5%"


def test_apply_records_reviewer_and_keeps_review_pending(head_conn):
    import sqlalchemy as sa
    from probiofit_backend.link_verify import apply, classify_all

    head_conn.execute(
        sa.text(
            "INSERT INTO strain (id, genus, species, strain_designation, former_names, "
            "display_name) VALUES ('lpl-q180', 'Lactiplantibacillus', 'plantarum', 'Q180', "
            "'{Lactobacillus plantarum}', 'Q180')"
        )
    )
    head_conn.execute(
        sa.text(
            "INSERT INTO product (report_no, name, company, raw_material_text, chng_dt, source, "
            "strain_id_token_present) VALUES "
            "('2020-0001', 'A', '가', 'Lactiplantibacillus plantarum(고시형)', '2026-11-01', "
            "'C003', false), "
            "('2020-0002', 'B', '나', 'Lactobacillus plantarum 사균체', '2026-11-01', 'C003', "
            "false), "
            "('2020-0003', 'C', '다', 'LACTOBACILLUS PLANTRUM 100', '2026-11-01', 'C003', false)"
        )
    )
    head_conn.execute(
        sa.text(
            "INSERT INTO product_strain_link (product_id, strain_id, match_level, "
            "matched_source_string, source, candidate_score) VALUES "
            "('2020-0001', 'lpl-q180', 'L2', 'Lactiplantibacillus plantarum', 'C003_species', "
            "NULL), "
            "('2020-0002', 'lpl-q180', 'L2', 'Lactobacillus plantarum 사균체', 'trgm_candidate', "
            "1), "
            "('2020-0003', 'lpl-q180', 'L2', 'LACTOBACILLUS PLANTRUM 100', 'trgm_candidate', 0.8)"
        )
    )
    results = classify_all(head_conn, {"lpl-q180": frozenset({"2019-1"})})
    assert dict(apply(head_conn, results)) == {"approved": 1, "rejected": 1}
    rows = head_conn.execute(
        sa.text(
            "SELECT product_id, status, publishable, reviewer FROM product_strain_link "
            "ORDER BY product_id"
        )
    ).all()
    assert [tuple(r) for r in rows] == [
        ("2020-0001", "approved", True, "agent:link_verify/L2-SPECIES"),
        ("2020-0002", "rejected", False, "agent:link_verify/TRGM-NONLIVE"),
        ("2020-0003", "pending", False, None),
    ]
    assert len(classify_all(head_conn, {})) == 1  # 재실행은 남은 pending만 본다


@pytest.mark.parametrize(
    ("text", "item", "rule"),
    [
        ("유산균(Lactobacillus plantarum(299v))", "Lactobacillus plantarum", "TRGM-OTHER-STRAIN"),
        ("Lactobacillus plantarum 299v", "Lactobacillus plantarum 299v", "TRGM-OTHER-STRAIN"),
        ("Lactobacillus plantarum BORI", "Lactobacillus plantarum BORI", "TRGM-OTHER-STRAIN"),
        ("덱스트린, 비타민C", "Lactobacillus plantarum", "TRGM-STALE"),
        ("혼합분말(Lactobacillus plantarum(1.0×E10cfu/g 이상) 49%", "Lactobacillus plantarum",
         "TRGM-SPECIES"),
    ],
)  # fmt: skip
def test_trgm_labels_and_stale(text, item, rule):
    assert verify_trgm(text, item, ctx(Q180)).rule == rule


def test_trgm_uppercase_subsp_read():
    blo = Strain("blo-nk46", "Bifidobacterium", "longum", None, "NK46")
    t = "Bifidobacterium longum SUBSP. infantis"
    assert verify_trgm(t, t, ctx(blo)).rule == "TRGM-OTHER-SUBSP"


def test_rec_no_needs_left_boundary():
    assert rec_nos("12020-1호") == set()
