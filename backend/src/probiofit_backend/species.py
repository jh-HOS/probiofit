"""학명 정규화(PRD F-2 AC-2.3, SESSION_PLAN B4).

구 학명·현행 학명·속 약어를 현행 학명 하나로 맞춘다. 대소문자·공백·'ssp.'/'subsp.' 차이는 무시.
약어는 닫힌 표(ABBREVIATIONS)로만 푼다. 'L.'은 Lactobacillus(2021 재분류 전 의미)라서 구 학명
'Lactobacillus 종소명'으로 찾고, 'Lc.'은 Lactococcus다. 표로 풀리지 않는데 첫 글자가 같은 다른 속의
종과 맞으면(예: 'L. lactis' → Lactococcus lactis일 수도, 옛 Lactobacillus lactis일 수도) 모호하다고
거부한다. 알려진 종 = species_mapping의 current_name 전부와 고시형 종(S1 시드).
"""

import re
from collections.abc import Iterable, Mapping


class AmbiguousName(ValueError):
    """약어가 둘 이상의 종에 맞을 수 있다."""


class UnknownName(ValueError):
    """매핑에도 알려진 종에도 없는 이름."""


ABBREVIATIONS = {
    "l": "lactobacillus",
    "lb": "lactobacillus",
    "lc": "lactococcus",
    "b": "bifidobacterium",
    "e": "enterococcus",
    "s": "streptococcus",
}
_ABBR = re.compile(r"^([a-z]{1,2})\.\s*([a-z].*)$")


def _key(name: str) -> str:
    text = re.sub(r"\b(?:ssp|subsp)\b\.?\s*", "subsp. ", name.strip().lower())
    return re.sub(r"\s+", " ", text).strip()


class SpeciesNormalizer:
    def __init__(self, mapping: Mapping[str, str], known: Iterable[str] = ()) -> None:
        self._mapping = dict(mapping)
        current = {_key(n): n for n in [*mapping.values(), *known]}
        self._all = {**{_key(o): c for o, c in mapping.items()}, **current}

    def normalize(self, name: str) -> str:
        key = _key(name)
        if key in self._all:
            return self._all[key]
        m = _ABBR.match(key)
        if m:
            prefix, rest = m.groups()
            genus = ABBREVIATIONS.get(prefix)
            if genus and f"{genus} {rest}" in self._all:
                return self._all[f"{genus} {rest}"]
            others = sorted(
                {c for k, c in self._all.items() if k[0] == prefix[0] and k.endswith(f" {rest}")}
            )
            if others:
                raise AmbiguousName(f"{name}: 약어로 확정할 수 없음(후보 {', '.join(others)})")
        raise UnknownName(name)

    def former_names(self, current: str) -> list[str]:
        return sorted(o for o, c in self._mapping.items() if c == current and o != current)
