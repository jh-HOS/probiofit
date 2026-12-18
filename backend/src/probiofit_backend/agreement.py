"""평가자 일치도: Cohen's κ와 95% 부트스트랩 CI(SESSION_PLAN C4, PRD F-3 5단계, §10).

단위 = 조정이 끝난 현재 등급 레코드의 (균주, 도메인) 1쌍. 평가자 2인의 독립 평가
(grade_assessment)를 비교한다.
- 종합: 평가자별 결합 등급(6개 기준 최솟값). 상한은 조정자 판단이라 넣지 않는다.
- 기준별: 6개 기준 각각의 κ(참고용).
가중치 없는 κ. CI는 쌍 단위 재표집 백분위 부트스트랩(고정 시드, 재현 가능).
§10: 점추정 ≥ 0.6을 목표로 보고만 하고, CI 하한 < 0.4이면 루브릭 재검토 트리거.

사용: uv run --env-file .env python -m probiofit_backend.agreement
"""

from __future__ import annotations

import json
import math
import os
import random
from collections import Counter
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from probiofit_backend.rubric import CRITERIA, combine

KAPPA_TARGET = 0.6
CI_LOW_TRIGGER = 0.4


def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> float | None:
    """가중치 없는 Cohen's κ. 우연 일치 기대값이 1이면(두 평가자가 같은 한 범주만) None."""
    if len(a) != len(b):
        raise ValueError("두 평가 목록의 길이가 다릅니다")
    n = len(a)
    if n == 0:
        return None
    p_o = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    p_e = sum(ca[k] * cb[k] for k in ca) / (n * n)
    if math.isclose(p_e, 1.0):
        return None
    return (p_o - p_e) / (1 - p_e)


def bootstrap_ci(
    a: Sequence[str],
    b: Sequence[str],
    *,
    n_boot: int = 2000,
    level: float = 0.95,
    seed: int = 0,
) -> dict[str, Any]:
    """쌍 단위 재표집 백분위 CI. κ가 정의되지 않는 표본은 버리고 개수를 알린다."""
    n = len(a)
    rng = random.Random(seed)
    stats: list[float] = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)] if n else []
        k = cohen_kappa([a[i] for i in idx], [b[i] for i in idx])
        if k is not None:
            stats.append(k)
    if not stats:
        return {"low": None, "high": None, "n_boot": n_boot, "n_undefined": n_boot}
    stats.sort()
    tail = (1 - level) / 2

    def pct(q: float) -> float:
        return stats[min(len(stats) - 1, max(0, math.floor(q * len(stats))))]

    return {
        "low": pct(tail),
        "high": pct(1 - tail),
        "n_boot": n_boot,
        "n_undefined": n_boot - len(stats),
    }


def summarize(a: Sequence[str], b: Sequence[str], **boot: Any) -> dict[str, Any]:
    kappa = cohen_kappa(a, b)
    ci = bootstrap_ci(a, b, **boot)
    return {
        "n_pairs": len(a),
        "kappa": kappa,
        "ci95": ci,
        "meets_target": kappa is not None and kappa >= KAPPA_TARGET,
        "rubric_review_trigger": ci["low"] is not None and ci["low"] < CI_LOW_TRIGGER,
    }


PAIRS_SQL = """
SELECT g.id AS grade_id, g.strain_id, g.domain, a.grader_id, a.criterion_grades
FROM grade g JOIN grade_assessment a ON a.grade_id = g.id
WHERE g.is_current
ORDER BY g.id, a.id
"""


def load_pairs(conn: sa.Connection) -> list[tuple[dict[str, str], dict[str, str]]]:
    """현재 등급마다 (평가자 1의 기준 등급, 평가자 2의 기준 등급). 평가가 2건이 아닌 등급은 뺀다."""
    by_grade: dict[int, list[dict[str, str]]] = {}
    for r in conn.execute(sa.text(PAIRS_SQL)).mappings():
        by_grade.setdefault(r["grade_id"], []).append(r["criterion_grades"])
    return [(x[0], x[1]) for x in by_grade.values() if len(x) == 2]


def report(pairs: Sequence[tuple[dict[str, str], dict[str, str]]], **boot: Any) -> dict[str, Any]:
    overall = summarize([combine(p) for p, _ in pairs], [combine(q) for _, q in pairs], **boot)
    per_criterion = {
        c: summarize([p[c] for p, _ in pairs], [q[c] for _, q in pairs], **boot) for c in CRITERIA
    }
    return {"overall": overall, "per_criterion": per_criterion}


def main() -> int:
    eng = sa.create_engine(os.environ["DATABASE_URL"])
    try:
        with eng.connect() as conn:
            pairs = load_pairs(conn)
    finally:
        eng.dispose()
    print(json.dumps(report(pairs), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
