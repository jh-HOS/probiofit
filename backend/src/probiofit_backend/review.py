"""검수 보조 API: 변경 전후 diff, 골든 시나리오 미리보기(SESSION_PLAN C7, PRD 부록 C.2).

localhost 전용, 읽기 계산만 한다(DB·KB 파일을 바꾸지 않는다). 승인·발행 API는 없다.

- 변경 전 KB = 기준 kb.json(env PROBIOFIT_KB, 기본 예제 KB. 웹 빌드와 같은 규칙).
- 변경 후 KB = 기준 KB에 고른 초안을 id 순서로 적용한 것.
- entity_key = 섹션 키 필드 값을 "|"로 이은 것(예: product_strain_links "2026000000001|lgg").
- 미리보기는 node로 engine/scripts/preview-cli.mjs를 불러 TS 엔진을 돌린다.
  엔진 모듈이 recommend를 내보내지 않으면 501 engine_not_ready(F4부터 내보냄).
"""

import copy
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from probiofit_backend.api import Conn
from probiofit_backend.kb_validate import validate_bytes

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_KB = ROOT / "kb" / "examples" / "valid" / "minimal.kb.json"
DEFAULT_GOLDEN = ROOT / "engine" / "golden" / "scenarios.json"  # F8이 만든다
PREVIEW_CLI = ROOT / "engine" / "scripts" / "preview-cli.mjs"
ENGINE_TIMEOUT_S = 30

SECTION_KEYS: dict[str, tuple[str, ...]] = {
    "strains": ("id",),
    "approvals": ("id",),
    "warnings": ("id",),
    "display": ("id",),
    "products": ("report_no",),
    "product_strain_links": ("product_id", "strain_id"),
}

router = APIRouter(prefix="/review", tags=["review"])

DraftIds = Annotated[list[int], Field(min_length=1, max_length=50)]
ScenarioId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class DiffIn(BaseModel):
    draft_ids: DraftIds


class ScenarioIn(BaseModel):
    id: ScenarioId
    input: Any


class PreviewIn(BaseModel):
    draft_ids: DraftIds
    scenarios: Annotated[list[ScenarioIn], Field(max_length=200)] | None = None


def entity_key(section: str, item: dict[str, Any]) -> str:
    return "|".join(str(item.get(k)) for k in SECTION_KEYS[section])


def load_base_kb() -> dict[str, Any]:
    path = Path(os.environ.get("PROBIOFIT_KB") or DEFAULT_KB)
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/display")
def display_settings() -> dict[str, Any]:
    kb = load_base_kb()
    defaults = json.loads((ROOT / "kb/display-defaults.json").read_text(encoding="utf-8"))
    overrides = {row["id"]: row for row in kb.get("display", [])}
    return {
        "display": [{**row, **overrides.get(row["id"], {})} for row in defaults],
        "warnings": kb["warnings"],
    }


