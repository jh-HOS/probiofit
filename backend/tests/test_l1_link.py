"""B7 L1 연결 생성: 정확 일치만 pending L1, 재실행 멱등, 수작업 보존, 원재료 변경 정리."""

import sqlalchemy as sa
from probiofit_backend.l1_link import propose_l1_links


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
    conn.execute(
        sa.text(
            "INSERT INTO product (report_no, name, company, raw_material_text, chng_dt, source, "
            "strain_id_token_present) VALUES "
            "('2020-0001', 'A', '가', 'L. rhamnosus GG ATCC53103, B. lactis BB-12', "
            "'2026-11-01', 'C003', true), "
            "('2020-0002', 'B', '나', 'L. rhamnosus, 비타민 B12', '2026-11-01', 'C003', false), "
            "('2020-0003', 'C', '다', 'ATCC 53103', '2026-11-01', 'manual', true), "
            "('2020-0004', 'D', '라', 'Lactobacillus rhamnosus(GG)', '2026-11-01', 'C003', true)"
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO product_strain_link (product_id, strain_id, match_level, publishable, "
            "manual_source_url, source, status, reviewer, reviewed_at) VALUES "
            "('2020-0004', 'lrh-gg', 'L1', true, 'https://example.org/p', 'manual', "
            "'approved', 'r3', now())"
        )
    )


def links(conn):
    return conn.execute(
        sa.text(
            "SELECT product_id, strain_id, source, status, publishable, matched_source_string "
            "FROM product_strain_link ORDER BY product_id, strain_id"
        )
    ).all()


def test_exact_tokens_become_pending_l1_and_rerun_is_idempotent(head_conn):
    seed(head_conn)
    counts = propose_l1_links(head_conn)
    assert (counts["products"], counts["l1_matches"], counts["inserted"]) == (3, 3, 2)
    assert (counts["invalid_tokens"], counts["conflicts"]) == ([], {})
    assert links(head_conn) == [
        ("2020-0001", "ban-bb12", "C003_token", "pending", False, "B. lactis BB-12"),
        ("2020-0001", "lrh-gg", "C003_token", "pending", False, "ATCC53103"),
        ("2020-0004", "lrh-gg", "manual", "approved", True, None),  # 수작업 보존
    ]
    again = propose_l1_links(head_conn)
    assert (again["inserted"], again["removed_pending"], again["refreshed_pending"]) == (0, 0, 0)


def test_changed_raw_material_cleans_up_token_links(head_conn):
    seed(head_conn)
    propose_l1_links(head_conn)
    head_conn.execute(
        sa.text(
            "UPDATE product_strain_link SET status = 'approved', publishable = true, "
            "reviewer = 'r3', reviewed_at = now() "
            "WHERE product_id = '2020-0001' AND strain_id = 'lrh-gg'"
        )
    )
    head_conn.execute(  # 배합 변경: GG·BB-12 모두 빠짐
        sa.text(
            "UPDATE product SET raw_material_text = 'L. rhamnosus' WHERE report_no = '2020-0001'"
        )
    )
    counts = propose_l1_links(head_conn)
    assert (counts["removed_pending"], counts["reopened_approved"]) == (1, 1)
    assert propose_l1_links(head_conn)["removed_pending"] == 0  # 되돌린 행은 다음 실행에도 남음
    assert links(head_conn)[:2] == [
        ("2020-0001", "lrh-gg", "C003_token", "pending", False, "ATCC53103"),  # 다시 검토
        ("2020-0004", "lrh-gg", "manual", "approved", True, None),
    ]
