"""발행 잡: 변경 묶음 적용 → 플래그별 제품 제외 → 권한 필터·검증 → 정규 직렬화 kb.json + sha256.

SESSION_PLAN E1, PRD §4.2 발행 잡·AR-S2 빌드 순서 ①, NFR-4·8.

입력: 기준 kb.json(지금 발행본), D3 변경 묶음(`kb/changes/drafts-*.json`, 검수 완료 초안),
kb_version, published_at, env FEATURE_PRODUCT_MATCH(기본 OFF), DB source_registry·product.source.
- 변경 묶음은 draft_id 순서로 적용한다(review.apply_drafts와 같은 규칙). 대시보드 검수자가 없거나
  작성자와 같으면 거절한다. PR 승인 확인은 E3 몫이다.
- 플래그 OFF면 products·product_strain_links 키를 아예 뺀다(F-6, AC-6.4). ON이면 둘 다 있어야 한다.
  L3 연결은 스키마(match_level L1·L2만)가 막는다.
- publish_filter.publish로 필드별 권한 필터·위반 검사·kb_validate(스키마·참조·루브릭 결합·필수 경고·
  크기)를 거친다. 그 결과(실제 배포 문자열)에 금칙어·위치 lint(copy_lint, E2)를 돌려 위반이면
  거절한다. 승인 확인은 E3에서 붙인다.
- 정규 직렬화: 키 코드포인트 정렬, 들여쓰기 2칸, 비ASCII 그대로, LF, 끝 줄바꿈 1개,
  NaN·Infinity 거절. published_at은 형식(스키마)만 보고 기준보다 이른지는 검사하지 않는다.
  배열 순서는 입력 순서를 유지한다(엔진 결과에 영향이 없게 바꾸지 않음). 현재 시각·난수를 쓰지
  않으므로 같은 입력이면 같은 바이트다. sha256은 이 바이트 그대로의 해시이고, 웹 prepare-kb가
  머지된 파일에서 계산하는 값과 같다(AR-S2 ②).

사용: uv run --env-file .env python -m probiofit_backend.publish_job --base <kb.json>
      --changes kb/changes/drafts-1.json [...] --kb-version 0.2.0
      --published-at 2026-12-10T09:00:00+09:00 --out <kb.json>
(종료 코드 0 = 발행 파일 작성, 1 = 거절. stdout에 sha256)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from probiofit_backend import copy_lint, kb_validate
from probiofit_backend.publish_filter import (
    PublishFilterError,
    load_product_sources,
    load_registry,
    publish,
)
from probiofit_backend.review import SECTION_KEYS, apply_drafts

PRODUCT_KEYS = ("products", "product_strain_links")
CHANGE_KEYS = {"draft_id", "section", "entity_key", "action", "payload", "author", "reviewer"}


class PublishJobError(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


def canonical_bytes(kb: dict[str, Any]) -> bytes:
    text = json.dumps(kb, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
    return (text + "\n").encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _semver(v: Any) -> tuple[int, ...]:
    if not isinstance(v, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v):
        raise ValueError(v)
    return tuple(int(x) for x in v.split("."))


def _who(v: Any) -> str | None:
    """작성자·검수자 비교용 정규화(앞뒤 공백·대소문자 무시). 빈 값이면 None."""
    return v.strip().casefold() or None if isinstance(v, str) else None


def check_changes(changes: list[Any]) -> list[str]:
    """변경 묶음 항목 형태와 대시보드 검수 기록(작성자 ≠ 검수자) 확인."""
    errs: list[str] = []
    ids: list[Any] = []
    for i, ch in enumerate(changes):
        where = f"changes[{i}]"
        if not isinstance(ch, dict) or set(ch) != CHANGE_KEYS:
            errs.append(f"{where}: 키가 {sorted(CHANGE_KEYS)}와 다름")
            continue
        if type(ch["draft_id"]) is not int:
            errs.append(f"{where}: draft_id가 정수가 아님")
            continue
        ids.append(ch["draft_id"])
        if not all(isinstance(ch[k], str) for k in ("section", "entity_key", "action")):
            errs.append(f"{where}: section·entity_key·action은 문자열")
            continue
        if ch["section"] not in SECTION_KEYS:
            errs.append(f"{where}: 알 수 없는 section {ch['section']!r}")
        if ch["action"] not in ("upsert", "delete"):
            errs.append(f"{where}: 알 수 없는 action {ch['action']!r}")
        elif (ch["action"] == "upsert") != isinstance(ch["payload"], dict):
            errs.append(f"{where}: upsert에는 payload 객체, delete에는 null")
        author, reviewer = _who(ch["author"]), _who(ch["reviewer"])
        if author is None:
            errs.append(f"{where}: 작성자 없음")
        if reviewer is None:
            errs.append(f"{where}: 대시보드 검수자 없음(검수 완료 초안만 발행)")
        elif reviewer == author:
            errs.append(f"{where}: 작성자와 검수자가 같음")
    dupes = sorted({x for x in ids if ids.count(x) > 1}, key=str)
    errs += [f"draft_id {d} 중복" for d in dupes]
    return errs


def build_kb(
    base: dict[str, Any],
    changes: list[Any],
    *,
    kb_version: str,
    published_at: str,
    product_match: bool,
    registry: dict[str, dict[str, Any]],
    product_sources: dict[str, str] | None = None,
    allowlist: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """발행할 KB(dict). 거절 사유가 있으면 PublishJobError. allowlist 기본은 kb/lint 파일."""
    if errs := kb_validate.validate_bytes(json.dumps(base, ensure_ascii=False).encode("utf-8")):
        raise PublishJobError([f"기준 KB: {e}" for e in errs])  # 모양이 틀린 기준은 적용 전에 거절
    if errs := check_changes(changes):
        raise PublishJobError(errs)
    if not product_match and (
        sections := sorted({ch["section"] for ch in changes} & set(PRODUCT_KEYS))
    ):  # OFF 발행에서 빼면 검수한 제품 초안이 흔적 없이 사라진다
        raise PublishJobError([f"플래그 OFF에서 제품 초안 발행 불가: {', '.join(sections)}"])
    old = base.get("kb_version", "0.0.0")
    try:
        newer = _semver(kb_version) > _semver(old)
    except ValueError:
        raise PublishJobError([f"kb_version 형식 오류: {kb_version!r}(기준 {old!r})"]) from None
    if not newer:
        raise PublishJobError([f"kb_version {kb_version}은 기준 {old}보다 커야 함"])
    drafts = [
        {"id": ch["draft_id"], "status": "reviewed", **ch} for ch in changes
    ]  # apply_drafts 입력 모양
    try:
        kb, _ = apply_drafts(base, drafts)
    except HTTPException as exc:
        raise PublishJobError([str(exc.detail)]) from None
    kb["kb_version"] = kb_version
    kb["published_at"] = published_at
    kb["feature_product_match"] = product_match
    if product_match:
        missing = [k for k in PRODUCT_KEYS if k not in kb]
        if missing:
            raise PublishJobError([f"플래그 ON인데 {', '.join(missing)} 없음"])
    else:
        for k in PRODUCT_KEYS:
            kb.pop(k, None)
    try:
        kb = publish(kb, registry, product_sources)
    except PublishFilterError as err:
        raise PublishJobError(err.violations) from None
    if errs := copy_lint.lint_kb(kb, allowlist):  # 필터 뒤 = 배포되는 문자열만(NFR-8)
        raise PublishJobError(errs)
    return kb


def run(base: dict[str, Any], changes: list[Any], **kw: Any) -> tuple[bytes, str]:
    """(정규 바이트, sha256). 직렬화한 바이트로 크기 예산까지 다시 검사한다."""
    data = canonical_bytes(build_kb(base, changes, **kw))
    if errs := kb_validate.validate_bytes(data):
        raise PublishJobError(errs)
    return data, sha256_hex(data)


def _read_json(path: Path) -> Any:
    """UTF-8(BOM 거절) JSON. 실패는 OSError·ValueError."""
    return json.loads(path.read_bytes().decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    import sqlalchemy as sa

    ap = argparse.ArgumentParser(prog="python -m probiofit_backend.publish_job")
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--changes", type=Path, nargs="*", default=[])
    ap.add_argument("--kb-version", required=True)
    ap.add_argument("--published-at", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        base = _read_json(args.base)
        changes: list[Any] = []
        for path in args.changes:
            loaded = _read_json(path)
            if not isinstance(loaded, list):
                raise ValueError(f"{path}: 변경 묶음은 배열이어야 함")
            changes += loaded
        allowlist = copy_lint.load_allowlist()
        engine = sa.create_engine(os.environ["DATABASE_URL"])
        with engine.connect() as c:
            registry, sources = load_registry(c), load_product_sources(c)
        engine.dispose()
    except (OSError, ValueError, KeyError, sa.exc.SQLAlchemyError) as exc:
        print(f"FAIL 입력·DB 읽기: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    product_match = os.environ.get("FEATURE_PRODUCT_MATCH", "").strip().lower() == "true"
    try:
        data, digest = run(
            base,
            changes,
            kb_version=args.kb_version,
            published_at=args.published_at,
            product_match=product_match,
            registry=registry,
            product_sources=sources,
            allowlist=allowlist,
        )
    except PublishJobError as err:
        print("FAIL 발행 거절", *(f"  - {e}" for e in err.errors), sep="\n", file=sys.stderr)
        return 1
    try:
        args.out.write_bytes(data)  # 바이트 그대로(Windows 줄바꿈 변환 없음)
    except OSError as exc:
        print(f"FAIL 쓰기: {exc}", file=sys.stderr)
        return 1
    print(f"sha256 {digest}  {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
