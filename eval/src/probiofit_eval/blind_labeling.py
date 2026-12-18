"""Local CLI for independent test-set labeling and adjudication."""

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from probiofit_eval.evidence_fields import EvidenceProposal
from probiofit_eval.records import write_new_text
from probiofit_eval.splits import Split

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Pmid = Annotated[str, Field(pattern=r"\A[1-9][0-9]*\z")]
Digest = Annotated[str, Field(pattern=r"\A[0-9a-f]{64}\z")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LinkContext(Record):
    strain: Identifier
    domain: Identifier


class BlindTask(Record):
    pmid: Pmid
    split: Literal["test"]
    links: dict[Identifier, LinkContext]

    @property
    def digest(self) -> str:
        data = json.dumps(self.model_dump(mode="json"), sort_keys=True).encode("utf-8")
        return sha256(data).hexdigest()


class BlindReview(Record):
    pmid: Pmid
    split: Literal["test"]
    task_sha256: Digest
    reviewer: Identifier
    labeled_blind: Literal[True]
    labels: EvidenceProposal


class GoldRecord(Record):
    task: BlindTask
    labeled_blind: Literal[True]
    adjudicator: Identifier
    reviews: tuple[BlindReview, BlindReview]
    labels: EvidenceProposal


def require_test(assignments: Mapping[str, Split], pmid: str) -> None:
    if assignments.get(pmid) != "test":
        raise ValueError("PMID must be assigned to the test split")


def prepare_task(
    assignments: Mapping[str, Split],
    pmid: str,
    entry: Mapping,
) -> BlindTask:
    require_test(assignments, pmid)
    # Copy only identifiers from the catalog, even when the source has proposal data.
    links = {
        key: {"strain": link["strain"], "domain": link["domain"]}
        for key, link in entry["links"].items()
    }
    return BlindTask.model_validate({"pmid": pmid, "split": "test", "links": links})


def require_links(task: BlindTask, labels: EvidenceProposal) -> None:
    if labels.links.keys() != task.links.keys():
        raise ValueError("Labels must cover exactly the task's evidence links")


def submit_review(
    task: BlindTask, reviewer: str, labels: EvidenceProposal, *, attest_blind: bool
) -> BlindReview:
    if attest_blind is not True:
        raise ValueError("The reviewer must attest to independent blind labeling")
    require_links(task, labels)
    return BlindReview(
        pmid=task.pmid,
        split=task.split,
        task_sha256=task.digest,
        reviewer=reviewer,
        labeled_blind=True,
        labels=labels,
    )


def validate_reviews(
    task: BlindTask,
    first: BlindReview,
    second: BlindReview,
    adjudicator: str,
) -> None:
    if (
        len({first.reviewer.casefold(), second.reviewer.casefold(), adjudicator.strip().casefold()})
        != 3
    ):
        raise ValueError("Two distinct reviewers and a separate adjudicator are required")
    for review in (first, second):
        if review.pmid != task.pmid or review.task_sha256 != task.digest:
            raise ValueError("Both reviews must match the same task")
        require_links(task, review.labels)


def adjudicate(
    assignments: Mapping[str, Split],
    task: BlindTask,
    first: BlindReview,
    second: BlindReview,
    adjudicator: str,
    labels: EvidenceProposal,
) -> GoldRecord:
    require_test(assignments, task.pmid)
    validate_reviews(task, first, second, adjudicator)
    require_links(task, labels)
    return GoldRecord(
        task=task.model_copy(deep=True),
        labeled_blind=True,
        adjudicator=adjudicator,
        reviews=(first.model_copy(deep=True), second.model_copy(deep=True)),
        labels=labels.model_copy(deep=True),
    )


def write_record(path: Path, record: Record) -> None:
    write_new_text(path, record.model_dump_json(indent=2) + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Prepare a proposal-free test task")
    prepare.add_argument("--splits", type=Path, required=True)
    prepare.add_argument("--catalog", type=Path, required=True)
    prepare.add_argument("--pmid", required=True)
    submit = commands.add_parser("submit", help="Record one reviewer's independent labels")
    submit.add_argument("--task", type=Path, required=True)
    submit.add_argument("--reviewer", required=True)
    submit.add_argument("--labels", type=Path, required=True)
    submit.add_argument("--attest-blind", action="store_true", required=True)
    gold = commands.add_parser("adjudicate", help="Keep both reviews beside the final gold labels")
    gold.add_argument("--splits", type=Path, required=True)
    gold.add_argument("--task", type=Path, required=True)
    gold.add_argument("--first", type=Path, required=True)
    gold.add_argument("--second", type=Path, required=True)
    gold.add_argument("--adjudicator", required=True)
    gold.add_argument("--labels", type=Path, required=True)
    for command in (prepare, submit, gold):
        command.add_argument("--out", type=Path, required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            assignments = json.loads(args.splits.read_text(encoding="utf-8-sig"))
            require_test(assignments, args.pmid)
            catalog = json.loads(args.catalog.read_text(encoding="utf-8-sig"))
            task = prepare_task(assignments, args.pmid, catalog[args.pmid])
            write_record(args.out, task)
        else:
            task = BlindTask.model_validate_json(args.task.read_text(encoding="utf-8-sig"))
            labels = EvidenceProposal.model_validate_json(
                args.labels.read_text(encoding="utf-8-sig")
            )
            if args.command == "submit":
                review = submit_review(task, args.reviewer, labels, attest_blind=args.attest_blind)
                write_record(args.out, review)
            else:
                assignments = json.loads(args.splits.read_text(encoding="utf-8-sig"))
                first = BlindReview.model_validate_json(args.first.read_text(encoding="utf-8-sig"))
                second = BlindReview.model_validate_json(
                    args.second.read_text(encoding="utf-8-sig")
                )
                record = adjudicate(assignments, task, first, second, args.adjudicator, labels)
                write_record(args.out, record)
    except FileExistsError:
        print("Output already exists. Choose a new path.", file=sys.stderr)
        return 2
    except ValidationError as error:
        print(error.json(include_input=False, include_context=False), file=sys.stderr)
        return 2
    except (KeyError, AttributeError, TypeError):
        print("Invalid split manifest or catalog entry.", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
