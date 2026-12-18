"""pg_trgm 제품-균주 후보 제안(SESSION_PLAN B8, PRD §4.2, §8 pg_trgm 제안 전용).

L1 정확 일치(l1_link)가 못 잡는 표기 흔들림(오타, 이전 속명, 약어)을 사람이 보도록 후보만 낸다.
후보는 product_strain_link에 match_level L2·source trgm_candidate·**pending**·publishable false로만
만든다. 자동 확정은 하지 않는다(DB 트리거 0011도 pending 외 INSERT를 거절). 유사도로 L1을 만들지
않는다(0003 CHECK). 확정·공개 여부는 사람이 관리자 화면에서 정한다.

비교 단위는 C003 원재료 문자열을 쉼표·괄호 등으로 나눈 항목이다(matched_source_string = 그 항목).
항목마다 KB 균주 학명(현재 속·이전 속 × 종소명·아종, 약어 "B. animalis" 포함)과
word_similarity를 재서 최댓값이 threshold 이상이고, 종소명(종·아종·이전 종소명) 중 하나의
strict_word_similarity(단어 단위)도 threshold 이상일 때만 후보로 본다. 종소명 조건은 속만 같은
항목("Lactobacillus acidophilus" ↔ rhamnosus 균주, 학명 점수 0.61)과 종소명이 다른 단어의 일부인
항목("lactis" ↔ "Lactobacillus", word_similarity로는 0.3 초과)을 거르기 위한 것이다.
또 항목에 KB 속·이전 속이 단어 단위(strict)로 GENUS_THRESHOLD(0.5) 이상 맞거나 그 머리글자
약어("B.", 대소문자 무관)가
있어야 한다(속 조건). "Lactococcus lactis"가 animalis subsp. lactis 균주와 학명 0.32·약칭
"B. lactis" 0.78로 맞는 것을 막는다. 종 단위 제안이라 같은 종의 KB 균주가 여럿이면 모두
후보가 된다(균주 표지는 보지 않음, 균주 일치는 L1 정확 일치나 수작업만).
(제품, 균주)마다 점수가 가장 높은 항목 하나를 쓰고 candidate_score에 점수를 남긴다.
threshold 기본값은 PRD의 0.3이고 --threshold로 조정한다(결과 JSON에 기록).

한글 표기("락토바실러스 람노서스")는 트라이그램이 학명과 겹치지 않아 후보가 나오지 않는다(미지원).
같은 (제품, 균주) 연결이 이미 있으면(L1·수작업·rejected 후보 포함) 새로 만들지 않는다.
원재료가 바뀌어 더 이상 후보가 아니면 l1_link와 같은 규칙으로 정리한다: reviewer 없는 pending은
지우고, approved는 pending·publishable false로 되돌린다. 남은 pending은 항목·점수를 최신으로 맞춘다.

실행(루트): uv run --env-file .env python -m probiofit_backend.trgm_candidates [--threshold 0.3]
env: DATABASE_URL
"""

import argparse
import json
import os
from collections.abc import Iterable
from typing import Any

import sqlalchemy as sa

DEFAULT_THRESHOLD = 0.3
ITEM_SEPARATORS = r"[,;()\[\]{}/\n]+"
SUBSP_MARKERS = {"subsp", "ssp"}
# 속 조건은 threshold와 따로 고정한다. Lactobacillus ↔ "Lactococcus lactis"가 strict 0.3이라
# threshold 0.3으로는 다른 속을 못 가른다.
GENUS_THRESHOLD = 0.5

CANDIDATES_SQL = r"""
WITH n(strain_id, name) AS (
    SELECT * FROM unnest(CAST(:n_ids AS text[]), CAST(:n_names AS text[]))
), e(strain_id, epithet) AS (
    SELECT * FROM unnest(CAST(:e_ids AS text[]), CAST(:e_names AS text[]))
), g(strain_id, genus) AS (
    SELECT * FROM unnest(CAST(:g_ids AS text[]), CAST(:g_names AS text[]))
), items AS (
    SELECT p.report_no, i.ord, btrim(i.item) AS item
    FROM product p,
         regexp_split_to_table(p.raw_material_text, :sep) WITH ORDINALITY AS i(item, ord)
    WHERE p.source = 'C003' AND p.raw_material_text IS NOT NULL AND i.item ~ '[A-Za-z]{3}'
), name_score AS (
    SELECT it.report_no, it.ord, it.item, n.strain_id, max(word_similarity(n.name, it.item)) AS s
    FROM items it CROSS JOIN n GROUP BY it.report_no, it.ord, it.item, n.strain_id
), epithet_ok AS (
    SELECT it.report_no, it.ord, e.strain_id
    FROM items it CROSS JOIN e GROUP BY it.report_no, it.ord, e.strain_id
    HAVING max(strict_word_similarity(e.epithet, it.item)) >= :t
), genus_ok AS (
    SELECT it.report_no, it.ord, g.strain_id
    FROM items it CROSS JOIN g GROUP BY it.report_no, it.ord, g.strain_id
    HAVING bool_or(strict_word_similarity(g.genus, it.item) >= :gt
                   OR it.item ~* ('(^|[^A-Za-z])' || left(g.genus, 1) || '\.'))
)
SELECT DISTINCT ON (ns.report_no, ns.strain_id)
       ns.report_no, ns.strain_id, ns.item, ns.s AS score
FROM name_score ns
JOIN epithet_ok USING (report_no, ord, strain_id)
JOIN genus_ok USING (report_no, ord, strain_id)
WHERE ns.s >= :t
ORDER BY ns.report_no, ns.strain_id, ns.s DESC, ns.ord
"""


