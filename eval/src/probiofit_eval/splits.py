"""Deterministic PMID assignments for the offline evaluation."""

import re
from collections.abc import Iterable, Mapping
from hashlib import sha256
from typing import Literal

Split = Literal["dev", "test"]
SPLIT_SEED = "probiofit-i1-v1:"
MIN_TEST_SIZE = 20


def assign_splits(
    pmids: Iterable[str],
    *,
    test_target: int = 20,
    llm_exposed: Iterable[str] = (),
    few_shot: Iterable[str] = (),
    tuned: Iterable[str] = (),
    blind_assignments: Mapping[str, Split] | None = None,
) -> dict[str, Split]:
    """Assign unique PMIDs and return them in stable lexicographic order.

    Pass the saved assignments once blind labeling starts. Their membership is
    preserved even if the caller only supplies newly collected PMIDs.
    """
    if type(test_target) is not int or test_target < MIN_TEST_SIZE:
        raise ValueError("test_target must be an integer of at least 20")

    previous = dict(blind_assignments or {})
    if any(split not in ("dev", "test") for split in previous.values()):
        raise ValueError("Saved assignments must be dev or test")
    candidates = set(pmids) | previous.keys()
    development_only = set(llm_exposed) | set(few_shot) | set(tuned)
    if any(
        not isinstance(pmid, str) or re.fullmatch(r"[1-9][0-9]*", pmid) is None
        for pmid in candidates | development_only
    ):
        raise ValueError("PMIDs must be canonical positive decimal strings")

    test = {pmid for pmid, split in previous.items() if split == "test"}
    if test & development_only:
        raise ValueError("Saved test assignments overlap with development-only PMIDs")
    digests = {
        pmid: sha256((SPLIT_SEED + pmid).encode("utf-8")).digest()
        for pmid in candidates - previous.keys() - development_only
    }
    ranked = sorted(digests, key=lambda pmid: (digests[pmid], pmid))
    even = [pmid for pmid in ranked if digests[pmid][0] % 2 == 0]
    test.update(even[: max(0, test_target - len(test))])
    if blind_assignments is None and len(test) < MIN_TEST_SIZE:
        eligible_dev = [pmid for pmid in ranked if pmid not in test]
        test.update(eligible_dev[: MIN_TEST_SIZE - len(test)])
    return {pmid: "test" if pmid in test else "dev" for pmid in sorted(candidates)}
