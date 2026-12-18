"""운영 현황 API(SESSION_PLAN D5, PRD 부록 C.2 운영 현황·C.3). localhost 전용, 읽기 위주.

채널(web·ios·android)마다 세 가지를 모아 보여 준다.
- 공개 버전: 배포한 커밋에 다는 annotated 태그(`git tag -a`) `deploy/<채널>/v<KB 버전>`. 버전은
  앱 버전이 아니라 그 빌드에 든 kb_version이다(발행 = 승인된 KB를 넣은 재빌드, 부록 C.3). 태그를 단
  시각이 가장 늦은 것이 현재 공개 버전이라 옛 커밋으로 복원 배포해도 맞게 나온다. lightweight 태그는
  시각이 커밋 시각이라 쓰지 않고, 형식이 다른 deploy/ 태그와 함께 경고로 돌려준다.
- 빌드 기록: 마지막 로컬 빌드의 `dist/channels/<채널>/build-manifest.json`(E5 build-channels가 씀,
  env PROBIOFIT_CHANNELS_DIR로 바꿀 수 있음). source_commit이 없으면 dev 빌드다.
- 스토어 심사 상태(ios·android): 수동 입력(store_review, append-only). 가장 최근 행이 현재 상태.
마지막 성공 수집 시각은 ingest_run의 completed 실행 중 원천별 가장 늦은 finished_at이다.

배포·발행 동작은 없다(발행은 승인된 PR 머지 후 재빌드, 태그는 배포한 사람이 git으로 단다).
"""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from probiofit_backend.api import Conn

ROOT = Path(__file__).resolve().parents[3]
CHANNELS = ("web", "ios", "android")
STORE_CHANNELS = ("ios", "android")
TAG_PREFIX = "refs/tags/deploy/"
TAG_RE = re.compile(r"^deploy/(web|ios|android)/v(\d+\.\d+\.\d+)$")
GIT_TIMEOUT_S = 10
# 태그 이름, 태그 객체 종류(annotated = tag), 태그 단 시각, 가리키는 객체 종류(commit이어야 함)·sha
TAG_FORMAT = (
    "%(refname:lstrip=2)%09%(objecttype)%09%(creatordate:iso-strict)"
    "%09%(*objecttype)%09%(*objectname)"
)
# 마지막 --sort가 1차 키: 태그 단 시각 내림차순, 같은 초면 버전 내림차순
TAG_SORT = ["--sort=-version:refname", "--sort=-creatordate"]

StoreStatus = Literal["not_submitted", "in_review", "approved", "rejected", "released"]

router = APIRouter(prefix="/ops", tags=["ops"])


class StoreReviewIn(BaseModel):
    app_version: Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]
    status: StoreStatus
    actor: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


def channels_dir() -> Path:
    return Path(os.environ.get("PROBIOFIT_CHANNELS_DIR") or ROOT / "dist" / "channels")


def parse_tags(out: str) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """for-each-ref 출력(생성 시각 내림차순) → 채널별 최신 태그, 형식 경고."""
    latest: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    for line in out.splitlines():
        if not line.strip():
            continue
        name, kind, date, target, peeled = (line.split("\t") + [""] * 4)[:5]
        m = TAG_RE.match(name)
        if not m:
            warnings.append(f"형식이 아닌 배포 태그 무시: {name}(deploy/<web|ios|android>/vX.Y.Z)")
            continue
        if kind != "tag":
            warnings.append(f"lightweight 배포 태그 무시: {name}(git tag -a로 다시 달 것)")
            continue
        if target != "commit":
            warnings.append(f"커밋이 아닌 것을 가리키는 배포 태그 무시: {name}")
            continue
        channel, version = m.groups()
        latest.setdefault(
            channel, {"tag": name, "version": version, "commit": peeled, "tagged_at": date}
        )
    return latest, warnings


def read_tags(repo: Path = ROOT) -> tuple[dict[str, dict[str, Any]], list[str]]:
    try:
        out = subprocess.run(
            ["git", "for-each-ref", *TAG_SORT, f"--format={TAG_FORMAT}", TAG_PREFIX],
            cwd=repo, capture_output=True, text=True, timeout=GIT_TIMEOUT_S, check=True,
        ).stdout  # fmt: skip
    except (OSError, subprocess.SubprocessError) as e:
        return {}, [f"git 태그 조회 실패: {type(e).__name__}"]
    return parse_tags(out)


