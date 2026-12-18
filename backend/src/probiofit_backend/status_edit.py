"""상태 파일 편집 API(SESSION_PLAN D7, PRD 부록 C.2 채널·기능 플래그·C.3, NFR-9). localhost 전용.

빌드 없이 바뀌는 것은 status.json의 결과 중지(halted)·제품 매칭 끄기(product_match_disabled)·공지
(notice)뿐이다(부록 C.2 iteration 5f). 끄기 전용이라 무엇을 켜는 항목은 없고, 그런 키를 넣으면
"켜기 시도"로 거절한다. false로 되돌리는 것은 빌드 상태로 복귀라 허용한다(E4 사용자 결정 12-10).

이 API는 파일을 쓰지 않는다. 검사를 통과한 내용과 바뀐 항목만 돌려주고, 실제 변경은 그 내용을
`web/public/status.json`에 커밋한 PR이 승인·머지될 때만 된다(REVIEWERS.yml publish_config, E3).
검사는 E4의 status_validate(JSON Schema)를 그대로 쓴다. 제품 매칭 빌드 플래그 같은 나머지 설정은
다음 빌드에 반영되므로 여기서는 마지막 빌드 기록을 읽기만 한다.
"""

import json
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException

from probiofit_backend import status_validate
from probiofit_backend.ops_status import CHANNELS, channels_dir, read_build

FIELDS = ("schema_version", "halted", "product_match_disabled", "notice")  # 파일의 키 순서
EDITABLE = ("halted", "product_match_disabled", "notice")
PUBLISHED_REL = "web/public/status.json"

router = APIRouter(prefix="/status-file", tags=["status-file"])


def canonical(status: dict[str, Any]) -> str:
    """커밋할 파일 내용. 키 순서·들여쓰기를 고정해 PR diff가 바뀐 줄만 보이게 한다."""
    return json.dumps({k: status[k] for k in FIELDS}, ensure_ascii=False, indent=2) + "\n"


def enable_attempts(status: dict[str, Any]) -> list[str]:
    """상태 파일에 없는 키 = 무엇을 켜거나 새 능력을 더하려는 시도(끄기 전용)."""
    return [
        f"켜기 시도 차단: '{k}'는 상태 파일 항목이 아닙니다(끄기 전용: {', '.join(EDITABLE)})"
        for k in status
        if k not in FIELDS
    ]


def notice_errors(status: dict[str, Any]) -> list[str]:
    """공지는 앞뒤 공백 없이(폼은 trim한다. JSON 직접 편집도 같은 결과가 되게)."""
    n = status.get("notice")
    return (
        ["notice: 앞뒤 공백 없이 쓰고, 없으면 null"]
        if isinstance(n, str) and n != n.strip()
        else []
    )


def changes(current: dict[str, Any] | None, proposed: dict[str, Any]) -> list[dict[str, Any]]:
    cur = current or {}
    return [
        {"field": k, "from": cur.get(k), "to": proposed[k]}
        for k in EDITABLE
        if current is None or cur.get(k) != proposed[k]
    ]


def read_current() -> tuple[dict[str, Any] | None, list[str]]:
    errs = status_validate.validate_file(status_validate.PUBLISHED)
    if errs:
        return None, errs
    return json.loads(status_validate.PUBLISHED.read_text(encoding="utf-8")), []


@router.get("")
def current_status() -> dict[str, Any]:
    current, errs = read_current()
    root = channels_dir()
    builds = {}
    for ch in CHANNELS:
        b = read_build(ch, root)
        builds[ch] = None if b is None else {
            k: b.get(k) for k in ("feature_product_match", "kb_version", "mode", "error")
        }  # fmt: skip
    return {"path": PUBLISHED_REL, "current": current, "errors": errs, "builds": builds}


@router.post("/check")
def check_status(proposed: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    """제안한 status.json 검사. 켜기 시도·스키마 위반이면 422, 통과하면 커밋할 내용과 바뀐 항목."""
    # 모르는 키가 없을 때만 스키마 오류를 본다. 메시지 문자열로 거르지 않는다
    # (값에 같은 문구를 넣으면 우회된다).
    errs = enable_attempts(proposed) or status_validate.errors(proposed) or notice_errors(proposed)
    if errs:
        raise HTTPException(422, "; ".join(errs))
    current, current_errors = read_current()
    return {
        "path": PUBLISHED_REL,
        "content": canonical(proposed),
        "changes": changes(current, proposed),
        "current_errors": current_errors,
    }
