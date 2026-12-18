"""발행 잡(E1): 같은 입력 → 같은 바이트, sha256 일치, 변경 묶음·플래그·권한 거절."""

import copy
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from probiofit_backend.copy_lint import sha256_text
from probiofit_backend.publish_job import (
    PublishJobError,
    build_kb,
    canonical_bytes,
    check_changes,
    run,
)

ROOT = Path(__file__).resolve().parents[2]
BASE = json.loads((ROOT / "kb/examples/valid/minimal.kb.json").read_text(encoding="utf-8"))
PRODUCTS = json.loads(
    (Path(__file__).parent / "fixtures" / "publish_filter_kb.json").read_text(encoding="utf-8")
)
REGISTRY = {
    f"S{i}": {"redistribute_allowed": r, "fallback_mode": m}
    for i, (r, m) in enumerate(
        [
            ("unverified", "ids_links_only"),
            ("denied", "reading_list_only"),
            ("unverified", "names_ids_links"),
            ("unverified", "ids_links_only"),
            ("unverified", "names_ids_links"),  # L-S5 '메타데이터·링크만' 가정
        ]
        + [("unverified", "exclude")] * 5,
        start=1,
    )
}
KW = {
    "kb_version": "0.2.0",
    "published_at": "2026-12-10T09:00:00+09:00",
    "product_match": False,
    "registry": REGISTRY,
}


def change(draft_id=1, **over):
    strain = {**BASE["strains"][0], "display_name": "LGG(수정)"}
    ch = {
        "draft_id": draft_id,
        "section": "strains",
        "entity_key": strain["id"],
        "action": "upsert",
        "payload": strain,
        "author": "r3",
        "reviewer": "r2",
    }
    return {**ch, **over}


def test_same_input_same_bytes_and_hash():
    a, ha = run(BASE, [change()], **KW)
    b, hb = run(copy.deepcopy(BASE), [change()], **KW)
    assert a == b and ha == hb == hashlib.sha256(a).hexdigest()
    # 키 삽입 순서가 달라도 같은 바이트
    shuffled = {k: BASE[k] for k in reversed(list(BASE))}
    assert run(shuffled, [change()], **KW)[0] == a


def test_canonical_format():
    data, _ = run(BASE, [], **KW)
    text = data.decode("utf-8")
    assert text.startswith('{\n  "approvals": [') and text.endswith("}\n")
    assert "\r" not in text and not text.endswith("\n\n")
    assert "프로바이오틱스" in text and "\\u" not in text  # 비ASCII 그대로(\\u 이스케이프 없음)
    assert data == canonical_bytes(json.loads(text))  # 다시 직렬화해도 같은 바이트


@pytest.mark.skipif(shutil.which("node") is None, reason="node 없음")
def test_hash_matches_node_like_prepare_kb(tmp_path):
    """웹 prepare-kb처럼 파일 바이트를 node crypto로 해시해도 같다(AR-S2 ②)."""
    data, digest = run(BASE, [change()], **KW)
    path = tmp_path / "kb.json"
    path.write_bytes(data)
    js = (
        "const c=require('node:crypto'),f=require('node:fs');"
        "process.stdout.write(c.createHash('sha256').update(f.readFileSync(process.argv[1]))"
        ".digest('hex'))"
    )
    out = subprocess.run(["node", "-e", js, str(path)], capture_output=True, text=True, check=True)
    assert out.stdout == digest


def test_changes_applied_and_meta_set():
    kb = build_kb(BASE, [change()], **KW)
    assert kb["strains"][0]["display_name"] == "LGG(수정)"
    assert (kb["kb_version"], kb["published_at"]) == ("0.2.0", KW["published_at"])
    assert BASE["strains"][0]["display_name"] != "LGG(수정)"  # 입력은 그대로


@pytest.mark.parametrize(
    ("bad", "msg"),
    [
        (change(reviewer=None), "대시보드 검수자 없음"),
        (change(reviewer="r3"), "작성자와 검수자가 같음"),
        (change(section="secrets"), "알 수 없는 section"),
        (change(action="delete"), "delete에는 null"),
        (change(draft_id="1"), "draft_id가 정수가 아님"),
        ({**change(), "extra": 1}, "키가"),
        (change(author=None), "작성자 없음"),
        (change(author="r2", reviewer=" R2 "), "작성자와 검수자가 같음"),
        (change(section=["strains"]), "문자열"),
        (change(entity_key=["lrh-gg"]), "문자열"),
    ],
)
def test_bad_change_rejected(bad, msg):
    errs = check_changes([bad])
    assert any(msg in e for e in errs), errs
    with pytest.raises(PublishJobError):
        build_kb(BASE, [bad], **KW)


