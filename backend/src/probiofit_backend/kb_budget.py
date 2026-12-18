"""KB 크기 예산 검사(E7, NFR-5, PRD §7.1).

플래그 OFF·ON 모두 gzip ≤ 150KB, 80레코드 외삽 ≤ 예산의 80%.

사용: uv run python -m probiofit_backend.kb_budget <kb.json> [...]
종료 코드 0 = 모두 통과, 1 = 예산 초과·외삽 초과·읽기 실패.

- OFF: 제품 키를 뺀 KB.
- ON: 제품·연결을 MAX_PRODUCTS(수작업 상한 30)개까지 채운 KB.
  부족분은 길이를 크게 잡은 합성 데이터(예산 확인용)다.
- 외삽: 레코드(strains)에 비례해 늘어나는 구간(균주·승인)을
  TARGET_RECORDS(상한 80)로 선형 확대한다. 표본이 작을수록 압축이 덜 돼
  과대 추정이므로 보수적이다. 외삽값이 80%를 넘으면 카드 텍스트 필드 길이
  상한을 먼저 정한다(§7.1).
"""

from __future__ import annotations

import gzip
import json
import random
import sys
from pathlib import Path
from typing import Any

from probiofit_backend.kb_validate import GZIP_BUDGET_BYTES

TARGET_RECORDS = 80  # §7.1 레코드 상한(v1: 균주 레코드 수 기준)
MAX_PRODUCTS = 30  # §7.1 수작업 제품 상한 (C003 표시분은 표시 가능 연결만 들어간다)
EXTRAPOLATION_LIMIT = 0.8  # 외삽값이 예산의 80%를 넘으면 필드 길이 상한부터 정한다
RECORD_KEYS = ("strains", "approvals")
PRODUCT_KEYS = ("products", "product_strain_links")


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def gzip_size(obj: Any) -> int:
    return len(gzip.compress(_canon(obj), mtime=0))


def off_form(kb: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in kb.items() if k not in PRODUCT_KEYS}
    out["feature_product_match"] = False
    return out


def on_form(kb: dict[str, Any], n: int = MAX_PRODUCTS) -> dict[str, Any]:
    """제품 n개와 연결 n개가 든 ON KB. 이미 제품이 있으면 부족한 만큼만 합성으로 채운다."""
    rng = random.Random(0)  # 같은 입력 → 같은 크기

    def word(k: int) -> str:
        return "".join(chr(rng.randrange(0xAC00, 0xD7A4)) for _ in range(k))

    out = dict(kb)
    out["feature_product_match"] = True
    products = list(kb.get("products", []))
    links = list(kb.get("product_strain_links", []))
    strain = kb["strains"][0]["id"] if kb.get("strains") else "x"
    while len(products) < n:
        no = f"2026{len(products):09d}"
        products.append(
            {
                "report_no": no,
                "name": word(60),
                "company": word(40),
                "chng_dt": "2026-11-01",
                "strain_id_token_present": True,
            }
        )
        links.append(
            {
                "product_id": no,
                "strain_id": strain,
                "match_level": "L1",
                "publishable": True,
                "source": "C003_token",
                "status": "approved",
                "matched_source_string": word(80),
            }
        )
    out["products"], out["product_strain_links"] = products, links
    return out


def project(kb: dict[str, Any], records: int = TARGET_RECORDS) -> int:
    """레코드 비례 구간을 records개 기준으로 선형 확대한 gzip 바이트 추정."""
    n = max(len(kb.get("strains", [])), 1)
    scaled = {k: kb[k] for k in RECORD_KEYS if k in kb}
    fixed = {k: v for k, v in kb.items() if k not in scaled}
    return round(gzip_size(fixed) + gzip_size(scaled) * records / n)


def check(kb: dict[str, Any]) -> tuple[list[str], dict[str, int]]:
    off, on = off_form(kb), on_form(kb)
    sizes = {
        "off": gzip_size(off),
        "on": gzip_size(on),
        "off_projected": project(off),
        "on_projected": project(on),
    }
    errs = []
    for name in ("off", "on"):
        if sizes[name] > GZIP_BUDGET_BYTES:
            errs.append(f"{name}: gzip {sizes[name]} > 예산 {GZIP_BUDGET_BYTES} (NFR-5)")
        limit = int(GZIP_BUDGET_BYTES * EXTRAPOLATION_LIMIT)
        if sizes[f"{name}_projected"] > limit:
            errs.append(
                f"{name}: {TARGET_RECORDS}레코드 외삽 {sizes[f'{name}_projected']}"
                f" > 예산의 80% {limit} (카드 텍스트 필드 길이 상한을 먼저 정한다, §7.1)"
            )
    return errs, sizes


def main(argv: list[str] | None = None) -> int:
    paths = [Path(p) for p in (sys.argv[1:] if argv is None else argv)]
    if not paths:
        print(__doc__)
        return 1
    failed = False
    for path in paths:
        try:
            kb = json.loads(path.read_text(encoding="utf-8"))
            errs, s = check(kb)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errs, s = [f"읽기·검사 실패: {exc}"], {}
        print(f"{'FAIL' if errs else 'OK  '} {path} {s}")
        for e in errs:
            print(f"  - {e}")
        failed = failed or bool(errs)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
