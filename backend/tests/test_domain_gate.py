"""B3 PBF-D02 게이트: 도메인 키워드, 균주 원료 판정, 원천 품질 검사, 축소 도메인 규칙."""

import pytest
from probiofit_backend.domain_gate import FIELDS, domains, is_strain_ingredient, measure, quality


def rec(no: str, name: str, fn: str = "", company: str = "A") -> dict:
    r = {f: "" for f in FIELDS}
    r.update(HF_FNCLTY_MTRAL_RCOGN_NO=no, APLC_RAWMTRL_NM=name, FNCLTY_CN=fn, BSSH_NM=company)
    return r


@pytest.mark.parametrize(
    ("fn", "expected"),
    [
        ("배변활동 원활에 도움을 줄 수 있음", ["D1"]),
        ("장 내 유익균 증식 및 유해균 억제에 도움", ["D1"]),
        ("장건강", ["D1"]),
        ("어린이 키성장에 도움을 줄 수 있음", []),  # '성장'은 장이 아니다
        ("면역과민반응에 의한 피부상태 개선", []),
        ("식후 혈당 상승 억제에 도움", ["D2"]),
        ("혈중 콜레스테롤 개선에 도움", ["D3"]),
        ("체지방 감소에 도움을 줄 수 있음", ["D4"]),
        ("혈당과 체지방 개선", ["D2", "D4"]),
        ("", []),
    ],
)
def test_domains(fn, expected):
    assert domains(fn) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Lactobacillus gasseri BNR17", True),
        ("Bacillus coagulans Unique IS-2 프로바이오틱스", True),
        ("Weissella cibaria JW15 프로바이오틱스", True),
        ("L. curvatus HY7601와 L. plantarum KY1032의 프로바이오틱스 복합물", True),
        ("유산균복합물(AB-LIFE®)", True),
        ("유산균발효다시마추출물", False),  # 발효물이지 균주가 아니다
        ("L. Helveticus 발효물", False),
        ("Lactiplantibacillus plantarum C29 프로바이오틱스와 발효대두분말의 복합물", True),
        ("비타민 b. complex", False),  # 소문자 약칭은 학명 약칭이 아니다
        ("락토페린(우유정제단백질)", False),
        ("액상 프락토올리고당", False),
        ("2’-O-푸코실락토오스(2’-FL)", False),
    ],
)
def test_strain_ingredient(name, expected):
    assert is_strain_ingredient(name) is expected


def test_quality_flags_missing_fields_duplicates_and_blank_text():
    a = rec("2007-10", "글루코사민", "관절 건강")
    b = rec("2007-10", "콩발효추출물", "-")  # 원천에서 같은 인정번호를 다른 원료가 쓴다
    c = {k: v for k, v in rec("2020-1", "X", "혈당").items() if k != "ADDR"}
    assert quality([a, b, c]) == {
        "rows": 3,
        "rows_match_api_total": True,
        "missing_field_rows": 1,
        "duplicate_recognition_no": ["2007-10"],
        "blank_function_text": 1,
    }
    assert quality([a, b, c], api_total=2)["rows_match_api_total"] is False


def test_unique_minimum_is_dropped_and_ingredients_dedupe_by_name():
    rows = [
        rec("1", "Lactobacillus A", "배변활동 원활"),
        rec("2", "Lactobacillus B", "혈당 개선"),
        rec("3", "Lactobacillus C", "혈당 개선"),
        rec("4", "Lactobacillus D", "콜레스테롤 개선"),
        rec("5", "Lactobacillus D", "콜레스테롤 개선", company="B"),  # 같은 원료, 다른 업체
        rec("6", "Lactobacillus E", "콜레스테롤 개선"),
        rec("7", "Lactobacillus F", "체지방 감소"),
        rec("8", "녹차추출물", "체지방 감소"),  # 균주 원료 아님
        rec("9", "Lactobacillus G", ""),
    ]
    m = measure(rows)
    assert {d: v["strain_ingredients"] for d, v in m["domains"].items()} == {
        "D1": 1,
        "D2": 2,
        "D3": 2,
        "D4": 1,
    }
    assert m["domains"]["D3"]["strain_recognitions"] == 3
    assert m["domains"]["D4"]["all_ingredients"] == 2
    assert (m["drop_domain"], m["drop_candidates"]) == ("D4", ["D4"])
    assert (m["strain_ingredient_total"], m["strain_blank_function_text"]) == (7, 1)


def test_tie_leaves_decision_open():
    rows = [rec("1", "Lactobacillus A", "혈당"), rec("2", "Lactobacillus B", "콜레스테롤")]
    m = measure(rows)
    assert (m["drop_domain"], m["drop_candidates"]) == ("D4", ["D4"])  # 0개도 최소
    rows.append(rec("3", "Lactobacillus C", "체지방"))
    m = measure(rows)
    assert (m["drop_domain"], m["drop_candidates"]) == (None, ["D2", "D3", "D4"])
