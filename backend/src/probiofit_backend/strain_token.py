"""균주 ID 토큰 정규화와 L1 정확 일치(SESSION_PLAN B7, PRD F-6 L1, §4.5 D-1, §13).

L1은 원재료 문자열에서 정규화한 균주 ID 토큰이 KB 균주 토큰과 정확히 같을 때만이다. 유사도는
쓰지 않는다(pg_trgm 후보는 B8, 사람 확인). 잘못된 L1(없는 균주 주장)이 놓친 L1보다 비싸므로,
애매하면 일치로 보지 않는다. 토큰은 두 종류다.

1. 기탁번호(culture_collection_tokens): 보존기관 접두어 + (영문 0~3자) + 번호(+ 영문 접미사).
   공백·하이픈·대소문자·"No."를 지운 키로 비교한다("ATCC15245" = "ATCC 15245", "ATCC PTA-6475"
   = "atcc pta 6475", "DSMZ 17938" = "DSM 17938"). 점은 지우지 않는다(CGMCC 1.3724 ≠ CGMCC 13724).
   번호·접미사는 끝까지 같아야 한다("ATCC 531030" ≠ "ATCC 53103", "KCTC 13068" ≠ "KCTC 13068BP").
   기관마다 번호가 고유하므로 종 문맥 없이 인정한다. 단, 같은 키가 KB 균주 둘 이상에 있으면
   KB 오류로 보고 그 키로는 L1을 만들지 않는다(conflicts). 접두어는 §4.5 D-1의 8개 + KACC, JCM,
   NRRL, CECT. B2 token_present_rate(token_rate.py)는 측정 당시 정규식을 결과와 함께 고정해
   두었으므로 이 모듈과 공유하지 않는다.
2. 균주 명칭(strain_designation, 예: GG, BB-12, BNR17): 짧은 코드는 다른 글자와 겹친다("비타민 B-3",
   "Vitamin B12", "EGG", "casei(4.31%)"). 그래서 아래를 모두 만족할 때만 인정한다.
   - KB 균주의 종소명 바로 뒤(사이에 공백·여는 괄호·"strain"·KB 아종 절만 허용). 아종 절이 있으면
     KB 아종과 같아야 한다("animalis subsp. animalis BB-12"는 BB-12(lactis)가 아님).
   - 종소명 앞에 속명(전체 또는 약어)이 있으면 KB 속이나 이전 속(former_names)과 맞아야 한다
     ("Lactococcus lactis BB-12"는 아님, "Lactobacillus rhamnosus GG"는 이전 속이라 맞음).
   - 명칭 글자 사이 구분자(공백·하이픈·대시)는 영문↔숫자 경계와 원래 구분자 자리에서만 허용한다.
     같은 숫자열 안의 점·공백은 허용하지 않는다(431 ≠ 4.31, 4 3 1).
   - 명칭 뒤에 영숫자, 구분자 + 숫자, %가 이어지지 않는다(GG-5, B-3.5x10^9, 12%).
   알려진 별칭(LGG → GG)은 DESIGNATION_ALIASES로만 푼다. 한글 종명 표기는 아직 다루지 않는다.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from probiofit_backend.species import ABBREVIATIONS

ACCESSION_PREFIXES = (
    "ATCC", "DSMZ", "DSM", "KCTC", "KCCM", "CGMCC", "NCIMB", "LMG", "CNCM",
    "KACC", "JCM", "NRRL", "CECT",
)  # fmt: skip
PREFIX_ALIASES = {"DSMZ": "DSM"}
ACCESSION_RE = re.compile(
    r"(?<![A-Za-z0-9])(" + "|".join(ACCESSION_PREFIXES) + r")"
    r"(?:[\s\-–]*No\.?)?[\s\-–]*"
    r"((?:[A-Z]{1,3}[\s\-–]?)?\d+(?:\.\d+)?(?:[A-Z]{1,2})?)(?![A-Za-z0-9]|[.,]\d)",
    re.IGNORECASE,
)
PREV_WORD = re.compile(r"([A-Za-z]+)\s*$")
EXTRA_GENERA = ("bacillus", "saccharomyces", "pediococcus", "leuconostoc", "weissella")
SUBSP_BEFORE = re.compile(r"(?:subsp|ssp|spp)[.,]?\s*$", re.IGNORECASE)
DASHES = "\\-\u2013\u2014"
SEP = rf"[\s{DASHES}]?"
# 정규화 키 → 같은 균주를 가리키는 다른 표기의 키(큐레이터 관리)
DESIGNATION_ALIASES = {"LGG": "GG"}


def _accession_from_match(m: re.Match[str]) -> str:
    prefix = m.group(1).upper()
    return PREFIX_ALIASES.get(prefix, prefix) + re.sub(rf"[\s{DASHES}]", "", m.group(2)).upper()


def accession_key(token: str) -> str | None:
    """기탁번호 표기 → 비교 키("ATCC 53103" → "ATCC53103"). 기탁번호가 아니면 None."""
    m = ACCESSION_RE.fullmatch(token.strip())
    return _accession_from_match(m) if m else None


def accession_tokens(text: str | None) -> list[tuple[str, str]]:
    """문자열 안의 기탁번호 (비교 키, 원문 부분 문자열)."""
    return [(_accession_from_match(m), m.group(0)) for m in ACCESSION_RE.finditer(text or "")]


def designation_key(designation: str) -> str:
    key = re.sub(rf"[\s.{DASHES}]", "", designation).upper()
    return DESIGNATION_ALIASES.get(key, key)


def _designation_pattern(designation: str) -> str:
    """원래 구분자 자리와 영문↔숫자 경계에서만 구분자 하나를 허용하는 패턴."""
    chunks = re.findall(r"[A-Za-z]+|\d+", designation)
    return SEP.join(re.escape(c) for c in chunks)


def _genus_ok(written: str | None, genera: tuple[str, ...]) -> bool:
    if not written:
        return True
    w = written.rstrip(".").lower()
    names = {g.lower() for g in genera}
    if len(w) == 1:  # "L.", "B.": 첫 글자
        return any(g.startswith(w) for g in names)
    if w in ABBREVIATIONS:  # "Lb.", "Lc.": 닫힌 약어 표
        return ABBREVIATIONS[w] in names
    return w in names


@dataclass(frozen=True)
class Strain:
    id: str
    genus: str
    species: str
    subspecies: str | None = None
    strain_designation: str | None = None
    culture_collection_tokens: tuple[str, ...] = ()
    former_names: tuple[str, ...] = ()

    @property
    def genera(self) -> tuple[str, ...]:
        return (self.genus, *(n.split()[0] for n in self.former_names if n.split()))


@dataclass(frozen=True)
class L1Match:
    strain_id: str
    basis: str  # accession | designation
    token: str  # 비교 키
    matched_source_string: str


@dataclass
class StrainMatcher:
    """KB 균주 목록으로 원재료 문자열의 L1 정확 일치를 찾는다."""

    strains: Iterable[Strain]
    invalid_tokens: list[tuple[str, str]] = field(default_factory=list)  # (strain_id, 토큰)
    conflicts: dict[str, list[str]] = field(default_factory=dict)  # 키 → 균주 둘 이상

    def __post_init__(self) -> None:
        by_key: dict[str, set[str]] = {}
        self._designation: list[tuple[Strain, str, re.Pattern[str]]] = []
        for s in self.strains:
            for t in s.culture_collection_tokens:
                key = accession_key(t)
                if key is None:
                    self.invalid_tokens.append((s.id, t))
                else:
                    by_key.setdefault(key, set()).add(s.id)
            if s.strain_designation:
                self._designation.append(self._compile(s))
        self.conflicts = {k: sorted(v) for k, v in by_key.items() if len(v) > 1}
        known = {g.lower() for s in self.strains for g in s.genera}
        self._known_genera = known | set(ABBREVIATIONS.values()) | set(EXTRA_GENERA)
        self._by_accession = {k: next(iter(v)) for k, v in by_key.items() if len(v) == 1}

    @staticmethod
    def _compile(s: Strain) -> tuple[Strain, str, re.Pattern[str]]:
        key = designation_key(s.strain_designation or "")
        spellings = [_designation_pattern(s.strain_designation or "")]
        spellings += [_designation_pattern(k) for k, v in DESIGNATION_ALIASES.items() if v == key]
        subsp = (
            rf"(?:\s*(?:subsp|ssp|spp)[.,]?\s*{re.escape(s.subspecies)})?" if s.subspecies else ""
        )
        epithets = "|".join(re.escape(e) for e in (s.species, s.subspecies) if e)
        pattern = (
            r"(?:(?<![A-Za-z])((?-i:[A-Z][a-z]*)\.?)\s*)?"  # 속명(선택, 대문자 시작)
            rf"(?<![A-Za-z])(?:{epithets}){subsp}"
            r"(?:\s*\(|\s+strain\s+|\s*)"
            rf"(?:{'|'.join(spellings)})(?![A-Za-z0-9]|[{DASHES}.,]\d|\s*%)"
        )
        return s, key, re.compile(pattern, re.IGNORECASE)

    def match(self, text: str | None) -> list[L1Match]:
        """일치한 균주마다 첫 근거 하나(기탁번호 우선). strain_id 순."""
        text = text or ""
        found: dict[str, L1Match] = {}
        for key, raw in accession_tokens(text):
            sid = self._by_accession.get(key)
            if sid:
                found.setdefault(sid, L1Match(sid, "accession", key, raw))
        for s, key, pattern in self._designation:
            if s.id in found:
                continue
            for m in pattern.finditer(text):
                if not _genus_ok(m.group(1), s.genera):
                    continue
                prev = PREV_WORD.search(text[: m.start()]) if not m.group(1) else None
                if prev and prev.group(1).lower() in self._known_genera:
                    if not _genus_ok(prev.group(1).capitalize(), s.genera):
                        continue  # 소문자로 쓴 다른 속명("lactococcus lactis BB-12")
                if not m.group(1) and SUBSP_BEFORE.search(text[: m.start()]):
                    continue  # 다른 아종 절 뒤의 종소명("animalis subsp. animalis BB-12")
                start = m.start(1) if m.group(1) else m.start()
                end = m.end() + (m.group(0).count("(") > 0 and text[m.end() : m.end() + 1] == ")")
                found[s.id] = L1Match(s.id, "designation", key, text[start:end])
                break
        return [found[k] for k in sorted(found)]
