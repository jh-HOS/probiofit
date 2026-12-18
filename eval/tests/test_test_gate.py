import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from probiofit_eval.test_gate import (
    PmidManifest,
    RunConfig,
    freeze_baseline,
    main,
    run_test_experiment,
    validate_scoring_runs,
)

CONFIG = RunConfig("model-v1", b"baseline prompt", b'{"type":"object"}')
MANIFEST = PmidManifest(dev=("1",), test=("2", "3"), few_shot=("1",), tuned=("1",))


def unexpected(*args):
    pytest.fail("Denied execution reached the predictor")


@pytest.mark.parametrize("exploratory", [False, True])
def test_execution_without_freeze_does_not_call_predictor(tmp_path: Path, exploratory: bool):
    with pytest.raises(ValueError, match="freeze is required"):
        run_test_experiment(
            tmp_path / "missing.json",
            CONFIG,
            MANIFEST,
            ["2"],
            unexpected,
            repeat=1,
            exploratory=exploratory,
        )


@pytest.mark.parametrize("source", ["dev", "few_shot", "tuned"])
def test_leakage_checked_against_entire_test_split(tmp_path: Path, source: str):
    freeze = tmp_path / "baseline.json"
    freeze_baseline(freeze, CONFIG, MANIFEST)
    # PMID 3 is not requested in this run, but still belongs to the test split.
    leaked = MANIFEST.model_copy(update={source: ("3",)})
    with pytest.raises(ValueError, match=f"leakage in {source}"):
        run_test_experiment(freeze, CONFIG, leaked, ["2"], unexpected, repeat=1)


@pytest.mark.parametrize(
    "change", [{"model": "model-v2"}, {"prompt": b"new prompt"}, {"schema": b"{}"}]
)
def test_drift_requires_exploratory(tmp_path: Path, change: dict):
    freeze = tmp_path / "baseline.json"
    baseline = freeze_baseline(freeze, CONFIG, MANIFEST)
    changed = replace(CONFIG, **change)
    with pytest.raises(ValueError, match="differs from the frozen baseline"):
        run_test_experiment(freeze, changed, MANIFEST, ["2"], unexpected, repeat=1)
    result, args = run_test_experiment(
        freeze, changed, MANIFEST, ["3", "2"], lambda *args: args, repeat=1, exploratory=True
    )
    assert args == (changed, ("2", "3"))
    assert result["exploratory"] is True
    assert result["frozen_baseline"] is False
    assert json.loads(freeze.read_text()) == baseline


def test_freeze_cli_and_scoring_records(tmp_path: Path):
    manifest, prompt, schema, freeze = [
        tmp_path / name for name in ("manifest.json", "prompt.txt", "schema.json", "baseline.json")
    ]
    manifest.write_text(MANIFEST.model_dump_json(), encoding="utf-8")
    prompt.write_bytes(CONFIG.prompt)
    schema.write_bytes(CONFIG.schema)
    args = [
        "--manifest",
        str(manifest),
        "--prompt",
        str(prompt),
        "--schema",
        str(schema),
        "--model",
        CONFIG.model,
        "--out",
        str(freeze),
    ]
    assert main(args) == 0
    assert main(args) == 2
    records = [
        run_test_experiment(freeze, CONFIG, MANIFEST, ["2"], lambda *_: {}, repeat=repeat)[0]
        for repeat in (1, 2, 3)
    ]
    validate_scoring_runs(freeze, records)
    assert all(record["frozen_baseline"] for record in records)
    with pytest.raises(ValueError, match="repeat order"):
        validate_scoring_runs(freeze, records[::-1])
    early = records[0] | {"executed_at": "2000-01-01T00:00:00Z"}
    with pytest.raises(ValueError, match="precede test execution"):
        validate_scoring_runs(freeze, [early, *records[1:]])
    with pytest.raises(ValueError, match="belong to the test split"):
        run_test_experiment(freeze, CONFIG, MANIFEST, ["1"], unexpected, repeat=1)


def test_future_or_wrong_seed_freeze_is_denied(tmp_path: Path):
    freeze = tmp_path / "baseline.json"
    record = freeze_baseline(freeze, CONFIG, MANIFEST)
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    for change, message in [
        ({"executed_at": future}, "precede test execution"),
        ({"split_seed": "other"}, "different split seed"),
        ({"repeat": 1}, "repeat 0"),
    ]:
        freeze.write_text(json.dumps(record | change), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            run_test_experiment(freeze, CONFIG, MANIFEST, ["2"], unexpected, repeat=1)
