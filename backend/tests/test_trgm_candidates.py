"""B8 pg_trgm 후보: pending L2로만 생성, 자동 확정 없음(DB 트리거), 기존 연결 보존, 재실행 멱등."""

import pytest
import sqlalchemy as sa
from probiofit_backend.l1_link import propose_l1_links
from probiofit_backend.trgm_candidates import propose_trgm_candidates, strain_names


def test_strain_names_cover_former_genus_abbreviation_and_subspecies():
    names, epithets, genera = strain_names("Bifidobacterium", "animalis", "lactis", [])
    assert "Bifidobacterium animalis" in names and "B. animalis" in names
    assert "Bifidobacterium lactis" in names and "B. lactis" in names
    assert (epithets, genera) == (["animalis", "lactis"], ["Bifidobacterium"])
    names, epithets, genera = strain_names(
        "Lacticaseibacillus", "rhamnosus", None, ["Lactobacillus rhamnosus"]
    )
    assert {"Lacticaseibacillus rhamnosus", "Lactobacillus rhamnosus", "L. rhamnosus"} <= set(names)
    assert (epithets, genera) == (["rhamnosus"], ["Lacticaseibacillus", "Lactobacillus"])
    # 아종 절이 있는 이전 이름은 아종을 종소명으로(casei 제품을 후보로 내지 않음), 한 단어는 건너뜀
    _, epithets, _ = strain_names(
        "L",
        "rhamnosus",
        None,
        ["Lactobacillus casei subsp. rhamnosus", "X", "Lactobacillus casei rhamnosus"],
    )
    assert epithets == ["rhamnosus"]


def seed(conn):
    conn.execute(
        sa.text(
            "INSERT INTO strain (id, genus, species, subspecies, strain_designation, "
            "culture_collection_tokens, former_names, display_name) VALUES "
            "('lrh-gg', 'Lacticaseibacillus', 'rhamnosus', NULL, 'GG', '{ATCC 53103}', "
            "'{Lactobacillus rhamnosus}', 'LGG'), "
            "('ban-bb12', 'Bifidobacterium', 'animalis', 'lactis', 'BB-12', '{}', '{}', 'BB-12')"
        )
    )
    products = [
        ("2020-0001", "C003", "Lactobacillus ramnosus, 비타민 C"),  # 오타 + 이전 속명
        ("2020-0002", "C003", "Lactobacillus acidophilus, 프락토올리고당"),  # 속만 같음
        ("2020-0003", "C003", "락토바실러스 람노서스"),  # 한글(미지원)
        ("2020-0004", "C003", "B. animalis ssp, lactis(BB-12), L. rhamnosus"),
        ("2020-0005", "manual", "Lactobacillus rhamnosus"),  # C003만 대상
        ("2020-0006", "C003", "Lactobacillus rhamnosus GG"),  # 이미 수작업 L1
        ("2020-0007", "C003", "Lactococcus lactis, rhamnosus"),  # 다른 속 lactis, 속 없는 종소명
        ("2020-0008", "C003", "Lactococcus rhamnosus"),  # 속 조건(Lactobacillus와 strict 0.3)
    ]
    for no, source, raw in products:
        conn.execute(
            sa.text(
                "INSERT INTO product (report_no, name, company, raw_material_text, chng_dt, "
                "source, strain_id_token_present) "
                "VALUES (:n, 'p', 'c', :r, '2026-11-01', :s, false)"
            ),
            {"n": no, "r": raw, "s": source},
        )
    conn.execute(
        sa.text(
            "INSERT INTO product_strain_link (product_id, strain_id, match_level, publishable, "
            "manual_source_url, source, status, reviewer, reviewed_at) VALUES "
            "('2020-0006', 'lrh-gg', 'L1', true, 'https://example.org/p', 'manual', "
            "'approved', 'r3', now())"
        )
    )


def links(conn):
    return conn.execute(
        sa.text(
            "SELECT product_id, strain_id, match_level, source, status, publishable, "
            "matched_source_string FROM product_strain_link ORDER BY product_id, strain_id"
        )
    ).all()


def test_candidates_are_pending_l2_only_and_rerun_is_idempotent(head_conn):
    seed(head_conn)
    counts = propose_trgm_candidates(head_conn)
    assert (counts["threshold"], counts["candidates"], counts["inserted"]) == (0.3, 4, 3)
    assert counts["already_linked"] == 1  # 수작업 L1 보존
    assert links(head_conn) == [
        ("2020-0001", "lrh-gg", "L2", "trgm_candidate", "pending", False, "Lactobacillus ramnosus"),
        ("2020-0004", "ban-bb12", "L2", "trgm_candidate", "pending", False, "B. animalis ssp"),
        ("2020-0004", "lrh-gg", "L2", "trgm_candidate", "pending", False, "L. rhamnosus"),
        ("2020-0006", "lrh-gg", "L1", "manual", "approved", True, None),
    ]
    scores = head_conn.execute(
        sa.text("SELECT candidate_score FROM product_strain_link WHERE source = 'trgm_candidate'")
    ).scalars()
    assert all(0.3 <= s <= 1 for s in scores)
    again = propose_trgm_candidates(head_conn)
    assert (again["inserted"], again["removed_pending"], again["refreshed_pending"]) == (0, 0, 0)