def test_duplicate_draft_and_key_mismatch_rejected():
    assert check_changes([change(), change()]) == ["draft_id 1 중복"]
    with pytest.raises(PublishJobError, match="payload 키"):
        build_kb(BASE, [change(entity_key="other")], **KW)


@pytest.mark.parametrize("version", ["0.1.0", "0.0.9", "x.y.z", "0.2.0\n", "0.2", 2])
def test_kb_version_must_increase(version):
    with pytest.raises(PublishJobError, match="kb_version"):
        build_kb(BASE, [], **{**KW, "kb_version": version})


def test_flag_off_strips_products_flag_on_filters_them():
    off = build_kb(PRODUCTS, [], **KW)
    assert "products" not in off and "product_strain_links" not in off
    assert off["feature_product_match"] is False
    on = build_kb(PRODUCTS, [], **{**KW, "product_match": True})
    assert len(on["products"]) == 2
    assert "raw_material_text" not in json.dumps(on, ensure_ascii=False)  # S3 names_ids_links
    with pytest.raises(PublishJobError, match="플래그 ON인데 products"):
        build_kb(BASE, [], **{**KW, "product_match": True})
    # OFF 발행에서 제품 초안을 조용히 버리지 않는다
    product = {**PRODUCTS["products"][0], "name": "바뀐 이름"}
    draft = change(section="products", entity_key=product["report_no"], payload=product)
    with pytest.raises(PublishJobError, match="플래그 OFF에서 제품 초안"):
        build_kb(PRODUCTS, [draft], **KW)
    assert (
        build_kb(PRODUCTS, [draft], **{**KW, "product_match": True})["products"][0]["name"]
        == "바뀐 이름"
    )


def _pubmed_cited_base():
    base = copy.deepcopy(BASE)
    base["warnings"][0]["citation"]["type"] = "pubmed"  # 인용 소스 S5
    return base


def test_permission_violation_blocks_publish():
    registry = {
        **REGISTRY,
        "S5": {"redistribute_allowed": "unverified", "fallback_mode": "exclude"},
    }
    with pytest.raises(PublishJobError, match="인용 소스 S5가 exclude"):
        run(_pubmed_cited_base(), [], **{**KW, "registry": registry})


