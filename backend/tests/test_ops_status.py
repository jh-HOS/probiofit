"""운영 현황(D5): 채널별 공개 태그·빌드 기록·스토어 수동 상태·마지막 성공 수집 시각."""

import json
import os
import subprocess
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from probiofit_backend import ops_status
from probiofit_backend.api import create_app

SHA_A, SHA_B = "a" * 64, "b" * 64


def git(repo, *args, date="2026-12-01T00:00:00+00:00"):
    env = {**os.environ, "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date}
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   cwd=repo, env=env, check=True, capture_output=True)  # fmt: skip


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    git(r, "commit", "-q", "--allow-empty", "-m", "c1")
    return r


def head(repo):
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True,
                          text=True, check=True).stdout.strip()  # fmt: skip


def test_latest_tag_per_channel_by_creation_time(repo):
    git(repo, "tag", "-a", "deploy/web/v0.1.0", "-m", "w1", date="2026-12-01T00:00:00+00:00")
    c1 = head(repo)
    git(repo, "commit", "-q", "--allow-empty", "-m", "c2", date="2026-12-02T00:00:00+00:00")
    git(repo, "tag", "-a", "deploy/web/v0.2.0", "-m", "w2", date="2026-12-02T00:00:00+00:00")
    git(repo, "tag", "-a", "deploy/ios/v0.2.0", "-m", "i1", date="2026-12-02T00:00:00+00:00")
    # 옛 커밋으로 복원 배포: 버전이 낮고 커밋도 옛것이지만 나중에 단 태그가 현재 공개 버전이다
    git(
        repo,
        "tag",
        "-a",
        "deploy/web/v0.1.1",
        c1,
        "-m",
        "restore",
        date="2026-12-03T00:00:00+00:00",
    )
    # lightweight 태그는 시각이 커밋 시각이라 쓰지 않는다(경고)
    git(repo, "tag", "deploy/ios/v0.3.0", date="2026-12-04T00:00:00+00:00")
    git(repo, "tag", "-a", "deploy/web/latest", "-m", "x", date="2026-12-04T00:00:00+00:00")
    git(repo, "branch", "deploy/android/v0.1.0")  # 같은 이름 브랜치가 있어도 태그로 읽는다
    git(repo, "tag", "-a", "deploy/android/v0.1.0", "-m", "a", date="2026-12-02T00:00:00+00:00")
    git(
        repo,
        "tag",
        "-a",
        "deploy/android/v0.2.0",
        "deploy/android/v0.1.0",
        "-m",
        "tag of tag",
        date="2026-12-05T00:00:00+00:00",
    )  # 태그를 가리키는 태그는 커밋을 알 수 없어 무시
    git(repo, "tag", "v9.9.9")  # deploy/ 밖 태그는 보지 않는다
    tags, warnings = ops_status.read_tags(repo)
    assert (tags["web"]["version"], tags["web"]["commit"]) == ("0.1.1", c1)
    assert (tags["ios"]["version"], tags["ios"]["commit"]) == ("0.2.0", head(repo))
    assert (tags["android"]["version"], tags["android"]["commit"]) == ("0.2.0", head(repo))
    assert sorted(warnings) == [
        "lightweight 배포 태그 무시: deploy/ios/v0.3.0(git tag -a로 다시 달 것)",
        "형식이 아닌 배포 태그 무시: deploy/web/latest(deploy/<web|ios|android>/vX.Y.Z)",
    ]


def test_git_failure_is_a_warning_not_error(tmp_path):
    tags, warnings = ops_status.read_tags(tmp_path / "missing")
    assert tags == {} and warnings and warnings[0].startswith("git 태그 조회 실패")


def write_manifest(root, folder, **over):
    d = root / folder
    d.mkdir(parents=True, exist_ok=True)
    m = {"channel": folder, "kb_version": "0.1.0", "kb_sha256": SHA_A,
         "feature_product_match": False, "source_commit": "c" * 40,
         "bundle_sha256": SHA_B, **over}  # fmt: skip
    (d / "build-manifest.json").write_text(json.dumps(m), encoding="utf-8")


def test_build_manifest_and_checks(tmp_path):
    for ch in ops_status.CHANNELS:
        write_manifest(tmp_path, ch)
    builds = {ch: ops_status.read_build(ch, tmp_path) for ch in ops_status.CHANNELS}
    assert builds["web"]["mode"] == "release" and ops_status.bundles_consistent(builds) is True
    write_manifest(tmp_path, "android", bundle_sha256="d" * 64)
    builds["android"] = ops_status.read_build("android", tmp_path)
    assert ops_status.bundles_consistent(builds) is False
    write_manifest(tmp_path, "ios", channel="web")  # 다른 채널 폴더의 manifest
    assert "channel 불일치" in ops_status.read_build("ios", tmp_path)["error"]
    assert ops_status.read_build("web", tmp_path / "none") is None

    pub = {"version": "0.1.0", "commit": "c" * 40}
    assert ops_status.channel_checks("web", pub, builds["web"]) == []
    assert ops_status.channel_checks("web", {**pub, "version": "0.0.9"}, builds["web"]) == [
        "빌드 0.1.0 ≠ 공개 0.0.9(미배포 빌드)"
    ]
    assert ops_status.channel_checks("web", {**pub, "commit": "e" * 40}, builds["web"]) == [
        "빌드 커밋 ≠ 태그 커밋(같은 버전 다른 소스)"
    ]
    dev = {**builds["web"], "source_commit": None, "mode": "dev"}
    assert ops_status.channel_checks("web", None, dev) == [
        "공개 태그 없음(아직 배포 기록 없음)", "마지막 빌드는 dev(예제 KB·검사 생략)",
    ]  # fmt: skip