def read_build(channel: str, root: Path) -> dict[str, Any] | None:
    """채널 빌드 manifest. 없으면 None, 읽기 실패면 error만 담는다."""
    path = root / channel / "build-manifest.json"
    if not path.is_file():
        return None
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"error": f"build-manifest.json 읽기 실패: {type(e).__name__}"}
    got = m.get("channel") if isinstance(m, dict) else None
    if got != channel:
        return {"error": f"build-manifest.json channel 불일치: {got!r}"}
    return {
        "kb_version": m.get("kb_version"),
        "kb_sha256": m.get("kb_sha256"),
        "bundle_sha256": m.get("bundle_sha256"),
        "feature_product_match": m.get("feature_product_match"),
        "source_commit": m.get("source_commit"),
        "mode": "release" if m.get("source_commit") else "dev",
    }


def latest_store(c: sa.Connection) -> dict[str, dict[str, Any]]:
    rows = c.execute(
        sa.text(
            "SELECT DISTINCT ON (channel) channel, app_version, status, actor, note, at "
            "FROM store_review ORDER BY channel, at DESC, id DESC"
        )
    )
    return {r.channel: dict(r._mapping) for r in rows}


def last_ingests(c: sa.Connection) -> list[dict[str, Any]]:
    """원천별 마지막 성공(completed) 시각과 마지막 실행 상태."""
    rows = c.execute(
        sa.text(
            "SELECT source_id, "
            "max(finished_at) FILTER (WHERE status = 'completed') AS last_success_at, "
            "(array_agg(status ORDER BY started_at DESC, id DESC))[1] AS last_status, "
            "max(started_at) AS last_started_at "
            "FROM ingest_run GROUP BY source_id ORDER BY source_id"
        )
    )
    return [dict(r._mapping) for r in rows]


def channel_checks(channel: str, public: dict | None, build: dict | None) -> list[str]:
    """공개 태그와 빌드 기록을 맞대어 본 확인 메시지(차단 아님, 표시용)."""
    notes = []
    if public is None:
        notes.append("공개 태그 없음(아직 배포 기록 없음)")
    if build is None:
        notes.append("빌드 기록 없음(build-channels 미실행)")
    elif "error" in build:
        notes.append(build["error"])
    elif build["mode"] == "dev":
        notes.append("마지막 빌드는 dev(예제 KB·검사 생략)")
    if public and build and "error" not in build:
        if build["kb_version"] != public["version"]:
            notes.append(f"빌드 {build['kb_version']} ≠ 공개 {public['version']}(미배포 빌드)")
        elif build["source_commit"] and build["source_commit"] != public["commit"]:
            notes.append("빌드 커밋 ≠ 태그 커밋(같은 버전 다른 소스)")
    return notes


def bundles_consistent(builds: dict[str, dict | None]) -> bool | None:
    """세 채널 빌드의 KB·번들 해시가 모두 같은지. 하나라도 없으면 None."""
    vals = [b for b in builds.values()]
    if any(b is None or "error" in b for b in vals):
        return None
    return len({(b["kb_sha256"], b["bundle_sha256"]) for b in vals}) == 1  # type: ignore[index]


@router.get("/status")
def ops_status(c: Conn) -> dict[str, Any]:
    tags, warnings = read_tags()
    root = channels_dir()
    builds = {ch: read_build(ch, root) for ch in CHANNELS}
    store = latest_store(c)
    channels = [
        {
            "channel": ch,
            "public": tags.get(ch),
            "build": builds[ch],
            "store": store.get(ch) if ch in STORE_CHANNELS else None,
            "checks": channel_checks(ch, tags.get(ch), builds[ch]),
        }
        for ch in CHANNELS
    ]
    return {
        "channels": channels,
        "bundles_consistent": bundles_consistent(builds),
        "ingests": last_ingests(c),
        "warnings": warnings,
    }


@router.get("/store/{channel}")
def store_history(channel: Literal["ios", "android"], c: Conn) -> list[dict[str, Any]]:
    rows = c.execute(
        sa.text(
            "SELECT id, channel, app_version, status, actor, note, at FROM store_review "
            "WHERE channel = :ch ORDER BY at DESC, id DESC LIMIT 100"
        ),
        {"ch": channel},
    )
    return [dict(r._mapping) for r in rows]


@router.post("/store/{channel}", status_code=201)
def record_store(channel: Literal["ios", "android"], body: StoreReviewIn, c: Conn) -> dict:
    row = c.execute(
        sa.text(
            "INSERT INTO store_review (channel, app_version, status, actor, note) "
            "VALUES (:ch, :v, :s, :a, :n) "
            "RETURNING id, channel, app_version, status, actor, note, at"
        ),
        {
            "ch": channel,
            "v": body.app_version,
            "s": body.status,
            "a": body.actor,
            "n": body.note or None,
        },  # fmt: skip
    ).one()
    return dict(row._mapping)