def test_cli_with_db_registry(head_conn, db_url, alembic_cfg, tmp_path, monkeypatch, capsys):
    """S5를 인용한 경고는 DB 등록부(S5 exclude)에서 거절, L-S5가 정해지면(임시 DB만 변경) 발행."""
    import sqlalchemy as sa
    from alembic import command
    from probiofit_backend.publish_filter import load_registry
    from probiofit_backend.publish_job import main

    command.upgrade(alembic_cfg, "head")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.delenv("FEATURE_PRODUCT_MATCH", raising=False)
    changes = tmp_path / "drafts-1.json"
    changes.write_text(json.dumps([change()], ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "kb.json"
    base = tmp_path / "base.json"
    base.write_text(json.dumps(_pubmed_cited_base(), ensure_ascii=False), encoding="utf-8")
    args = f"--base {base} --changes {changes} --kb-version 0.2.0 --out {out}".split()
    args += ["--published-at", KW["published_at"]]
    assert main(args) == 1
    assert "인용 소스 S5가 exclude" in capsys.readouterr().err and not out.exists()

    eng = sa.create_engine(db_url)
    with eng.begin() as c:
        c.execute(
            sa.text(
                "UPDATE source_registry SET fallback_mode = 'names_ids_links' "
                "WHERE source_id = 'S5'"
            )
        )
        registry = load_registry(c)
    eng.dispose()
    assert main(args) == 0
    data, digest = run(_pubmed_cited_base(), [change()], **{**KW, "registry": registry})
    assert out.read_bytes() == data
    assert capsys.readouterr().out.startswith(f"sha256 {digest}")


@pytest.mark.parametrize("content", [None, b"{broken", "\ufeff[]".encode(), b"{}"])
def test_cli_bad_input_exits_1_without_traceback(tmp_path, capsys, content):
    from probiofit_backend.publish_job import main

    base = tmp_path / "base.json"
    changes = tmp_path / "changes.json"
    base.write_bytes(json.dumps(BASE).encode())
    if content is not None:
        changes.write_bytes(content)  # None이면 파일 없음
    argv = ["--base", str(base), "--changes", str(changes), "--kb-version", "0.2.0"]
    argv += ["--published-at", KW["published_at"], "--out", str(tmp_path / "out.json")]
    assert main(argv) == 1
    assert "FAIL 입력·DB 읽기" in capsys.readouterr().err


@pytest.mark.parametrize("base", [[], {**BASE, "strains": {}}, {**BASE, "strains": [1]}])
def test_malformed_base_rejected(base):
    with pytest.raises(PublishJobError, match="기준 KB"):
        build_kb(base, [change()], **KW)


def test_publish_job_rejects_banned_copy():
    base = copy.deepcopy(BASE)
    text = "이 균주는 장염 치료에 쓰입니다."
    base["warnings"][0]["text"] = text
    with pytest.raises(PublishJobError, match=r"금칙어 warnings\[\]\.text: diagnosis"):
        build_kb(base, [], **KW, allowlist=set())
    allow = {("warnings[].text", sha256_text(text))}
    assert build_kb(base, [], **KW, allowlist=allow)["warnings"][0]["text"] == text


def test_publish_job_rejects_product_name_with_domain():
    base = copy.deepcopy(PRODUCTS)
    base["products"][0]["name"] = "혈당케어 프로바이오틱스"
    with pytest.raises(PublishJobError, match=r"products\[\]\.name: position"):
        build_kb(base, [], **{**KW, "product_match": True}, allowlist=set())
    # 플래그 OFF면 제품 키가 빠지므로 배포 문자열이 아님
    assert "products" not in build_kb(base, [], **KW, allowlist=set())


@pytest.mark.parametrize("rule", ["SW-2", "SW-3", "SW-4"])
def test_fixed_warning_text(rule):
    w = next(w for w in BASE["warnings"] if w["rule_id"] == rule)
    with pytest.raises(PublishJobError, match=rule):
        run(
            BASE,
            [change(section="warnings", entity_key=w["id"], payload={**w, "text": "경고"})],
            **KW,
        )


@pytest.mark.parametrize("rule", ["AG", "HS-1", "HS-2", "HS-3", "HS-4", "HS-5"])
def test_required_warning_removed(rule):
    w = next(w for w in BASE["warnings"] if w["rule_id"] == rule)
    with pytest.raises(PublishJobError, match=rule):
        run(
            BASE,
            [change(section="warnings", entity_key=w["id"], action="delete", payload=None)],
            **KW,
        )


@pytest.mark.parametrize(
    "over", [{"text": " \u200b "}, {"citation": {"type": []}}, {"citation": None}]
)
def test_warning_requires_visible_copy_and_citation(over):
    w = BASE["warnings"][0]
    with pytest.raises(PublishJobError, match="warnings"):
        run(BASE, [change(section="warnings", entity_key=w["id"], payload={**w, **over})], **KW)


@pytest.mark.parametrize(
    "display",
    [
        [{"id": "answer.yes", "text": "아니오", "order": 10}],  # 예·아니오 고정
        [{"id": "pregnancy.pregnant", "text": "해당 없음", "order": 10}],  # 선택지 바꿔치기
        [{"id": "safety.central_line", "text": "면역저하 상태", "order": 20}],
        [{"id": "sex.female", "text": "같은 문구"}, {"id": "sex.male", "text": "같은 문구"}],
    ],
)
def test_display_rejects_misleading_labels(display):
    with pytest.raises(PublishJobError, match="display"):
        run({**BASE, "display": display}, [], **KW)


def test_display_partial_row_and_swap_free_edit():
    run(
        {**BASE, "display": [{"id": "sex", "text": "성별(선택)"}, {"id": "answer.no", "order": 5}]},
        [],
        **KW,
    )