def test_no_deploy_action_routes():
    paths = create_app().openapi()["paths"]
    ops = {(p, m) for p, v in paths.items() if p.startswith("/ops") for m in v}
    assert ops == {("/ops/status", "get"), ("/ops/store/{channel}", "get"),
                   ("/ops/store/{channel}", "post")}  # fmt: skip


@pytest.fixture
def api(db_url, alembic_cfg, tmp_path, monkeypatch):
    command.upgrade(alembic_cfg, "head")
    for ch in ops_status.CHANNELS:
        write_manifest(tmp_path, ch)
    monkeypatch.setenv("PROBIOFIT_CHANNELS_DIR", str(tmp_path))
    monkeypatch.setattr(ops_status, "read_tags", lambda: ({"web": {
        "tag": "deploy/web/v0.1.0", "version": "0.1.0", "commit": "c" * 40,
        "tagged_at": "2026-12-01T00:00:00+00:00"}}, []))  # fmt: skip
    eng = sa.create_engine(db_url)
    yield TestClient(create_app(eng), base_url="http://localhost"), eng
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE store_review, ingest_run"))
    eng.dispose()


def add_run(eng, source, status, started, finished):
    with eng.begin() as c:
        c.execute(sa.text(
            "INSERT INTO ingest_run (source_id, mode, status, started_at, finished_at, next_start) "
            "VALUES (:s, 'full', :st, :a, :b, CASE WHEN :st = 'partial' THEN 1 END)"
        ), {"s": source, "st": status, "a": started, "b": finished})  # fmt: skip


def test_status_shows_three_channels_store_and_ingest(api):
    client, eng = api
    sources = [
        r[0] for r in eng.connect().execute(sa.text("SELECT source_id FROM source_registry"))
    ]
    src = sources[0]
    add_run(eng, src, "completed", "2026-12-01T00:00Z", "2026-12-01T01:00Z")
    add_run(eng, src, "failed", "2026-12-02T00:00Z", "2026-12-02T00:10Z")
    r = client.post(
        "/ops/store/ios", json={"app_version": "0.1.0", "status": "in_review", "actor": "r1"}
    )
    assert r.status_code == 201, r.text
    client.post("/ops/store/ios", json={"app_version": "0.1.0", "status": "approved", "actor": "r1",
                                        "note": "심사 통과"})  # fmt: skip

    body = client.get("/ops/status").json()
    by = {c["channel"]: c for c in body["channels"]}
    assert list(by) == ["web", "ios", "android"]
    assert by["web"]["public"]["version"] == "0.1.0" and by["web"]["checks"] == []
    assert by["web"]["store"] is None and by["android"]["store"] is None
    assert (by["ios"]["store"]["status"], by["ios"]["store"]["note"]) == ("approved", "심사 통과")
    assert by["ios"]["checks"] == ["공개 태그 없음(아직 배포 기록 없음)"]
    assert all(c["build"]["kb_version"] == "0.1.0" for c in body["channels"])
    assert body["bundles_consistent"] is True
    [ing] = [i for i in body["ingests"] if i["source_id"] == src]
    last = datetime.fromisoformat(ing["last_success_at"])
    assert last == datetime(2026, 12, 1, 1, tzinfo=UTC) and ing["last_status"] == "failed"
    assert [h["status"] for h in client.get("/ops/store/ios").json()] == ["approved", "in_review"]


@pytest.mark.parametrize("path,body", [
    ("/ops/store/web", {"app_version": "0.1.0", "status": "approved", "actor": "r1"}),
    ("/ops/store/ios", {"app_version": "v0.1", "status": "approved", "actor": "r1"}),
    ("/ops/store/ios", {"app_version": "0.1.0", "status": "live", "actor": "r1"}),
    ("/ops/store/ios", {"app_version": "0.1.0", "status": "approved", "actor": "  "}),
])  # fmt: skip
def test_store_input_rejected(api, path, body):
    client, _ = api
    assert client.post(path, json=body).status_code == 422


def test_store_review_db_constraints(head_conn, rejects):
    sql = ("INSERT INTO store_review (channel, app_version, status, actor) "
           "VALUES ('web', '0.1.0', 'approved', 'r1')")  # fmt: skip
    assert "channel" in rejects(head_conn, sql)


def test_blank_note_stored_as_null(api):
    client, _ = api
    r = client.post("/ops/store/android", json={"app_version": "0.1.0", "status": "in_review",
                                                "actor": "r1", "note": "   "})  # fmt: skip
    assert r.status_code == 201 and r.json()["note"] is None
