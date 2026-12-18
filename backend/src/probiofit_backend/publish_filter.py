"""필드별 권한 발행 필터(SESSION_PLAN B12, PRD §4 서두 상태표·§4.2 발행 잡·F-6 표시 대체안).

KB 필드마다 출처 소스와 종류를 정해 두고, 소스의 redistribute_allowed·fallback_mode로
남길 수 있는 종류만 남긴다. 발행 잡(E1)은 filter_kb → check_kb 순서로 부르고, 위반이 하나라도
있으면 발행을 멈춘다(publish). 표에 없는 구간·필드는 통과시키지 않는다(닫힌 목록).

실효 모드: confirmed → none, denied → exclude, unverified·restricted → fallback_mode.

남는 종류(ALLOWED): none = 전부, names_ids_links = raw 빼고, ids_links_only = team·id·pmid·link,
reading_list_only = team·pmid, exclude = 없음(레코드째 뺌).

종류: team(팀 큐레이션·파생값, 원천 텍스트 아님), id(신고번호·인정번호·DOI), pmid,
link(URL), name(제품명·업체명·원료명·논문 제목·학술지), date(데이터 기준일·출판 연도),
raw(원재료·인정 문구 원문, 매칭 근거 문자열). team은 레코드가 남으면 함께 남는다.

출처: products·product_strain_links는 제품 source(C003 → S3, 수작업 → 팀 큐레이션), approvals는
source(i0040 → S4, mfds_code → S1) 수작업 제품은 공개 라벨·제조사 자료를 팀이
옮긴 것이라 MANUAL_MODE(names_ids_links, 원문 복사 없음)로 고정한다. 제품이 빠지면 그 제품의
연결도 빠진다. 인정 레코드가 빠져 생기는 참조 끊김은 kb_validate가 잡아 발행이 실패한다.
경고(warnings)는 안전 문구라 조용히 빼지 않는다: 인용 소스가 exclude거나 citation 필드가
그 소스 모드에서 금지면(예: S1 ids_links_only의 제목) 위반으로 발행을 멈춘다.

사용: uv run --env-file .env python -m probiofit_backend.publish_filter <kb.json> [--out 경로]
(DB의 source_registry를 읽는다. 종료 코드 0 = 통과, 1 = 위반)
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from pathlib import Path
from typing import Any

from probiofit_backend import kb_validate

MODES = ("none", "names_ids_links", "ids_links_only", "reading_list_only", "exclude")
ALLOWED: dict[str, frozenset[str]] = {
    "none": frozenset({"team", "id", "pmid", "link", "name", "date", "raw"}),
    "names_ids_links": frozenset({"team", "id", "pmid", "link", "name", "date"}),
    "ids_links_only": frozenset({"team", "id", "pmid", "link"}),
    "reading_list_only": frozenset({"team", "pmid"}),
    "exclude": frozenset(),
}
TEAM = "team"  # 팀 큐레이션 출처(소스 등록부 밖)
MANUAL_MODE = "names_ids_links"

# 구간 → 필드 → 종류. 소스 필터 대상 구간만 적는다.
FIELDS: dict[str, dict[str, str]] = {
    "products": {
        "report_no": "id",
        "name": "name",
        "company": "name",
        "raw_material_text": "raw",
        "chng_dt": "date",
        "strain_id_token_present": "team",
    },
    "product_strain_links": {
        "product_id": "id",
        "strain_id": "team",
        "match_level": "team",
        "publishable": "team",
        "source": "team",
        "status": "team",
        "manual_source_url": "link",
        "matched_source_string": "raw",
    },
    "approvals": {
        "id": "team",
        "type": "team",
        "recognition_no": "id",
        "ingredient_name": "name",
        "function_text_raw": "raw",
        "caution_text_raw": "raw",
        "level": "team",
        "source": "team",
        "domains": "team",
        "strain_ids": "team",
    },
}
# 소스 필터 없이 그대로 두는 팀 큐레이션 구간과 최상위 메타(필드는 kb_validate 스키마가 닫음)
TEAM_SECTIONS = frozenset({"strains", "display"})
TOP_META = frozenset({"schema_version", "kb_version", "published_at", "feature_product_match"})
APPROVAL_SOURCE = {"i0040": "S4", "mfds_code": "S1"}
KNOWN_KEYS = TOP_META | TEAM_SECTIONS | FIELDS.keys() | {"warnings"}
CITATION_SOURCE = {
    "pubmed": "S5",  # 경고 인용용(문헌 구간은 v1에서 없음)
    "mfds_code": "S1",
    "i0040": "S4",
    "nih_ods": "S6",
    "team_policy": TEAM,
}
# 경고 인용 객체. 제목은 인용 소스의 이름 필드라 그 소스 모드를 따른다(어기면 발행 실패).
CITATION_FIELDS = {
    "type": "team",
    "title": "name",
    "url": "link",
    "checked_at": "team",
    "attribution": "team",
}


class PublishFilterError(Exception):
    def __init__(self, violations: list[str]) -> None:
        super().__init__("\n".join(violations))
        self.violations = violations


def effective_mode(row: dict[str, Any]) -> str:
    """source_registry 행 하나의 실효 모드(§4 서두 상태표)."""
    redistribute = row["redistribute_allowed"]
    if redistribute == "confirmed":
        return "none"
    if redistribute == "denied":
        return "exclude"
    if redistribute in ("unverified", "restricted") and row["fallback_mode"] in MODES:
        return row["fallback_mode"]
    raise ValueError(f"source_registry 값 오류: {row}")


def modes(registry: dict[str, dict[str, Any]]) -> dict[str, str]:
    out = {sid: effective_mode(row) for sid, row in registry.items()}
    out[TEAM] = "none"
    return out


PRODUCT_SOURCE = {"C003": "S3", "manual": TEAM}


def _product_sources(kb: dict[str, Any], origin: dict[str, str] | None) -> dict[str, str]:
    """report_no → 출처 소스 id. origin(DB product.source)에 없는 제품은 C003으로 본다."""
    origin = origin or {}
    return {
        p.get("report_no"): PRODUCT_SOURCE[origin.get(p.get("report_no"), "C003")]
        for p in kb.get("products", [])
    }


def _record_mode(
    section: str, rec: dict[str, Any], prod_src: dict[str, str], mode_by_src: dict[str, str]
) -> tuple[str, str]:
    """(출처 소스 id, 실효 모드). 출처를 알 수 없으면 KeyError."""
    if section == "products":
        src = prod_src[rec["report_no"]]
    elif section == "product_strain_links":
        src = prod_src[rec["product_id"]]
    elif section == "approvals":
        src = APPROVAL_SOURCE[rec["source"]]
    else:
        raise KeyError(section)
    if section in ("products", "product_strain_links") and src == TEAM:
        return src, MANUAL_MODE
    return src, mode_by_src[src]


def filter_kb(
    kb: dict[str, Any],
    registry: dict[str, dict[str, Any]],
    product_sources: dict[str, str] | None = None,
) -> dict[str, Any]:
    """권한에 맞게 필드·레코드를 뺀 새 KB. 입력은 바꾸지 않는다.

    product_sources: report_no → "C003"|"manual"(DB product.source). KB 스키마에 제품 출처가
    없어서 발행 잡이 DB에서 넘긴다. 없으면 전부 C003으로 본다(더 엄격한 쪽).
    """
    mode_by_src = modes(registry)
    prod_src = _product_sources(kb, product_sources)
    out = copy.deepcopy(kb)
    for section, fields in FIELDS.items():
        if section not in out:
            continue
        kept = []
        for i, rec in enumerate(out[section]):
            try:  # 연결은 제품과 같은 모드라 제품이 빠지면 함께 빠진다
                _, mode = _record_mode(section, rec, prod_src, mode_by_src)
            except KeyError:  # 없는 제품을 가리키는 연결 등은 조용히 버리지 않는다
                raise PublishFilterError([f"{section}[{i}]: 출처 소스를 알 수 없음"]) from None
            if mode != "exclude":
                kept.append({k: v for k, v in rec.items() if fields.get(k) in ALLOWED[mode]})
        out[section] = kept
    return out


def check_kb(
    kb: dict[str, Any],
    registry: dict[str, dict[str, Any]],
    product_sources: dict[str, str] | None = None,
) -> list[str]:
    """발행할 KB의 모든 필드가 권한 안에 있는지. 위반 목록(빈 목록 = 통과)."""
    mode_by_src = modes(registry)
    prod_src = _product_sources(kb, product_sources)
    errs = [f"{k}: 필터 표에 없는 구간" for k in kb if k not in KNOWN_KEYS]
    for section, fields in FIELDS.items():
        for i, rec in enumerate(kb.get(section, [])):
            where = f"{section}[{i}]"
            try:
                src, mode = _record_mode(section, rec, prod_src, mode_by_src)
            except KeyError:
                errs.append(f"{where}: 출처 소스를 알 수 없음")
                continue
            for k in rec:
                cls = fields.get(k)
                if cls is None:
                    errs.append(f"{where}.{k}: 필터 표에 없는 필드")
                elif cls not in ALLOWED[mode]:
                    errs.append(f"{where}.{k}: {src} {mode}에서 {cls} 필드 금지")
    for i, w in enumerate(kb.get("warnings", [])):
        citation = w.get("citation")
        kind = citation.get("type") if isinstance(citation, dict) else None
        cited = CITATION_SOURCE.get(kind) if isinstance(kind, str) else None
        if cited is None:
            errs.append(f"warnings[{i}]: 인용 출처를 알 수 없음")
        elif mode_by_src[cited] == "exclude":
            errs.append(f"warnings[{i}]: 인용 소스 {cited}가 exclude(경고는 자동으로 빼지 않음)")
        else:
            for k in w["citation"]:
                cls = CITATION_FIELDS.get(k)
                if cls not in ALLOWED[mode_by_src[cited]]:
                    errs.append(f"warnings[{i}].citation.{k}: {cited} {cls} 필드 금지")
    return errs


def publish(
    kb: dict[str, Any],
    registry: dict[str, dict[str, Any]],
    product_sources: dict[str, str] | None = None,
) -> dict[str, Any]:
    """filter_kb → check_kb → kb_validate(스키마·참조). 하나라도 실패면 PublishFilterError."""
    out = filter_kb(kb, registry, product_sources)
    errs = check_kb(out, registry, product_sources) or kb_validate.validate_bytes(
        json.dumps(out, ensure_ascii=False).encode("utf-8")
    )
    if errs:
        raise PublishFilterError(errs)
    return out


def load_registry(conn: Any) -> dict[str, dict[str, Any]]:
    import sqlalchemy as sa

    rows = conn.execute(
        sa.text("SELECT source_id, redistribute_allowed, fallback_mode FROM source_registry")
    )
    return {r.source_id: dict(r._mapping) for r in rows}


def load_product_sources(conn: Any) -> dict[str, str]:
    import sqlalchemy as sa

    rows = conn.execute(sa.text("SELECT report_no, source FROM product"))
    return {r.report_no: r.source for r in rows}


def main(argv: list[str] | None = None) -> int:
    import sqlalchemy as sa

    ap = argparse.ArgumentParser(prog="python -m probiofit_backend.publish_filter")
    ap.add_argument("kb", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    kb = json.loads(args.kb.read_text(encoding="utf-8"))
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as c:
        registry, sources = load_registry(c), load_product_sources(c)
    engine.dispose()
    try:
        out = publish(kb, registry, sources)
    except PublishFilterError as err:
        print(
            "FAIL 발행 필터·KB 검증",
            *(f"  - {v}" for v in err.violations),
            sep="\n",
            file=sys.stderr,
        )
        return 1
    text = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
