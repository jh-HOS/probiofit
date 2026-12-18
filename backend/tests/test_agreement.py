"""평가자 일치도(C4): 알려진 예제와 κ 일치, 부트스트랩 CI 성질, DB 쌍 적재."""

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from probiofit_backend.agreement import (
    bootstrap_ci,
    cohen_kappa,
    load_pairs,
    report,
    summarize,
)
from probiofit_backend.api import create_app


def _table(yy: int, yn: int, ny: int, nn: int) -> tuple[list[str], list[str]]:
    """2×2 분할표(평가자 A 행, B 열) → 평가 목록 두 개."""
    a = ["y"] * (yy + yn) + ["n"] * (ny + nn)
    b = ["y"] * yy + ["n"] * yn + ["y"] * ny + ["n"] * nn
    return a, b


# 교과서 예제(Cohen's κ 위키백과 표): p_o, p_e로 손 계산한 값과 같다.
KNOWN = [
    ((20, 5, 10, 15), 0.4),  # p_o=.70, p_e=.50
    ((45, 15, 25, 15), 0.1304),  # p_o=.60, p_e=.54
    ((25, 35, 5, 35), 0.2593),  # p_o=.60, p_e=.46
]


@pytest.mark.parametrize(("cells", "expected"), KNOWN)
def test_known_2x2_examples(cells, expected):
    assert cohen_kappa(*_table(*cells)) == pytest.approx(expected, abs=5e-5)


def test_three_category_hand_example():
    a = list("AAABBBCCCC")
    b = list("AABBBCCCCA")
    # p_o = 7/10, p_e = (3·3 + 3·3 + 4·4)/100 = .34 → κ = .36/.66 = 6/11
    assert cohen_kappa(a, b) == pytest.approx(6 / 11)


def test_symmetric_and_bounds():
    a, b = _table(20, 5, 10, 15)
    assert cohen_kappa(a, b) == pytest.approx(cohen_kappa(b, a))
    assert cohen_kappa(list("ABAB"), list("ABAB")) == 1.0
    assert cohen_kappa(list("ABAB"), list("BABA")) == pytest.approx(-1.0)


def test_undefined_cases():
    assert cohen_kappa(["B"] * 5, ["B"] * 5) is None  # p_e = 1
    assert cohen_kappa([], []) is None
    with pytest.raises(ValueError):
        cohen_kappa(["A"], ["A", "B"])


def test_bootstrap_is_reproducible_and_brackets_estimate():
    a, b = _table(20, 5, 10, 15)
    ci = bootstrap_ci(a, b, seed=7)
    assert ci == bootstrap_ci(a, b, seed=7)
    assert ci["low"] < 0.4 < ci["high"]
    assert -1 <= ci["low"] and ci["high"] <= 1


def test_bootstrap_narrows_with_more_pairs():
    small = bootstrap_ci(*_table(20, 5, 10, 15))
    big = bootstrap_ci(*_table(80, 20, 40, 60))  # 같은 비율, 4배 표본
    assert (big["high"] - big["low"]) < (small["high"] - small["low"])


def test_bootstrap_perfect_agreement_and_all_undefined():
    ci = bootstrap_ci(list("ABCABC"), list("ABCABC"), n_boot=200)
    assert (ci["low"], ci["high"]) == (1.0, 1.0)
    ci = bootstrap_ci(["B"] * 4, ["B"] * 4, n_boot=50)
    assert ci == {"low": None, "high": None, "n_boot": 50, "n_undefined": 50}


def test_summary_flags():
    weak = summarize(*_table(20, 5, 10, 15))  # κ=.4, 하한 < .4
    assert not weak["meets_target"] and weak["rubric_review_trigger"]
    strong = summarize(*_table(90, 5, 5, 100))
    assert strong["meets_target"] and not strong["rubric_review_trigger"]


def _cg(**over):
    return {c: over.get(c, "A") for c in ("design", "sample_size", "consistency", "relevance",
                                          "specificity", "population")}  # fmt: skip


def test_report_uses_combined_grade_and_criteria():
    pairs = [
        (_cg(), _cg()),
        (_cg(sample_size="B"), _cg(design="B")),  # 기준은 다르지만 결합 등급은 B로 같다
        (_cg(design="C"), _cg(design="C")),
        (_cg(population="insufficient"), _cg()),
    ]
    r = report(pairs, n_boot=100)
    assert r["overall"]["n_pairs"] == 4
    # 결합: A/A, B/B, C/C, insufficient/A → p_o=3/4
    assert r["overall"]["kappa"] == pytest.approx(cohen_kappa(
        ["A", "B", "C", "insufficient"], ["A", "B", "C", "A"]))  # fmt: skip
    assert set(r["per_criterion"]) == set(_cg())


@pytest.fixture
def api_eng(db_url, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    with eng.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO strain (id, genus, species, display_name) "
                "VALUES ('lgg', 'Lacticaseibacillus', 'rhamnosus', 'LGG')"
            )
        )
    yield TestClient(create_app(eng), base_url="http://localhost"), eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE grade_assessment, grade, strain CASCADE"))
    eng.dispose()


def test_load_pairs_current_adjudicated_only(api_eng):
    api, eng = api_eng

    def assess(grader, domain, **over):
        body = {"strain_id": "lgg", "domain": domain, "grader_id": grader,
                "criterion_grades": _cg(**over)}  # fmt: skip
        return api.post("/grades/assessments", json=body).json()["id"]

    def adjudicate(ids):
        body = {"assessment_ids": ids, "adjudicator_id": "r2", "rationale": "x",
                "kb_version": "0.9.0", "criterion_grades": _cg(design="insufficient")}  # fmt: skip
        assert api.post("/grades", json=body).status_code == 201

    adjudicate([assess("r3", "D1"), assess("r5", "D1")])  # 재등급으로 밀려난다
    adjudicate([assess("r3", "D1", design="B"), assess("r5", "D1", design="C")])
    adjudicate([assess("r3", "D2"), assess("r5", "D2")])
    assess("r3", "D3")  # 조정 전 평가는 제외
    with eng.connect() as c:
        pairs = load_pairs(c)
    assert [(p["design"], q["design"]) for p, q in pairs] == [("B", "C"), ("A", "A")]
