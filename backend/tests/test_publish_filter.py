"""필드별 권한 발행 필터(B12). 권한 조합별 출력 스냅숏 + 위반 검사 + 스키마 통과.

스냅숏 갱신: UPDATE_SNAPSHOTS=1 uv run pytest backend/tests/test_publish_filter.py
"""

import copy
import json
import os
from pathlib import Path

import pytest
from probiofit_backend import kb_validate
from probiofit_backend.publish_filter import (
    PublishFilterError,
    check_kb,
    effective_mode,
    filter_kb,
    publish,
)

HERE = Path(__file__).parent
SNAP = HERE / "snapshots" / "publish_filter.json"
FIXTURE = HERE / "fixtures" / "publish_filter_kb.json"
SECTIONS = ("products", "product_strain_links", "approvals")
RAW = "유산균(Lactobacillus rhamnosus GG ATCC 53103), 덱스트린"  # 픽스처의 C003 원재료


def _kb() -> dict:
    """예제 KB + 플래그 ON + C003·수작업 제품과 연결 + 고시형·개별인정형 승인(원문 포함)."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


ORIGIN = {"2010001100001": "C003", "2010001100002": "manual"}


def _reg(**over: tuple[str, str]) -> dict:
    """§4 서두 기본값(S5는 L-S5 행의 '메타데이터·링크만' 가정) + 덮어쓰기."""
    base = {
        "S1": ("unverified", "ids_links_only"),
        "S2": ("denied", "reading_list_only"),
        "S3": ("unverified", "names_ids_links"),
        "S4": ("unverified", "ids_links_only"),
        "S5": ("unverified", "names_ids_links"),
    }
    base.update(over)
    for i in range(6, 11):
        base.setdefault(f"S{i}", ("unverified", "exclude"))
    return {
        k: {"source_id": k, "redistribute_allowed": r, "fallback_mode": m}
        for k, (r, m) in base.items()
    }


ALL_CONFIRMED = {f"S{i}": ("confirmed", "exclude") for i in range(1, 6)}
SCENARIOS = {
    "defaults": _reg(),
    "all_confirmed": _reg(**ALL_CONFIRMED),
    "c003_restricted_names": _reg(S3=("restricted", "names_ids_links")),
    "c003_ids_links_only": _reg(S3=("unverified", "ids_links_only")),
    "c003_denied": _reg(S3=("denied", "names_ids_links")),
    "c003_exclude": _reg(S3=("unverified", "exclude")),
    "approvals_names": _reg(S1=("unverified", "names_ids_links"), S4=("restricted", "none")),
}


def _sections(kb: dict) -> dict:
    return {s: kb.get(s) for s in SECTIONS}


def test_snapshot_per_permission():
    got = {name: _sections(filter_kb(_kb(), reg, ORIGIN)) for name, reg in SCENARIOS.items()}
    if os.environ.get("UPDATE_SNAPSHOTS"):  # 시나리오·구간마다 한 줄
        rows = [
            f'  "{n}/{sec}": {json.dumps(recs, ensure_ascii=False, sort_keys=True)}'
            for n, secs in got.items()
            for sec, recs in secs.items()
        ]
        SNAP.write_text("{\n" + ",\n".join(rows) + "\n}\n", encoding="utf-8")
    assert SNAP.exists(), "스냅숏 없음(UPDATE_SNAPSHOTS=1로 생성)"
    flat = {f"{n}/{sec}": recs for n, secs in got.items() for sec, recs in secs.items()}
    assert flat == json.loads(SNAP.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_filtered_output_passes_own_check(name):
    out = filter_kb(_kb(), SCENARIOS[name], ORIGIN)
    assert check_kb(out, SCENARIOS[name], ORIGIN) == []


@pytest.mark.parametrize(
    "name",
    ["defaults", "all_confirmed", "c003_restricted_names", "c003_ids_links_only", "c003_denied"],
)
def test_publishable_scenarios_are_schema_valid(name):
    out = publish(_kb(), SCENARIOS[name], ORIGIN)
    raw = json.dumps(out, ensure_ascii=False).encode()
    assert kb_validate.validate_bytes(raw) == []


def test_prd_integration_example_names_ids_links():
    """§9 통합 예: C003 unverified + names_ids_links → 원재료·매칭 문자열 0건."""
    text = json.dumps(filter_kb(_kb(), SCENARIOS["defaults"], ORIGIN), ensure_ascii=False)
    assert "raw_material_text" not in text and "matched_source_string" not in text
    assert RAW not in text and "가상 원문" not in text
    out = filter_kb(_kb(), SCENARIOS["defaults"], ORIGIN)
    assert {p["name"] for p in out["products"]} == {"가상 C003 제품", "가상 수작업 제품"}


def test_ids_links_only_drops_names_and_dates():
    out = filter_kb(_kb(), SCENARIOS["c003_ids_links_only"], ORIGIN)
    c003 = next(p for p in out["products"] if p["report_no"] == "2010001100001")
    assert c003 == {"report_no": "2010001100001", "strain_id_token_present": True}
    manual = next(p for p in out["products"] if p["report_no"] == "2010001100002")
    assert manual["name"] == "가상 수작업 제품" and "raw_material_text" not in manual


def test_excluded_product_takes_its_links():
    for name in ("c003_denied", "c003_exclude"):
        out = filter_kb(_kb(), SCENARIOS[name], ORIGIN)
        assert [p["report_no"] for p in out["products"]] == ["2010001100002"]
        assert [lk["product_id"] for lk in out["product_strain_links"]] == ["2010001100002"]


def test_confirmed_overrides_fallback_and_input_untouched():
    kb = _kb()
    before = copy.deepcopy(kb)
    out = filter_kb(kb, SCENARIOS["all_confirmed"], ORIGIN)
    assert kb == before
    c003 = out["products"][0]
    assert c003["raw_material_text"] == RAW  # confirmed = 원문 허용
    # 수작업 제품은 팀 큐레이션 고정 모드라 confirmed여도 원문을 넣지 않는다
    assert "raw_material_text" not in out["products"][1]


def test_unknown_origin_defaults_to_c003():
    out = filter_kb(_kb(), SCENARIOS["c003_ids_links_only"], None)
    assert all("name" not in p for p in out["products"])


def test_check_reports_unfiltered_violations():
    errs = check_kb(_kb(), SCENARIOS["defaults"], ORIGIN)
    assert "products[0].raw_material_text: S3 names_ids_links에서 raw 필드 금지" in errs
    assert (
        "product_strain_links[0].matched_source_string: S3 names_ids_links에서 raw 필드 금지"
        in errs
    )
    assert "approvals[0].ingredient_name: S1 ids_links_only에서 name 필드 금지" in errs
    assert "approvals[1].function_text_raw: S4 ids_links_only에서 raw 필드 금지" in errs


def test_check_is_closed_list():
    kb = _kb()
    kb["products"][0]["price"] = 1000
    kb["new_section"] = []
    kb["product_strain_links"].append({**kb["product_strain_links"][0], "product_id": "999999"})
    errs = check_kb(kb, SCENARIOS["all_confirmed"], ORIGIN)
    assert "products[0].price: 필터 표에 없는 필드" in errs
    assert "new_section: 필터 표에 없는 구간" in errs
    assert "product_strain_links[2]: 출처 소스를 알 수 없음" in errs


def test_warning_citing_excluded_source_blocks_publish():
    kb = _kb()
    kb["warnings"][0]["citation"]["type"] = "nih_ods"  # S6 exclude
    with pytest.raises(PublishFilterError) as err:
        publish(kb, SCENARIOS["defaults"], ORIGIN)
    assert err.value.violations == [
        "warnings[0]: 인용 소스 S6가 exclude(경고는 자동으로 빼지 않음)"
    ]


@pytest.mark.parametrize(
    ("redistribute", "fallback", "mode"),
    [
        ("confirmed", "exclude", "none"),
        ("denied", "none", "exclude"),
        ("unverified", "ids_links_only", "ids_links_only"),
        ("restricted", "reading_list_only", "reading_list_only"),
    ],
)
def test_effective_mode(redistribute, fallback, mode):
    assert effective_mode({"redistribute_allowed": redistribute, "fallback_mode": fallback}) == mode


def test_effective_mode_rejects_unknown():
    with pytest.raises(ValueError):
        effective_mode({"redistribute_allowed": "maybe", "fallback_mode": "none"})


# 시나리오마다 남아야 할 키를 FIELDS 표와 따로 적는다(표 자체의 오분류를 잡기 위해, PRD §9 통합 예).
TEAM_PRODUCT = {"report_no", "strain_id_token_present"}
TEAM_LINK = {"product_id", "strain_id", "match_level", "publishable", "source", "status"}
TEAM_APPROVAL = {"id", "type", "recognition_no", "level", "source", "domains", "strain_ids"}
NAMES = {"name", "company", "chng_dt"}
EXPECTED_C003 = {
    "all_confirmed": (
        TEAM_PRODUCT | NAMES | {"raw_material_text"},
        TEAM_LINK | {"matched_source_string"},
    ),
    "defaults": (TEAM_PRODUCT | NAMES, TEAM_LINK),
    "c003_ids_links_only": (TEAM_PRODUCT, TEAM_LINK),
}


@pytest.mark.parametrize("name", sorted(EXPECTED_C003))
def test_c003_keys_written_out(name):
    out = filter_kb(_kb(), SCENARIOS[name], ORIGIN)
    product, link = EXPECTED_C003[name]
    assert set(out["products"][0]) == product
    assert set(out["product_strain_links"][0]) == link


def test_approval_keys_written_out():
    out = filter_kb(_kb(), SCENARIOS["defaults"], ORIGIN)  # S1·S4 ids_links_only
    assert [set(a) for a in out["approvals"]] == [TEAM_APPROVAL, TEAM_APPROVAL]
    out = filter_kb(_kb(), SCENARIOS["approvals_names"], ORIGIN)  # S1 names, S4 none
    assert set(out["approvals"][0]) == TEAM_APPROVAL | {"ingredient_name"}
    assert set(out["approvals"][1]) == TEAM_APPROVAL | {
        "ingredient_name",
        "function_text_raw",
        "caution_text_raw",
    }


def test_link_to_missing_product_fails_instead_of_dropping():
    kb = _kb()
    kb["product_strain_links"][0]["product_id"] = "999999"
    with pytest.raises(
        PublishFilterError, match="product_strain_links\\[0\\]: 출처 소스를 알 수 없음"
    ):
        publish(kb, SCENARIOS["defaults"], ORIGIN)
    del kb["products"]  # 플래그 OFF 모양인데 연결만 남은 경우도 실패
    with pytest.raises(PublishFilterError):
        filter_kb(kb, SCENARIOS["defaults"], ORIGIN)


def test_warning_citation_fields_follow_cited_source():
    kb = _kb()
    kb["warnings"][0]["citation"]["type"] = "mfds_code"  # S1 기본 ids_links_only → 제목 금지
    with pytest.raises(PublishFilterError) as err:
        publish(kb, SCENARIOS["defaults"], ORIGIN)
    assert err.value.violations == ["warnings[0].citation.title: S1 name 필드 금지"]
    assert publish(kb, SCENARIOS["approvals_names"], ORIGIN)["warnings"] == kb["warnings"]
