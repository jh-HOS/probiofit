"""대시보드 E2E(D9, 부록 C.3): 초안 → 검수 → 발행 요청 흐름 1개.

임시 DB(head) + 실제 내부 API(uvicorn, 관리자 빌드 /admin 서빙) 위에서 headless Chrome이
admin/scripts/e2e-flow.mjs로 화면을 조작한다. 화면이 만든 변경 묶음이 발행 잡(E1) 입력 검사를
통과하고, 기준 KB에 적용해도 발행 검증을 통과하는지까지 본다.

필요: PROBIOFIT_TEST_ADMIN_URL(없으면 skip, conftest), node, Chrome,
admin/out(npm run build -w admin).
CI(env CI)에서는 node·빌드가 없으면 skip이 아니라 실패한다(조용히 빠지지 않게).
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import sqlalchemy as sa
import uvicorn
from alembic import command
from probiofit_backend.api import ADMIN_DIR, create_app
from probiofit_backend.kb_validate import validate_bytes
from probiofit_backend.publish_filter import load_registry
from probiofit_backend.publish_job import PublishJobError, check_changes, run
from probiofit_backend.review import DEFAULT_KB, apply_drafts

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "admin" / "scripts" / "e2e-flow.mjs"
STRAIN = "lrh-gg"  # 예제 KB(minimal.kb.json)의 균주와 같은 id


def _require(ok: bool, why: str) -> None:
    if not ok:
        if os.environ.get("CI"):
            pytest.fail(f"CI에서 E2E 전제 조건 없음: {why}")
        pytest.skip(why)


def _chrome() -> bool:
    """web/scripts/chrome.mjs와 같은 경로 규칙."""
    path = os.environ.get("CHROME_PATH") or {
        "win32": "C:/Program Files/Google/Chrome/Application/chrome.exe",
        "darwin": "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    }.get(sys.platform, "google-chrome")
    return Path(path).is_file() or shutil.which(path) is not None


@pytest.fixture
def api(db_url, alembic_cfg):
    _require(shutil.which("node") is not None, "node 없음")
    _require(_chrome(), "Chrome 없음(env CHROME_PATH)")
    _require((ADMIN_DIR / "index.html").is_file(), "admin/out 없음(npm run build -w admin)")
    command.upgrade(alembic_cfg, "head")
    eng = sa.create_engine(db_url)
    kb = json.loads(DEFAULT_KB.read_text(encoding="utf-8"))
    s = next(x for x in kb["strains"] if x["id"] == STRAIN)
    with eng.begin() as c:
        c.execute(
            sa.text(
                "INSERT INTO strain (id, genus, species, strain_designation, "
                "culture_collection_tokens, former_names, display_name) "
                "VALUES (:id, :g, :sp, :d, :cc, :fn, :dn)"
            ),
            {
                "id": s["id"],
                "g": s["genus"],
                "sp": s["species"],
                "d": s.get("strain_designation"),
                "cc": s.get("culture_collection_tokens", []),
                "fn": s.get("former_names", []),
                "dn": s["display_name"],
            },  # fmt: skip
        )
    server = uvicorn.Server(  # port=0: OS가 고른 포트를 시작 후 읽는다(빈 포트 경합 없음)
        uvicorn.Config(create_app(eng), host="127.0.0.1", port=0, log_level="warning")
    )
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    assert server.started, "API 시작 실패"
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    th.join(10)
    with eng.begin() as c:
        c.execute(sa.text("TRUNCATE draft_event, draft, strain CASCADE"))
    eng.dispose()


def test_draft_review_publish_request_flow(api):
    p = subprocess.run(  # noqa: S603 - 고정 스크립트, 셸 없음
        [shutil.which("node") or "node", str(SCRIPT), api, STRAIN],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,  # 스크립트 자체 제한(150초)보다 길게 = Chrome은 스크립트가 닫는다
        check=False,
    )
    assert p.returncode == 0, p.stderr[-3000:]
    out = json.loads(p.stdout.strip().splitlines()[-1])
    draft_id = out["draft_id"]

    # 서버 기록: 작성자가 만들고 승인 요청, 다른 사람이 검수 완료
    with urllib.request.urlopen(f"{api}/drafts/{draft_id}") as r:  # noqa: S310 - 루프백 고정
        d = json.load(r)
    assert (d["status"], d["author"], d["reviewer"]) == ("reviewed", "e2e-author", "e2e-reviewer")
    trail = [(e["kind"], e["to_status"], e["actor"]) for e in d["events"]]
    assert trail == [
        ("create", "draft", "e2e-author"),
        ("edit", "draft", "e2e-author"),
        ("transition", "in_review", "e2e-author"),
        ("transition", "reviewed", "e2e-reviewer"),
    ]
    assert d["payload"]["display_name"] == "E2E 표시명"

    # 발행 요청: PR 안내의 변경 묶음 = 발행 잡 입력. 형식 검사와 기준 KB 적용·발행 검증 통과
    assert out["changes_path"] == f"kb/changes/drafts-{draft_id}.json"
    changes = out["changes"]
    assert check_changes(changes) == []
    assert [(c["draft_id"], c["section"], c["entity_key"]) for c in changes] == [
        (draft_id, "strains", STRAIN)
    ]
    base = json.loads(DEFAULT_KB.read_text(encoding="utf-8"))
    drafts = [{"id": c["draft_id"], "status": "reviewed", **c} for c in changes]
    kb, diff = apply_drafts(base, drafts)
    assert [x["kind"] for x in diff] == ["changed"]
    assert validate_bytes(json.dumps(kb, ensure_ascii=False).encode()) == []


@pytest.mark.parametrize(
    "setting_id", ["HS-1", "diagnoses", "sex", "empty.no_qualified", "card.detail"]
)
def test_display_review_publish(api, setting_id, head_conn):
    p = subprocess.run(  # noqa: S603
        [shutil.which("node") or "node", str(SCRIPT), api, STRAIN, setting_id],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )
    assert p.returncode == 0, p.stderr[-3000:]
    changes = json.loads(p.stdout)["changes"]
    assert len(changes) == 1
    base = json.loads(DEFAULT_KB.read_text(encoding="utf-8"))
    registry = load_registry(head_conn)
    registry["S5"]["fallback_mode"] = "names_ids_links"
    options = dict(
        kb_version="0.2.0",
        published_at=base["published_at"],
        product_match=False,
        registry=registry,
    )
    if setting_id == "HS-1":
        assert changes[0]["payload"]["text"] == ""
        with pytest.raises(PublishJobError, match="warnings.*text"):
            run(base, changes, **options)
    else:
        data, _ = run(base, changes, **options)
        assert json.loads(data)["display"] == [changes[0]["payload"]]
        assert changes[0]["payload"]["id"] == setting_id
        if setting_id == "diagnoses":
            assert changes[0]["payload"] == {"id": "diagnoses", "order": 1}
        else:
            assert changes[0]["payload"]["text"] == "수정한 표시 문구"
