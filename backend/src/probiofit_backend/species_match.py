"""L2 종 일치와 L3 속 언급(SESSION_PLAN B9, PRD F-6 L2, §4.5 D-2).

L2는 원재료 문자열의 학명이 KB 균주의 학명(현행 또는 이전 이름)과 **정확히** 같을 때다. 균주 ID는
확인되지 않았으므로 UI에서는 L2_NOTICE와 함께 종 수준으로만 보인다. 유사도는
쓰지 않는다(오타·흔들림은 B8 pg_trgm 후보, 사람 확인). 애매하면 일치로 보지 않는다.

학명 언급 = 속명(KB에 나오는 속 전체 이름, 또는 닫힌 약어 표의 "L."·"Lb."·"B." 등) + 종소명
(+ 선택 아종 절 "subsp."/"ssp."). 대소문자는 무시하고, 속명과 종소명 사이 공백이 없어도 된다
(C003 실제 표기 "Bifidobacteriumbifidum"). 비교 규칙은 아래와 같다.

- 이름 목록: KB 균주의 현행 이름, strain.former_names, species_mapping(2021 재분류 표)에서 현행
  이름이 이 균주의 학명인 옛 이름. 형식은 "속 종소명" 또는 "속 종소명 subsp. 아종".
- 속명·종소명이 이름 목록의 한 이름과 같아야 한다. 약어는 닫힌 표(species.ABBREVIATIONS)로만 푼다
  ("L." = Lactobacillus, 2021 재분류 전 의미). 그래서 "L. plantarum"은 이전 이름 "Lactobacillus
  plantarum"이 있을 때만 Lactiplantibacillus plantarum과 맞는다.
- 아종: 이름에 아종이 있으면 언급도 같은 아종을 적어야 한다("Bifidobacterium animalis"만으로는
  animalis subsp. lactis와 맞지 않음, 다른 아종일 수 있음).
  이름에 아종이 없으면 언급은 아종이 없거나 기준 아종("lactis subsp. lactis")이어야 한다
  ("longum subsp. infantis"는 longum 균주가 아님).
- 발효물·추출물·사균·사멸·용해물(lysate)·배양 원료는 살아 있는 균주 원료가 아니므로 제외한다.
  언급을 감싸는 최상위 원재료 항목(괄호 밖 쉼표·세미콜론 사이)에 그 낱말이 있으면 보지 않는다.
- 학명 뒤(다음 쉼표나 다음 학명 전까지)에 균주 표지(HN001, BB-12, Shirota, "균주명: X")가
  있으면 특정 균주이므로 종 일치로 보지 않는다.
  같은 균주면 L1(l1_link) 몫이고, 다른 균주면 "같은 종, 균주 미확인" 주장이 틀리다.

한글 표기("락토바실러스 람노서스")는 다루지 않는다(미탐, C003 표기는 대부분 라틴 학명).
L3(속 언급)는 커버리지 분석 전용이다. 연결 행을 만들지 않고 kb_rate 보고서에만
센다(KB·UI 제외, G-2).
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from probiofit_backend.species import ABBREVIATIONS
from probiofit_backend.strain_token import Strain

SUBSP = r"(?:subsp|ssp)[.,]?"
# 살아 있는 균주 원료가 아닌 것(발효물·추출물·사균·용해물 등). fermentum(종소명)은 제외.
EXCLUDED = re.compile(
    r"발효|추출|사균|사멸|열처리|배양|파쇄|용해|heat[\s-]?killed|killed|inactivated|lysate"
    r"|ferment(?!um)|extract|postbiotic|paraprobiotic",
    re.IGNORECASE,
)
# 균주 표지(HN001, BB-12, GG, 299v, Rosell-52, 8700:2, Shirota, (KCTC 12202BP), "균주명: X").
# 학명 뒤(다음 쉼표·세미콜론이나 다음 학명 전까지)에 있으면 특정 균주라서 종 일치로 보지 않는다
# (같은 균주면 L1, 다른 균주면 "같은 종, 균주 미확인" 주장이 틀림).
# 단위(CFU·IU·1x10^9)는 표지가 아니다.
ADJACENT_LABEL = re.compile(
    r"\s*(?:[(（]\s*|strain\s+)?(?!CFU|IU)"
    r"(?P<w>[A-Z]{2,6}|\d+[a-z]|[A-Z][a-z]{2,})(?![A-Za-z0-9])"
)
WINDOW_LABEL = re.compile(
    r"균주|\d+:\d+|(?<![A-Za-z0-9])(?!CFU|IU)[A-Z]{2,}[\s\-\u2013]?\d+"
    r"|(?<![A-Za-z0-9])(?=[A-Za-z0-9\-]*[A-Za-z])[A-Za-z]*\d[A-Za-z0-9\-]*"
)
UNIT = re.compile(r"\d[\d.]*(?:x\d.*|e\d+|cfu.*|mg|g|kg|ml|l|iu)", re.IGNORECASE)
OPEN, CLOSE = "([{（［｛【〔「", ")]}）］｝】〕」"
SEPS = ",;，；"

Name = tuple[str, str, str | None]  # (속 소문자, 종소명 소문자, 아종 소문자 또는 None)


@dataclass(frozen=True)
class L2Match:
    strain_id: str
    matched_source_string: str


def parse_name(name: str) -> Name | None:
    """ "속 종소명" 또는 "속 종소명 subsp. 아종" → Name. 그 밖의 형식은 None."""
    parts = name.replace(".", ". ").split()
    if len(parts) == 2:
        return parts[0].lower(), parts[1].lower(), None
    if len(parts) == 4 and re.fullmatch(SUBSP, parts[2], re.IGNORECASE):
        return parts[0].lower(), parts[1].lower(), parts[3].lower()
    return None


def strain_names(s: Strain, mapping: Mapping[str, str] | None = None) -> set[Name]:
    current = f"{s.genus} {s.species}" + (f" subsp. {s.subspecies}" if s.subspecies else "")
    olds = [o for o, c in (mapping or {}).items() if parse_name(c) == parse_name(current)]
    names = {parse_name(n) for n in (current, *s.former_names, *olds)}
    return {n for n in names if n is not None}


def _top_item(text: str, start: int, end: int) -> str:
    """[start, end)를 감싸는 최상위 원재료 항목(괄호 밖 쉼표·세미콜론 사이).

    "락토바실러스발효물(Lactobacillus plantarum, Lactobacillus rhamnosus)"처럼 괄호 안의 학명은
    괄호 앞 원료 이름까지 같은 항목으로 본다.
    """
    depth, cuts = 0, [-1]
    for i, ch in enumerate(text):
        if ch in OPEN:
            depth += 1
        elif ch in CLOSE:
            depth = max(depth - 1, 0)
        elif ch in SEPS and depth == 0:
            cuts.append(i)
    cuts.append(len(text))
    lo = max(c for c in cuts if c < start)
    hi = min(c for c in cuts if c >= end)
    return text[lo + 1 : hi]


def _labelled(window: str, genera: set[str]) -> bool:
    """학명 뒤 구간에 균주 표지가 있는가."""
    adj = ADJACENT_LABEL.match(window)
    if adj and adj.group("w").lower() not in genera and not UNIT.fullmatch(adj.group("w")):
        return True
    return any(not UNIT.fullmatch(t.group(0).rstrip("-")) for t in WINDOW_LABEL.finditer(window))


class SpeciesMatcher:
    """KB 균주 목록으로 원재료 문자열의 L2 종 일치와 L3 속 언급을 찾는다."""

    def __init__(self, strains: Iterable[Strain], mapping: Mapping[str, str] | None = None) -> None:
        self._names = {s.id: strain_names(s, mapping) for s in strains}
        genera = {g for names in self._names.values() for g, _, _ in names}
        self.genera = sorted(genera)
        self._genus_words = genera | set(ABBREVIATIONS.values())
        abbr = "|".join(sorted(ABBREVIATIONS, key=len, reverse=True))
        full = "|".join(re.escape(g) for g in sorted(genera, key=len, reverse=True))
        genus = rf"(?P<full>{full})" if full else r"(?P<full>(?!))"
        self._mention = re.compile(
            rf"(?<![A-Za-z])(?:{genus}\s*|(?P<abbr>{abbr})\.\s*)"
            rf"(?P<ep>[a-z]+)(?:\s*{SUBSP}\s*(?P<sub>[a-z]+))?(?![a-z])",
            re.IGNORECASE,
        )
        self._genus = re.compile(rf"(?<![A-Za-z]){genus}", re.IGNORECASE) if full else None

    def mentions(self, text: str | None) -> list[tuple[Name, str]]:
        """원재료 안의 학명 언급 (Name, 원문).

        제외 항목(발효물 등)과 균주 표지가 붙은 언급은 뺀다.
        """
        text = text or ""
        out = []
        found = list(self._mention.finditer(text))
        for i, m in enumerate(found):
            if EXCLUDED.search(_top_item(text, m.start(), m.end())):
                continue
            stop = found[i + 1].start() if i + 1 < len(found) else len(text)
            window = re.split(f"[{SEPS}]", text[m.end() : stop], maxsplit=1)[0]
            if _labelled(window, self._genus_words):
                continue
            g = (m.group("full") or ABBREVIATIONS[m.group("abbr").lower()]).lower()
            sub = m.group("sub").lower() if m.group("sub") else None
            out.append(((g, m.group("ep").lower(), sub), m.group(0)))
        return out

    def match(self, text: str | None) -> list[L2Match]:
        """일치한 균주마다 첫 언급 하나. strain_id 순."""
        found: dict[str, L2Match] = {}
        for (g, ep, sub), raw in self.mentions(text):
            for sid, names in self._names.items():
                if sid in found:
                    continue
                # KB 이름에 아종이 없으면 언급의 아종은 없거나 기준 아종(종소명과 같음)이어야 한다
                # ("Bifidobacterium longum subsp. infantis"는 longum 균주가 아님).
                if any(
                    (ng, nep) == (g, ep) and (nsub == sub or (nsub is None and sub in (None, ep)))
                    for ng, nep, nsub in names
                ):
                    found[sid] = L2Match(sid, raw)
        return [found[k] for k in sorted(found)]

    def genus_mentioned(self, text: str | None) -> bool:
        """KB 균주의 속(현행·이전)이 원재료에 나오는가(L3 커버리지 분석 전용)."""
        return bool(self._genus and self._genus.search(text or ""))
