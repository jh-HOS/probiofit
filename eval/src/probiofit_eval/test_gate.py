"""Freeze the M02 baseline and guard test inference before handing off to a predictor."""

import argparse
import json
import sys
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, TypeVar
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from probiofit_eval.records import record_validator, write_new_text
from probiofit_eval.splits import SPLIT_SEED

Pmid = Annotated[str, Field(pattern=r"\A[1-9][0-9]*\z")]
Result = TypeVar("Result")
D15_SCHEMA = "experiment-run.schema.json"
CONFIG_KEYS = ("model", "prompt_sha256", "schema_sha256", "split_seed")


class PmidManifest(BaseModel):
    """PMIDs from the I1 split, few-shot examples and tuning records."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    dev: tuple[Pmid, ...]
    test: tuple[Pmid, ...]
    few_shot: tuple[Pmid, ...]
    tuned: tuple[Pmid, ...]

    def check_leakage(self) -> None:
        test = set(self.test)
        if not test:
            raise ValueError("Test PMID list is empty")
        for source in ("dev", "few_shot", "tuned"):
            overlap = test.intersection(getattr(self, source))
            if overlap:
                raise ValueError(f"Test PMID leakage in {source}: {', '.join(sorted(overlap))}")


@dataclass(frozen=True)
class RunConfig:
    """Immutable file bytes so the predictor can use the same content that was hashed."""

    model: str
    prompt: bytes
    schema: bytes

    @classmethod
    def from_files(cls, model: str, prompt: Path, schema: Path) -> "RunConfig":
        return cls(model, prompt.read_bytes(), schema.read_bytes())

    def identity(self) -> dict[str, str]:
        if not self.model.strip():
            raise ValueError("A model string is required")
        return {
            "model": self.model,
            "prompt_sha256": sha256(self.prompt).hexdigest(),
            "schema_sha256": sha256(self.schema).hexdigest(),
            "split_seed": SPLIT_SEED,
        }


def _record(config: RunConfig, *, started: datetime, repeat: int, exploratory: bool) -> dict:
    record = {
        "run_id": str(uuid4()),
        "experiment": "M02",
        "executed_at": started.isoformat(),
        **config.identity(),
        "package_versions": {
            name: version(name)
            for name in ("probiofit-eval", "pydantic", "langchain-anthropic", "langchain-core")
        },
        "repeat": repeat,
        "metrics": {},
        "frozen_baseline": not exploratory,
        "exploratory": exploratory,
    }
    if not record_validator(D15_SCHEMA).is_valid(record):
        raise ValueError("Invalid D15 run record")
    return record


def freeze_baseline(path: Path, config: RunConfig, manifest: PmidManifest) -> dict:
    """Write the D15 repeat-zero record before any test execution."""
    manifest.check_leakage()
    record = _record(config, started=datetime.now(UTC), repeat=0, exploratory=False)
    write_new_text(path, json.dumps(record, indent=2) + "\n")
    return record


def _load_freeze(path: Path) -> dict:
    try:
        record = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as error:
        raise ValueError("D15 baseline freeze is required before test execution") from error
    if not record_validator(D15_SCHEMA).is_valid(record) or record["repeat"] != 0:
        raise ValueError("A valid D15 baseline freeze record (repeat 0) is required")
    if record["split_seed"] != SPLIT_SEED:
        raise ValueError("D15 baseline freeze uses a different split seed")
    return record


def _check_run(frozen: dict, record: dict) -> None:
    if (
        not record_validator(D15_SCHEMA).is_valid(record)
        or record["experiment"] != "M02"
        or record["repeat"] < 1
    ):
        raise ValueError("A valid D15 M02 execution record is required")
    if record["split_seed"] != SPLIT_SEED:
        raise ValueError("D15 execution uses a different split seed")
    if record["frozen_baseline"] == record["exploratory"]:
        raise ValueError("D15 execution must be labeled baseline or exploratory")
    started = datetime.fromisoformat(record["executed_at"].upper())
    frozen_at = datetime.fromisoformat(frozen["executed_at"].upper())
    if frozen_at >= started:
        raise ValueError("D15 baseline freeze must precede test execution")
    if started > datetime.now(UTC):
        raise ValueError("D15 execution timestamp is in the future")
    if not record["exploratory"] and any(frozen[key] != record[key] for key in CONFIG_KEYS):
        raise ValueError("Current model, prompt or schema differs from the frozen baseline")


def check_test_pmids(manifest: PmidManifest, test_pmids: Collection[str]) -> tuple[str, ...]:
    manifest.check_leakage()
    requested = set(test_pmids)
    if not requested or not requested.issubset(manifest.test):
        raise ValueError("Every requested PMID must belong to the test split")
    if len(requested) != len(test_pmids):
        raise ValueError("Duplicate requested test PMID")
    return tuple(sorted(requested))


def validate_scoring_runs(freeze_path: Path, records: Sequence[dict]) -> None:
    """Require three consistently configured, post-freeze executions for scoring."""
    frozen = _load_freeze(freeze_path)
    for record in records:
        _check_run(frozen, record)
    if [record["repeat"] for record in records] != [1, 2, 3]:
        raise ValueError("D15 execution records must be in repeat order 1, 2, 3")
    if len({record["run_id"] for record in records}) != 3:
        raise ValueError("Prediction repeats require distinct D15 run IDs")
    keys = (*CONFIG_KEYS, "exploratory")
    if len({tuple(record[key] for key in keys) for record in records}) != 1:
        raise ValueError("Prediction repeats must share one configuration and execution mode")


def run_test_experiment(
    freeze_path: Path,
    config: RunConfig,
    manifest: PmidManifest,
    test_pmids: Collection[str],
    predict: Callable[[RunConfig, tuple[str, ...]], Result],
    *,
    repeat: int,
    exploratory: bool = False,
) -> tuple[dict, Result]:
    """Validate the run before the callback may load any abstracts or call the provider.

    The callback must use the provided model and bytes. Keep its predictions internal
    and use the separate D15 record for I4 metrics.
    """
    started = datetime.now(UTC)
    requested = check_test_pmids(manifest, test_pmids)
    if type(repeat) is not int or repeat < 1 or type(exploratory) is not bool:
        raise ValueError("Test execution requires a positive repeat and a boolean exploratory flag")
    frozen = _load_freeze(freeze_path)
    record = _record(config, started=started, repeat=repeat, exploratory=exploratory)
    _check_run(frozen, record)
    return record, predict(config, requested)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--prompt", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New D15 baseline freeze record")
    args = parser.parse_args(argv)
    try:
        manifest = PmidManifest.model_validate_json(args.manifest.read_text(encoding="utf-8-sig"))
        config = RunConfig.from_files(args.model, args.prompt, args.schema)
        freeze_baseline(args.out, config, manifest)
    except FileExistsError:
        print("Baseline freeze already exists.", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
