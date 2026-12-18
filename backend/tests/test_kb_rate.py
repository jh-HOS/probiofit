"""B9 kb_L1_rate: B2와 같은 표본, L1/L2/L3 분류, KB 없음 산출 불가, 게이트 파일 병합(§4.5 D-1 ②)."""

import json

from probiofit_backend import token_rate
from probiofit_backend.kb_rate import measure, write_gate
from probiofit_backend.species_match import SpeciesMatcher
from probiofit_backend.strain_token import Strain, StrainMatcher

STRAINS = [
    Strain("lrh-gg", "Lacticaseibacillus", "rhamnosus", None, "GG", ("ATCC 53103",)),
]
RAWS = [
    "Lacticaseibacillus rhamnosus GG",  # L1(균주 명칭)
    "Lactobacillus 균주, ATCC 53103",  # L1(기탁번호)
    "Lacticaseibacillus rhamnosus(고시형)",  # L2
    "Lacticaseibacillus casei(고시형)",  # L3(속만)
    "Bifidobacterium longum",  # KB 이름 없음
]


def rows(k: int = 20) -> list[dict]:
    return [
        {"PRDLST_REPORT_NO": f"2020-{i:04d}", "PRDLST_NM": "유산균", "RAWMTRL_NM": RAWS[i % 5]}
        for i in range(k)
    ]


def run(data, strains=STRAINS):
    return measure(data, StrainMatcher(strains), SpeciesMatcher(strains), len(strains))


def test_same_sample_as_token_rate_and_levels():
    data = rows(300)
    r = run(data)
    frame_size, sample = token_rate.draw_sample(data)
    assert (r["frame_size"], r["n"]) == (frame_size, len(sample)) == (300, 200)
    by_raw = {raw: sum(s["RAWMTRL_NM"] == raw for s in sample) for raw in RAWS}
    cov = r["coverage_internal"]
    assert r["l1_hits"] == by_raw[RAWS[0]] + by_raw[RAWS[1]]
    assert (cov["l2_species_only"], cov["l3_genus_only"], cov["no_kb_name"]) == (
        by_raw[RAWS[2]],
        by_raw[RAWS[3]],
        by_raw[RAWS[4]],
    )
    assert r["kb_L1_rate"] == r["l1_hits"] / 200
    assert r["verdict"] == token_rate.verdict(r["kb_L1_rate"], 200)
    assert {h["strain_ids"][0] for h in r["hit_examples"]} == {"lrh-gg"}


def test_no_kb_strains_is_not_computable():
    r = run(rows(), strains=[])
    assert (r["kb_L1_rate"], r["verdict"], r["l1_hits"]) == (None, "산출 불가", 0)


def test_small_sample_caps_verdict():
    r = run(rows(10))
    assert (r["n"], r["small_sample"], r["verdict"]) == (10, True, "주의")  # 40%지만 n<50


def test_write_gate_keeps_token_present_rate(tmp_path):
    out = tmp_path / "gates.json"
    out.write_text(json.dumps({"dataset_id": "PBF-D01", "gates": {"token_present_rate": {"n": 1}}}))
    write_gate(out, run(rows()), run_id=7)
    gates = json.loads(out.read_text(encoding="utf-8"))["gates"]
    assert gates["token_present_rate"] == {"n": 1}
    assert gates["kb_L1_rate"]["source_ingest_run"] == 7
    assert "l3_genus_only" in gates["kb_L1_rate"]["coverage_internal"]
