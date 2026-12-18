"""status.json 검증(E4, PRD NFR-9·부록 C.3): JSON Schema(kb/schema/status.schema.json).

끄기 전용은 스키마가 강제한다: 허용 키는 halted·product_match_disabled·notice뿐이고 켜는 키는 없다.
두 필드를 false로 되돌리는 것은 빌드 상태로의 복귀라 허용한다(사용자 결정 12-10, 전이 금지 아님).
발행 경로: web/public/status.json을 승인된 PR로만 바꾼다(승인 검사는 E3).
CI는 pytest로 이 파일을 검증한다.

사용: uv run python -m probiofit_backend.status_validate <status.json> [...]
종료 코드 0 = 모두 통과, 1 = 하나 이상 실패.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = REPO_ROOT / "kb" / "schema" / "status.schema.json"
PUBLISHED = REPO_ROOT / "web" / "public" / "status.json"


def validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def errors(status: Any) -> list[str]:
    found = sorted(validator().iter_errors(status), key=lambda e: list(e.absolute_path))
    return [f"schema {e.json_path}: {e.message}" for e in found]


def validate_file(path: Path) -> list[str]:
    try:
        status = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"read: {exc}"]
    return errors(status)


def main(argv: list[str] | None = None) -> int:
    paths = [Path(p) for p in (sys.argv[1:] if argv is None else argv)]
    if not paths:
        print(__doc__)
        return 1
    failed = False
    for path in paths:
        errs = validate_file(path)
        print(f"{'FAIL' if errs else 'OK  '} {path}")
        for e in errs:
            print(f"  - {e}")
        failed = failed or bool(errs)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
