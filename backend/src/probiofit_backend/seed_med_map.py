"""약 카테고리 → 표준 성분명 팀 작성 매핑 시드(SESSION_PLAN B10, PRD F-1, §5.4, §4.1 S7, 부록 A).

카테고리 7개: F-1 "복용 중인 약" 선택지 중 성분이 정해지는 것. 묶음 선택지 "면역억제제·항암제·고용량
스테로이드"는 immunosuppressant·anticancer·high_dose_steroid 셋으로 나눠 적는다(엔진 입력은 셋 다
immunosuppressant, ENGINE_CATEGORY). "기타"는 정해진 성분이 없고 "없음"은 약이 없어 매핑하지 않는다.

출처: source는 'team'(팀 작성), source_row_id는 DUR 행 번호 자리라 NULL. 성분명은 WHO INN
영문 소문자, ingredient_code는 WHO ATC 5단계 코드이며 카테고리 소속은 ATC 그룹으로 정한다
(ATC_GROUPS, 검증에서 강제). 41개 코드는 2026-12-10 WHOCC ATC/DDD 색인(atcddd.fhi.no,
갱신일 2026-01-20)과 대조했다.
"고용량"은 성분이 아니라 용량 기준이라 전신 글루코코르티코이드(H02AB) 성분만 적는다.

용도: 입력 분류 설명용, 백엔드 전용. KB에 배포하지 않고 경고 출처로 인용하지 않는다(§4.1 S7, G-4).
엔진 입력은 카테고리 그대로다. DUR 보강(source 'DUR')은 B11 몫이라 이 시드는 team 행만 다룬다.
CSV가 team 행의 기준이다: 없는 행은 넣고, 코드가 바뀐 행은 고치고, CSV에서 빠진 team 행은 지운다.
같은 (카테고리, 성분)의 DUR 행이 이미 있으면 건드리지 않고 skipped_non_team으로 보고한다.
재실행은 멱등이다.

실행(루트): uv run --env-file .env python -m probiofit_backend.seed_med_map [--csv 경로]
env: DATABASE_URL
"""

import argparse
import csv
import json
import os
import re
from pathlib import Path

import sqlalchemy as sa

COLUMNS = ["med_category", "ingredient_name", "ingredient_code"]
DEFAULT_CSV = Path("backend/seeds/team/med_category_map.csv")
# 카테고리 → 엔진 MEDICATIONS 값(engine/src/input.ts). 엔진 값으로 성분을 찾을 때 쓰는 대응표이며,
# 테스트가 엔진 값("other" 제외) 전부와 대조한다. 예: immunosuppressant 조회 = 앞의 세 카테고리.
ENGINE_CATEGORY = {
    "antibiotic": "antibiotic",
    "immunosuppressant": "immunosuppressant",
    "anticancer": "immunosuppressant",
    "high_dose_steroid": "immunosuppressant",
    "antifungal": "antifungal",
    "glucose_lowering": "glucose_lowering",
    "lipid_lowering": "lipid_lowering",
}
# 카테고리 → 허용 ATC 그룹 접두어. 항진균제는 전신용(J02)과 경구 피부과용(D01BA, 테르비나핀).
ATC_GROUPS = {
    "antibiotic": ("J01",),
    "immunosuppressant": ("L04",),
    "anticancer": ("L01",),
    "high_dose_steroid": ("H02AB",),
    "antifungal": ("J02", "D01BA"),
    "glucose_lowering": ("A10",),
    "lipid_lowering": ("C10",),
}
ATC = re.compile(r"^[A-Z][0-9]{2}[A-Z]{2}[0-9]{2}$")
INN = re.compile(r"^[a-z]+( [a-z]+)*$")


class SeedError(ValueError):
    pass


def read_seed(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise SeedError(f"열은 {COLUMNS}만 허용(받음 {reader.fieldnames})")
        rows = list(reader)
    if any(None in r or None in r.values() for r in rows):
        raise SeedError("열 개수가 헤더와 다른 행이 있음")
    return rows


def validate(rows: list[dict[str, str]]) -> None:
    if not rows:
        raise SeedError("행이 없음")
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for n, r in enumerate(rows, start=2):  # 1행은 헤더
        cat, name, code = r["med_category"], r["ingredient_name"], r["ingredient_code"]
        if cat not in ATC_GROUPS:
            errors.append(f"{n}행: 모르는 카테고리 {cat!r}")
            continue
        if not INN.fullmatch(name):
            errors.append(f"{n}행: 성분명은 INN 영문 소문자 {name!r}")
        if not ATC.fullmatch(code):
            errors.append(f"{n}행: ATC 5단계 코드 형식 오류 {code!r}")
        elif not code.startswith(ATC_GROUPS[cat]):
            errors.append(f"{n}행: {code}는 {cat}의 ATC 그룹 {ATC_GROUPS[cat]} 밖")
        if (cat, name) in seen:
            errors.append(f"{n}행: ({cat}, {name}) 중복")
        seen.add((cat, name))
    missing = sorted(set(ATC_GROUPS) - {c for c, _ in seen})
    if missing:
        errors.append(f"성분이 없는 카테고리: {missing}")
    if errors:
        raise SeedError("; ".join(errors[:20]))


def load(conn: sa.Connection, rows: list[dict[str, str]]) -> dict[str, int]:
    validate(rows)
    counts = {"inserted": 0, "updated": 0, "skipped_non_team": 0}
    for r in rows:
        p = {"c": r["med_category"], "n": r["ingredient_name"], "k": r["ingredient_code"]}
        cur = conn.execute(
            sa.text(
                "SELECT source, ingredient_code FROM med_category_map "
                "WHERE med_category = :c AND ingredient_name = :n FOR UPDATE"
            ),
            p,
        ).one_or_none()
        if cur is None:
            conn.execute(
                sa.text(
                    "INSERT INTO med_category_map "
                    "(med_category, ingredient_name, ingredient_code, source, source_row_id) "
                    "VALUES (:c, :n, :k, 'team', NULL)"
                ),
                p,
            )
            counts["inserted"] += 1
        elif cur.source != "team":
            counts["skipped_non_team"] += 1
        elif cur.ingredient_code != p["k"]:
            conn.execute(
                sa.text(
                    "UPDATE med_category_map SET ingredient_code = :k "
                    "WHERE med_category = :c AND ingredient_name = :n AND source = 'team'"
                ),
                p,
            )
            counts["updated"] += 1
    counts["deleted"] = conn.execute(
        sa.text(
            "DELETE FROM med_category_map WHERE source = 'team' "
            "AND (med_category, ingredient_name) NOT IN "
            "(SELECT * FROM unnest(CAST(:cs AS text[]), CAST(:ns AS text[])))"
        ),
        {"cs": [r["med_category"] for r in rows], "ns": [r["ingredient_name"] for r in rows]},
    ).rowcount
    per_category = dict(
        conn.execute(
            sa.text(
                "SELECT med_category, count(*) FROM med_category_map "
                "WHERE source = 'team' GROUP BY med_category"
            )
        ).all()
    )
    return {
        "input": len(rows),
        **counts,
        "team_rows": sum(per_category.values()),
        "categories": len(per_category),
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="약 카테고리 → 표준 성분명 팀 작성 매핑 시드")
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = ap.parse_args(argv)
    rows = read_seed(args.csv)
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            counts = load(conn, rows)
    finally:
        engine.dispose()
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
