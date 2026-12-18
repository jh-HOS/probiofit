"""pending 제품-균주 연결 일괄 검증(원재료 원문 대조, 규칙은 link_rules).

pending 연결(C003_token·C003_species·trgm_candidate)마다 approve / reject / review를 정한다.
--apply면 DB에 반영한다.
- approve: status approved, publishable true(L1·L2만, 표시 조건 = products.link_displayable),
  reviewer "agent:link_verify/<규칙>", reviewed_at now()
- reject: status rejected, publishable false, 같은 reviewer 기록
  (재실행·수집 때 같은 쌍을 다시 만들지 않음)
- review: pending 그대로, 사람이 볼 목록(review.csv)에만 남긴다
수작업(manual)·이미 검토된 행은 건드리지 않는다. 재실행은 남은 pending만 본다(멱등).

리포트(--report-dir, 기본 docs/handoff/link-verify): summary.json(출처×판정×규칙 집계, 균주별),
groups.csv(균주×규칙×근거 문자열 묶음과 예시 신고번호), review.csv(사람 확인 목록).

실행(루트): uv run --env-file .env python -m probiofit_backend.link_verify [--apply]
env: DATABASE_URL
"""

import argparse
import csv
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from probiofit_backend.l1_link import load_strains
from probiofit_backend.l2_link import load_species_matcher
from probiofit_backend.link_rules import (
    APPROVE,
    REJECT,
    REVIEW,
    Context,
    Verdict,
    rec_nos,
    verify_l1,
    verify_l2,
    verify_trgm,
)
from probiofit_backend.species_match import SpeciesMatcher
from probiofit_backend.strain_token import EXTRA_GENERA, Strain, designation_key

ROOT = Path(__file__).resolve().parents[3]
STRAIN_CSV = ROOT / "backend" / "seeds" / "strains" / "individual_strains.csv"
DEFAULT_REPORT = ROOT / "docs" / "handoff" / "link-verify"
REVIEWER = "agent:link_verify"


def load_recognition_nos(path: Path = STRAIN_CSV) -> dict[str, frozenset[str]]:
    """균주 id → 개별인정 번호("2022-21")."""
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    return {
        r["id"]: frozenset(rec_nos(" ".join(f"제{x}호" for x in r["recognition_nos"].split("|"))))
        for r in rows
    }


def _species_key(s: Strain) -> tuple[str, str, str | None]:
    return (s.genus.lower(), s.species, s.subspecies)


def classify_all(conn: sa.Connection, recs: dict[str, frozenset[str]]) -> list[dict[str, Any]]:
    strains = {s.id: s for s in load_strains(conn)}
    full_sp = load_species_matcher(conn)
    mapping = dict(
        conn.execute(sa.text("SELECT old_name, current_name FROM species_mapping")).all()
    )
    sp_one = {sid: SpeciesMatcher([s], mapping) for sid, s in strains.items()}
    genera = frozenset(
        {g.lower() for s in strains.values() for g in s.genera}
        | set(full_sp.genera)
        | set(EXTRA_GENERA)
        | {"lactobacillus", "lactococcus", "bifidobacterium", "enterococcus", "streptococcus"}
    )
    # 같은 종 L1 = 승인된 L1 + 이번에 거절되지 않은 pending L1(L1 행을 먼저 판정한다).
    # 원문에서 사라질 L1 때문에 L2·trgm을 영구 거절하지 않으려는 것이다.
    l1_species: dict[str, set[tuple[str, tuple]]] = defaultdict(set)
    for r in conn.execute(
        sa.text(
            "SELECT product_id, strain_id FROM product_strain_link "
            "WHERE match_level = 'L1' AND status = 'approved'"
        )
    ):
        l1_species[r.product_id].add((r.strain_id, _species_key(strains[r.strain_id])))
    rows = conn.execute(
        sa.text(
            "SELECT l.id, l.product_id, l.strain_id, l.source, l.match_level, "
            "l.matched_source_string, l.candidate_score, p.raw_material_text "
            "FROM product_strain_link l JOIN product p ON p.report_no = l.product_id "
            "WHERE l.status = 'pending' AND l.source <> 'manual' "
            "ORDER BY l.source <> 'C003_token', l.id"
        )
    ).all()
    out = []
    for r in rows:
        s = strains[r.strain_id]
        ctx = Context(
            strain=s,
            recognition_nos=recs.get(s.id, frozenset()),
            other_rec_nos=frozenset().union(*(v for k, v in recs.items() if k != s.id)),
            other_designations=frozenset(
                designation_key(o.strain_designation)
                for o in strains.values()
                if o.id != s.id and o.strain_designation
            ),
            l1_same_species_others=any(
                sid != s.id and key == _species_key(s) for sid, key in l1_species[r.product_id]
            ),
            known_genera=genera,
        )
        text = r.raw_material_text or ""
        if r.source == "C003_token":
            v = verify_l1(text, r.matched_source_string, ctx)
            if v.decision != REJECT:
                l1_species[r.product_id].add((s.id, _species_key(s)))
        elif r.source == "C003_species":
            v = verify_l2(text, r.matched_source_string, ctx, sp_one[s.id])
        else:
            v = verify_trgm(text, r.matched_source_string, ctx)
        out.append({**r._mapping, "verdict": v})
    return out