def strain_names(
    genus: str, species: str, subspecies: str | None, former_names: Iterable[str]
) -> tuple[list[str], list[str], list[str]]:
    """KB 균주 → (비교할 학명 표기, 종소명, 속).

    이전 이름은 "속 종소명" 또는 "속 종소명 subsp. 아종"이다. 아종 절이 있으면 아종을 종소명으로
    쓴다("Lactobacillus casei subsp. rhamnosus" → rhamnosus, casei 제품을 후보로 내지 않음).
    그 밖의 형식(한 단어, 아종 표지 없는 3단어 이상)은 건너뛴다.
    """
    pairs = [(genus, species)]
    for former in former_names:
        parts = former.split()
        if len(parts) >= 4 and parts[2].rstrip(".,").lower() in SUBSP_MARKERS:
            pairs.append((parts[0], parts[3]))
        elif len(parts) == 2:
            pairs.append((parts[0], parts[1]))
    genera = list(dict.fromkeys(g for g, _ in pairs))
    epithets = [ep for _, ep in pairs] + ([subspecies] if subspecies else [])
    binomials = pairs + [(g, subspecies) for g in genera if subspecies]
    names = [f"{g} {ep}" for g, ep in binomials] + [f"{g[0]}. {ep}" for g, ep in binomials]
    return sorted(set(names)), sorted(set(epithets)), sorted(genera)


def find_candidates(conn: sa.Connection, threshold: float) -> dict[tuple[str, str], tuple]:
    """(제품, 균주) → (원재료 항목, 점수)."""
    cols: dict[str, list[str]] = {k: [] for k in ("n", "e", "g")}
    ids: dict[str, list[str]] = {k: [] for k in ("n", "e", "g")}
    strains = conn.execute(
        sa.text("SELECT id, genus, species, subspecies, former_names FROM strain ORDER BY id")
    ).all()
    for s in strains:
        parts = strain_names(s.genus, s.species, s.subspecies, s.former_names)
        for key, values in zip("neg", parts, strict=True):
            cols[key] += values
            ids[key] += [s.id] * len(values)
    params: dict[str, Any] = {"sep": ITEM_SEPARATORS, "t": threshold, "gt": GENUS_THRESHOLD}
    for key in cols:
        params[f"{key}_ids"], params[f"{key}_names"] = ids[key], cols[key]
    rows = conn.execute(sa.text(CANDIDATES_SQL), params).all()
    return {(r.report_no, r.strain_id): (r.item, r.score) for r in rows}


def propose_trgm_candidates(conn: sa.Connection, threshold: float = DEFAULT_THRESHOLD) -> dict:
    if not 0 < threshold <= 1:
        raise ValueError("threshold는 0 초과 1 이하")
    current = find_candidates(conn, threshold)
    existing = conn.execute(
        sa.text(
            "SELECT id, product_id, strain_id, source, status, reviewer, "
            "matched_source_string, candidate_score FROM product_strain_link"
        )
    ).all()
    taken = {(lk.product_id, lk.strain_id) for lk in existing}
    removed = reopened = refreshed = 0
    for link in existing:
        if link.source != "trgm_candidate":
            continue
        now = current.get((link.product_id, link.strain_id))
        if now is None and link.status == "pending" and link.reviewer is None:
            conn.execute(sa.text("DELETE FROM product_strain_link WHERE id = :i"), {"i": link.id})
            removed += 1
        elif now is None and link.status == "approved":
            conn.execute(
                sa.text(
                    "UPDATE product_strain_link SET status = 'pending', publishable = false "
                    "WHERE id = :i"
                ),
                {"i": link.id},
            )
            reopened += 1
        elif (
            now is not None
            and link.status == "pending"
            and (link.matched_source_string, link.candidate_score) != now
        ):
            conn.execute(
                sa.text(
                    "UPDATE product_strain_link SET matched_source_string = :m, "
                    "candidate_score = :s WHERE id = :i"
                ),
                {"m": now[0], "s": now[1], "i": link.id},
            )
            refreshed += 1

    new = {k: v for k, v in current.items() if k not in taken}
    for (product_id, strain_id), (item, score) in sorted(new.items()):
        conn.execute(
            sa.text(
                "INSERT INTO product_strain_link (product_id, strain_id, match_level, "
                "publishable, matched_source_string, source, status, candidate_score) "
                "VALUES (:p, :s, 'L2', false, :m, 'trgm_candidate', 'pending', :c)"
            ),
            {"p": product_id, "s": strain_id, "m": item, "c": score},
        )
    return {
        "threshold": threshold,
        "candidates": len(current),
        "inserted": len(new),
        "already_linked": len(current) - len(new),
        "removed_pending": removed,
        "reopened_approved": reopened,
        "refreshed_pending": refreshed,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="pg_trgm 제품-균주 후보(pending) 제안")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    args = parser.parse_args(argv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            counts: dict[str, Any] = propose_trgm_candidates(conn, args.threshold)
    finally:
        engine.dispose()
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
