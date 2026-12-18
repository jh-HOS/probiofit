"""B9 L2 연결 생성: 종 일치만 pending L2, L1 우선(같은 종 L1이면 생략), trgm 후보 대체, 재실행 멱등,
원재료 변경 정리, 자동 확정 금지 트리거."""

import sqlalchemy as sa
from probiofit_backend.l1_link import propose_l1_links
from probiofit_backend.l2_link import propose_l2_links


def seed(conn):
    conn.execute(
        sa.text(
            "INSERT INTO species_mapping (old_name, current_name, source) VALUES "
            "('Lactobacillus rhamnosus', 'Lacticaseibacillus rhamnosus', 'test')"
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO strain (id, genus, species, subspecies, strain_designation, "
            "culture_collection_tokens, former_names, display_name) VALUES "
            "('lrh-gg', 'Lacticaseibacillus', 'rhamnosus', NULL, 'GG', '{ATCC 53103}', '{}', "
            "'LGG'), "
            "('lrh-hn001', 'Lacticaseibacillus', 'rhamnosus', NULL, 'HN001', '{DSM 33156}', "
            "'{}', 'HN001'), "
            "('ban-bb12', 'Bifidobacterium', 'animalis', 'lactis', 'BB-12', '{}', '{}', 'BB-12')"
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO product (report_no, name, company, raw_material_text, chng_dt, source, "
            "strain_id_token_present) VALUES "
            "('2020-0001', 'A', '가', 'Lactobacillus rhamnosus(고시형), Bifidobacterium animalis', "
            "'2026-11-01', 'C003', false), "
            "('2020-0002', 'B', '나', 'L. rhamnosus(고시형), ATCC 53103', '2026-11-01', 'C003', "
            "true), "
            "('2020-0003', 'C', '다', 'Bifidobacterium animalis ssp. lactis', '2026-11-01', "
            "'C003', false), "
            "('2020-0004', 'D', '라', 'Lacticaseibacillus rhamnosus', '2026-11-01', 'manual', "
            "false), "
            "('2020-0005', 'E', '마', 'Lacticaseibacillus rhamnosus HN001 (DSM 33156)', "
            "'2026-11-01', 'C003', true)"
        )
    )


def links(conn):
    return conn.execute(
        sa.text(
            "SELECT product_id, strain_id, match_level, source, status, publishable, "
            "matched_source_string FROM product_strain_link ORDER BY product_id, strain_id"
        )
    ).all()


def test_species_matches_become_pending_l2_after_l1(head_conn):
    seed(head_conn)
    propose_l1_links(head_conn)
    counts = propose_l2_links(head_conn)
    assert (counts["products"], counts["l2_matches"], counts["inserted"]) == (4, 3, 3)
    assert counts["skipped_same_species_l1"] == 2  # 0002: GG L1이라 GG·HN001 L2 모두 생략
    assert links(head_conn) == [
        # "Bifidobacterium animalis"(아종 없음)는 BB-12와 맞지 않는다
        ("2020-0001", "lrh-gg", "L2", "C003_species", "pending", False, "Lactobacillus rhamnosus"),
        ("2020-0001", "lrh-hn001", "L2", "C003_species", "pending", False,
         "Lactobacillus rhamnosus"),
        ("2020-0002", "lrh-gg", "L1", "C003_token", "pending", False, "ATCC 53103"),
        ("2020-0003", "ban-bb12", "L2", "C003_species", "pending", False,
         "Bifidobacterium animalis ssp. lactis"),
        # 균주 표지(HN001)가 붙은 학명은 GG의 L2가 되지 않는다
        ("2020-0005", "lrh-hn001", "L1", "C003_token", "pending", False, "DSM 33156"),
    ]  # fmt: skip
    again = propose_l2_links(head_conn)
    assert (again["inserted"], again["removed_pending"], again["refreshed_pending"]) == (0, 0, 0)
    assert all(lvl != "L3" for _, _, lvl, *_ in links(head_conn))  # L3 행은 만들지 않음


def test_l1_supersedes_unreviewed_l2_and_l2_supersedes_trgm(head_conn):
    seed(head_conn)
    head_conn.execute(
        sa.text(
            "INSERT INTO product_strain_link (product_id, strain_id, match_level, publishable, "
            "matched_source_string, source, status, candidate_score) VALUES "
            "('2020-0001', 'lrh-gg', 'L2', false, 'Lactobacillus rhamnosus', 'trgm_candidate', "
            "'pending', 0.9), "
            "('2020-0003', 'ban-bb12', 'L2', false, 'x', 'trgm_candidate', 'pending', 0.5)"
        )
    )
    head_conn.execute(
        sa.text(
            "UPDATE product_strain_link SET status = 'rejected', reviewer = 'r3', "
            "reviewed_at = now() WHERE product_id = '2020-0003'"
        )
    )
    counts = propose_l2_links(head_conn)
    assert (counts["superseded_weaker"], counts["blocked_by_reviewed"]) == (1, 1)
    assert [(p, s, src) for p, s, _, src, *_ in links(head_conn)] == [
        ("2020-0001", "lrh-gg", "C003_species"),
        ("2020-0001", "lrh-hn001", "C003_species"),
        ("2020-0003", "ban-bb12", "trgm_candidate"),  # 사람이 rejected → 보존
    ]
    # 원재료에 GG 기탁번호가 생기면 L1이 검토 전 L2를 대체하고, 같은 종 HN001의 L2는 정리된다
    head_conn.execute(
        sa.text(
            "UPDATE product SET raw_material_text = 'Lactobacillus rhamnosus, ATCC 53103' "
            "WHERE report_no = '2020-0001'"
        )
    )
    l1 = propose_l1_links(head_conn)
    assert (l1["superseded_weaker"], l1["inserted"]) == (1, 3)
    l2 = propose_l2_links(head_conn)
    assert (l2["removed_pending"], l2["inserted"]) == (1, 0)
    assert [(p, s, lvl) for p, s, lvl, *_ in links(head_conn)][:2] == [
        ("2020-0001", "lrh-gg", "L1"),
        ("2020-0002", "lrh-gg", "L1"),
    ]


def test_changed_raw_material_cleans_up(head_conn):
    seed(head_conn)
    propose_l2_links(head_conn)
    head_conn.execute(
        sa.text(
            "UPDATE product_strain_link SET status = 'approved', publishable = true, "
            "reviewer = 'r3', reviewed_at = now() WHERE product_id = '2020-0003'"
        )
    )
    head_conn.execute(
        sa.text(
            "UPDATE product SET raw_material_text = CASE report_no "
            "WHEN '2020-0001' THEN 'L. rhamnosus' WHEN '2020-0003' THEN 'Bifidobacterium animalis' "
            "ELSE raw_material_text END"
        )
    )
    counts = propose_l2_links(head_conn)
    assert (counts["removed_pending"], counts["reopened_approved"]) == (0, 1)
    assert counts["refreshed_pending"] == 2
    assert [(p, st, pub, m) for p, _, _, _, st, pub, m in links(head_conn)] == [
        ("2020-0001", "pending", False, "L. rhamnosus"),
        ("2020-0001", "pending", False, "L. rhamnosus"),
        ("2020-0003", "pending", False, "Bifidobacterium animalis ssp. lactis"),
    ]


def test_species_links_are_created_pending_only(head_conn, rejects):
    seed(head_conn)
    err = rejects(
        head_conn,
        "INSERT INTO product_strain_link (product_id, strain_id, match_level, publishable, "
        "source, status, reviewer, reviewed_at) VALUES ('2020-0003', 'ban-bb12', 'L2', true, "
        "'C003_species', 'approved', 'bot', now())",
    )
    assert "pending only" in err


def test_source_cannot_change_to_species(head_conn, rejects):
    seed(head_conn)
    propose_l1_links(head_conn)
    err = rejects(
        head_conn,
        "UPDATE product_strain_link SET source = 'C003_species', match_level = 'L2' "
        "WHERE source = 'C003_token'",
    )
    assert "C003_species" in err