def apply(conn: sa.Connection, results: list[dict[str, Any]]) -> Counter:
    done: Counter = Counter()
    for r in results:
        v: Verdict = r["verdict"]
        if v.decision == REVIEW:
            continue
        status = "approved" if v.decision == APPROVE else "rejected"
        publishable = v.decision == APPROVE and r["match_level"] in ("L1", "L2")
        n = conn.execute(
            sa.text(
                "UPDATE product_strain_link SET status = :st, publishable = :pub, "
                "reviewer = :rv, reviewed_at = now() WHERE id = :id AND status = 'pending'"
            ),
            {"st": status, "pub": publishable, "rv": f"{REVIEWER}/{v.rule}", "id": r["id"]},
        ).rowcount
        done[status] += n
    return done


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    by_rule: Counter = Counter()
    by_strain: dict[str, Counter] = defaultdict(Counter)
    for r in results:
        v = r["verdict"]
        by_rule[(r["source"], v.decision, v.rule)] += 1
        by_strain[r["strain_id"]][v.decision] += 1
    totals = Counter(r["verdict"].decision for r in results)
    return {
        "pending_checked": len(results),
        "decisions": {k: totals.get(k, 0) for k in (APPROVE, REJECT, REVIEW)},
        "by_rule": [
            {"source": s, "decision": d, "rule": rule, "count": n}
            for (s, d, rule), n in sorted(by_rule.items())
        ],
        "by_strain": {k: dict(sorted(v.items())) for k, v in sorted(by_strain.items())},
    }


def write_report(results: list[dict[str, Any]], summary: dict[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    groups: dict[tuple, list[str]] = defaultdict(list)
    for r in results:
        v = r["verdict"]
        key = (r["source"], r["strain_id"], v.decision, v.rule, r["matched_source_string"] or "")
        groups[key].append(r["product_id"])
    with (out / "groups.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["source", "strain_id", "decision", "rule", "matched", "count", "examples"])
        for key, prods in sorted(groups.items()):
            w.writerow([*key, len(prods), " ".join(sorted(prods)[:3])])
    with (out / "review.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["link_id", "product_id", "strain_id", "source", "rule", "note", "matched"])
        for r in results:
            v = r["verdict"]
            if v.decision == REVIEW:
                w.writerow(
                    [r["id"], r["product_id"], r["strain_id"], r["source"], v.rule, v.note,
                     r["matched_source_string"]]
                )  # fmt: skip


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="pending 제품-균주 연결 원문 대조 검증")
    parser.add_argument("--apply", action="store_true", help="DB에 승인·거절 반영")
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            results = classify_all(conn, load_recognition_nos())
            summary = summarize(results)
            if args.apply:
                summary["applied"] = dict(apply(conn, results))
    finally:
        engine.dispose()
    write_report(results, summary, args.report_dir)
    print(json.dumps({k: summary[k] for k in summary if k != "by_strain"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