def digest(kb: dict[str, Any]) -> str:
    """미리보기 입력 식별용 sha256(정렬 키 JSON). 발행 해시(E1 정규 직렬화)와는 다르다."""
    raw = json.dumps(kb, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def field_changes(before: dict | None, after: dict | None) -> list[dict[str, Any]]:
    b, a = before or {}, after or {}
    return [
        {"field": k, "before": b.get(k), "after": a.get(k)}
        for k in sorted(b.keys() | a.keys())
        if b.get(k) != a.get(k)
    ]


def apply_drafts(
    base: dict[str, Any], drafts: list[dict[str, Any]]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """초안을 id 순서로 적용한 새 KB와 항목별 변경 목록. 적용할 수 없으면 HTTPException."""
    kb = copy.deepcopy(base)
    seen: set[tuple[str, str]] = set()
    changes = []
    for d in sorted(drafts, key=lambda d: d["id"]):
        sec, key = d["section"], d["entity_key"]
        if (sec, key) in seen:
            raise HTTPException(409, f"같은 대상의 초안이 둘 이상입니다: {sec}:{key}")
        seen.add((sec, key))
        items: list[dict[str, Any]] = kb.setdefault(sec, [])
        idx = next((i for i, it in enumerate(items) if entity_key(sec, it) == key), None)
        before = None if idx is None else items[idx]
        if d["action"] == "delete":
            if idx is None:
                raise HTTPException(409, f"초안 #{d['id']}: 삭제 대상 {sec}:{key}가 기준 KB에 없음")
            after = None
            del items[idx]
        else:
            after = d["payload"]
            if entity_key(sec, after) != key:
                raise HTTPException(
                    422, f"초안 #{d['id']}: payload 키 {entity_key(sec, after)} ≠ entity_key {key}"
                )
            if idx is None:
                items.append(after)
            else:
                items[idx] = after
        kind = "removed" if after is None else "added" if before is None else "changed"
        if kind == "changed" and before == after:
            kind = "unchanged"
        changes.append(
            {
                "draft_id": d["id"],
                "section": sec,
                "entity_key": key,
                "action": d["action"],
                "status": d["status"],
                "kind": kind,
                "before": before,
                "after": after,
                "fields": field_changes(before, after),
            }
        )
    return kb, changes


def _load_drafts(c: sa.Connection, ids: list[int]) -> list[dict[str, Any]]:
    rows = c.execute(
        sa.text(
            "SELECT id, section, entity_key, action, payload, status FROM draft "
            "WHERE id = ANY(:ids) ORDER BY id"
        ),
        {"ids": ids},
    )
    drafts = [dict(r._mapping) for r in rows]
    missing = sorted(set(ids) - {d["id"] for d in drafts})
    if missing:
        raise HTTPException(404, f"draft id={missing} 없음")
    gone = [d["id"] for d in drafts if d["status"] == "withdrawn"]
    if gone:
        raise HTTPException(409, f"철회된 초안은 비교하지 않습니다: {gone}")
    return drafts


def build(c: sa.Connection, ids: list[int]) -> tuple[dict, dict, list[dict[str, Any]]]:
    base = load_base_kb()
    after, changes = apply_drafts(base, _load_drafts(c, ids))
    return base, after, changes


def run_engine(request: dict[str, Any]) -> dict[str, Any]:
    """node 브리지 호출. 엔진 미구현은 501, node 없음 503, 그 밖 실패 502."""
    node = shutil.which("node")
    if node is None:
        raise HTTPException(503, "node 실행 파일이 없습니다(엔진 미리보기에 필요)")
    try:
        p = subprocess.run(  # noqa: S603 - 고정 경로, 셸 없음
            [node, str(PREVIEW_CLI)],
            input=json.dumps(request, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=ENGINE_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, f"엔진 미리보기가 {ENGINE_TIMEOUT_S}초를 넘었습니다") from None
    if p.returncode not in (0, 3):
        raise HTTPException(502, f"엔진 실행 실패(종료 {p.returncode}): {p.stderr[-500:]}")
    try:
        res = json.loads(p.stdout)
        if p.returncode == 3:
            raise HTTPException(
                501, {"code": res["error"], "engine_version": res["engine_version"]}
            )
        results = [
            {"id": r["id"], "before": r["before"], "after": r["after"]} for r in res["results"]
        ]
        return {"engine_version": res["engine_version"], "results": results}
    except (ValueError, KeyError, TypeError) as exc:  # 깨진 출력은 500이 아니라 502
        raise HTTPException(502, f"엔진 출력 형식 오류: {exc!r}") from None


def _scenarios(given: list[ScenarioIn] | None) -> list[dict[str, Any]]:
    if given:
        return [s.model_dump() for s in given]
    path = Path(os.environ.get("PROBIOFIT_GOLDEN") or DEFAULT_GOLDEN)
    if not path.is_file():
        raise HTTPException(422, f"시나리오가 없고 골든 파일도 없습니다: {path.name}(F8)")
    return json.loads(path.read_text(encoding="utf-8"))


@router.post("/diff")
def diff(body: DiffIn, c: Conn) -> dict[str, Any]:
    base, after, changes = build(c, body.draft_ids)
    raw = json.dumps(after, ensure_ascii=False).encode()
    return {
        "base_kb_version": base.get("kb_version"),
        "changes": changes,
        "validation_errors": validate_bytes(raw),  # 변경 후 KB의 발행 검증(스키마·참조·크기)
    }


@router.post("/preview")
def preview(body: PreviewIn, c: Conn) -> dict[str, Any]:
    base, after, _ = build(c, body.draft_ids)
    scenarios = _scenarios(body.scenarios)
    res = run_engine({"kbs": {"before": base, "after": after}, "scenarios": scenarios})
    return {
        "engine_version": res["engine_version"],
        "base_digest": digest(base),
        "after_digest": digest(after),
        "results": [{**r, "changed": r["before"] != r["after"]} for r in res["results"]],
    }
