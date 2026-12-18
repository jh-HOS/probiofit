"""status.json 스키마(E4): 끄기 전용, 켜기 키 거절, 발행본 검증."""

from pathlib import Path

import pytest
from probiofit_backend.status_validate import PUBLISHED, REPO_ROOT, errors, main, validate_file

EXAMPLES = REPO_ROOT / "kb" / "examples" / "status"
OK = {"schema_version": "0", "halted": False, "product_match_disabled": False, "notice": None}


def test_published_status_is_valid():
    """web/public/status.json(정적 호스팅 발행본)은 늘 스키마를 통과해야 한다."""
    assert validate_file(PUBLISHED) == []


@pytest.mark.parametrize("path", sorted((EXAMPLES / "valid").glob("*.json")), ids=lambda p: p.name)
def test_valid_examples(path: Path):
    assert validate_file(path) == []


INVALID = sorted((EXAMPLES / "invalid").glob("*.json"))


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.name)
def test_invalid_examples(path: Path):
    assert validate_file(path) != []


@pytest.mark.parametrize(
    "key", ["product_match_enabled", "feature_product_match", "enable", "resume_at", "kb_version"]
)
def test_any_extra_key_is_rejected(key):
    """켜기는 물론 어떤 새 능력도 상태 파일로 추가할 수 없다."""
    assert any("Additional properties" in e for e in errors({**OK, key: True}))


def test_halt_can_be_lifted():
    """halted false는 빌드 상태로 복귀일 뿐 켜기가 아니므로 허용한다."""
    assert errors({**OK, "halted": False}) == []


def test_notice_length_limit():
    assert errors({**OK, "notice": "가" * 200}) == []
    assert errors({**OK, "notice": "가" * 201}) != []


def test_cli_exit_codes(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    assert main([str(PUBLISHED)]) == 0
    assert main([str(PUBLISHED), str(bad)]) == 1
    assert "FAIL" in capsys.readouterr().out