def test_threshold_is_tunable_and_validated(head_conn):
    seed(head_conn)
    assert propose_trgm_candidates(head_conn, threshold=1.0)["candidates"] == 3
    with pytest.raises(ValueError):
        propose_trgm_candidates(head_conn, threshold=0)


def test_pending_candidate_is_refreshed_when_raw_material_changes(head_conn):
    seed(head_conn)
    propose_trgm_candidates(head_conn)
    head_conn.execute(
        sa.text(
            "UPDATE product SET raw_material_text = 'Lactobacillus rhamnosus' "
            "WHERE report_no = '2020-0001'"
        )
    )
    assert propose_trgm_candidates(head_conn)["refreshed_pending"] == 1
    row = head_conn.execute(
        sa.text(
            "SELECT matched_source_string, candidate_score FROM product_strain_link "
            "WHERE product_id = '2020-0001'"
        )
    ).one()
    assert tuple(row) == ("Lactobacillus rhamnosus", 1.0)


def test_l1_exact_match_supersedes_unreviewed_trgm_candidate(head_conn):
    seed(head_conn)
    propose_trgm_candidates(head_conn)
    head_conn.execute(
        sa.text(
            "UPDATE product_strain_link SET status = 'rejected', reviewer = 'r3', "
            "reviewed_at = now() WHERE product_id = '2020-0004' AND strain_id = 'lrh-gg'"
        )
    )
    head_conn.execute(  # 증분 수집으로 기탁번호가 들어옴
        sa.text(
            "UPDATE product SET raw_material_text = raw_material_text || ', ATCC 53103' "
            "WHERE report_no IN ('2020-0001', '2020-0004')"
        )
    )
    counts = propose_l1_links(head_conn)
    # 0001 rhamnosus(기탁번호), 0004 BB-12(아종 절 뒤 명칭) 대체, 0004 rhamnosus는 rejected라 보존
    assert (counts["superseded_weaker"], counts["blocked_by_reviewed"]) == (2, 1)
    got = {(r.product_id, r.strain_id): (r.match_level, r.source) for r in links(head_conn)}
    assert got[("2020-0001", "lrh-gg")] == ("L1", "C003_token")
    assert got[("2020-0004", "ban-bb12")] == ("L1", "C003_token")
    assert got[("2020-0004", "lrh-gg")] == ("L2", "trgm_candidate")  # 사람이 본 행은 보존
    assert propose_trgm_candidates(head_conn)["inserted"] == 0  # L1 위에 후보를 다시 만들지 않음


def test_changed_raw_material_cleans_up_and_rejected_is_not_recreated(head_conn):
    seed(head_conn)
    propose_trgm_candidates(head_conn)
    head_conn.execute(
        sa.text(
            "UPDATE product_strain_link SET status = 'approved', reviewer = 'r3', "
            "reviewed_at = now() WHERE product_id = '2020-0001'"
        )
    )
    head_conn.execute(
        sa.text(
            "UPDATE product_strain_link SET status = 'rejected', reviewer = 'r3', "
            "reviewed_at = now() WHERE product_id = '2020-0004' AND strain_id = 'ban-bb12'"
        )
    )
    head_conn.execute(
        sa.text(
            "UPDATE product SET raw_material_text = '프락토올리고당' "
            "WHERE report_no IN ('2020-0001', '2020-0004')"
        )
    )
    counts = propose_trgm_candidates(head_conn)
    assert (counts["removed_pending"], counts["reopened_approved"]) == (1, 1)
    assert [(r.product_id, r.strain_id, r.status) for r in links(head_conn)][:2] == [
        ("2020-0001", "lrh-gg", "pending"),  # approved → 다시 검토
        ("2020-0004", "ban-bb12", "rejected"),  # 사람 결정 보존
    ]
    head_conn.execute(  # 배합 복원: rejected는 다시 만들지 않음
        sa.text(
            "UPDATE product SET raw_material_text = 'B. animalis ssp' WHERE report_no = '2020-0004'"
        )
    )
    assert propose_trgm_candidates(head_conn)["inserted"] == 0


INSERT = (
    "INSERT INTO product_strain_link (product_id, strain_id, match_level, publishable, source, "
    "status, reviewer, reviewed_at, candidate_score) VALUES "
    "('2020-0001', 'lrh-gg', '{lvl}', {pub}, 'trgm_candidate', '{st}', {rev}, {at}, {score})"
)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (dict(st="approved", rev="'r3'", at="now()"), "pending only"),
        (dict(pub="true"), "pending only"),
        (dict(lvl="L1"), "check constraint"),
    ],
)
def test_db_rejects_trgm_rows_that_are_not_pending(head_conn, rejects, fields, message):
    seed(head_conn)
    base = dict(lvl="L2", pub="false", st="pending", rev="NULL", at="NULL", score="0.5")
    assert message in rejects(head_conn, INSERT.format(**{**base, **fields}))


def test_db_rejects_source_switch_and_score_outside_trgm(head_conn, rejects):
    seed(head_conn)
    score = "UPDATE product_strain_link SET candidate_score = 0.5 WHERE product_id = '2020-0006'"
    assert "trgm_candidate_score" in rejects(head_conn, score)
    sql = "UPDATE product_strain_link SET source = 'trgm_candidate', match_level = 'L2', "
    sql += "candidate_score = 0.5 WHERE product_id = '2020-0006'"
    assert "to or from trgm_candidate" in rejects(head_conn, sql)
