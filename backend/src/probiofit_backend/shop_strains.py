"""개별인정 균주 → 쇼핑 검색어·제목 일치 규칙과 제품 중복 제거(docs/individual-strains.md).

쇼핑 제목은 학명 없이 균주 코드만 쓰는 경우가 많아서 코드 토큰으로 판정한다.
- 정규화: 소문자, 영숫자·한글만 남긴다("LB-P9" → "lbp9", "Unique IS-2" → "uniqueis2").
- 토큰이 숫자로 끝나면 뒤에 숫자가 이어지는 경우는 일치로 보지 않는다("q180" ≠ "q1800").
- MATCH는 '대안 목록'이고 대안 하나는 '모두 있어야 하는 토큰 묶음'이다(짧은 코드는 묶어서 쓴다).
- 모든 제목은 유산균 관련 단어(PROBIOTIC_WORDS)가 있어야 한다(같은 코드의 다른 상품 제외).
"""

import re
from dataclasses import dataclass

PROBIOTIC_WORDS = (
    "유산균",
    "프로바이오틱",
    "probiotic",
    "비피더스",
    "락토",
    "lacto",
    "바실러스",
    "bacillus",
    "비피도",
    "bifido",
    "균주",
    "포스트바이오틱",
    "사균",
    "열처리",
    "웨이셀라",
    "weissella",
)
NOISE = re.compile(
    r"\[[^\]]*\]|\([^)]*\)|【[^】]*】|"
    r"[x*×]?\s*\d+(\.\d+)?\s*(개월분?|개입|개|박스|box|통|병|포|정|캡슐|알|일분|ea|세트|mg|g|ml|억|ct)"
    r"(?![a-z])|\d+\s*\+\s*\d+|[x*×]\s*\d+|무료배송|정품|본사|공식|당일발송|사은품|증정|최신|new",
    re.IGNORECASE,
)
CORP = re.compile(r"\(주\)|㈜|주식회사|\(유\)|co\.?,?\s*ltd\.?|inc\.?|corp\.?", re.IGNORECASE)


@dataclass(frozen=True)
class StrainQuery:
    key: str  # 원료 식별(대표 인정번호)
    label: str  # 사람이 읽을 원료명
    approvals: str  # 인정번호들
    domain: str  # D1~D4 / 미확인 / 밖
    queries: tuple[str, ...]
    match: tuple[tuple[str, ...], ...]


def _q(key, label, approvals, domain, queries, *match):
    return StrainQuery(
        key, label, approvals, domain, tuple(queries), tuple(tuple(m) for m in match)
    )


STRAINS: tuple[StrainQuery, ...] = (
    _q("2009-28", "드시모네(복합)", "2009-28", "D1", ["드시모네"], ["드시모네"], ["desimone"]),
    _q(
        "2022-16",
        "B. coagulans Unique IS-2",
        "2022-16, 2022-45",
        "D1",
        ["IS-2 유산균", "유니크 IS-2"],
        ["uniqueis2"],
        ["유니크is2"],
        ["is2", "코아귤런스"],
        ["is2", "coagulans"],
        ["is2", "바실러스"],
    ),
    _q("2023-34", "B. coagulans SNZ 1969", "2023-34", "D1", ["SNZ1969"], ["snz1969"]),
    _q("2022-21", "L. plantarum HAC01", "2022-21", "D2", ["HAC01 유산균"], ["hac01"]),
    _q("2022-14", "AB-LIFE(복합)", "2022-14, 2022-15", "D3", ["AB-LIFE 유산균"], ["ablife"]),
    _q("2014-5", "L. gasseri BNR17", "2014-5, 2017-6", "D4", ["BNR17"], ["bnr17"]),
    _q(
        "2023-2",
        "B. breve B-3",
        "2023-2",
        "D4",
        ["비피도박테리움 브레브 B-3", "B-3 유산균 체지방"],
        ["b3", "브레브"],
        ["b3", "breve"],
    ),
    _q("2013-11", "L. plantarum CJLP133", "2013-11", "미확인", ["CJLP133"], ["cjlp133"]),
    _q(
        "2018-12",
        "L. rhamnosus IDCC 3201 열처리(RHT)",
        "2018-12",
        "미확인",
        ["IDCC3201", "RHT 유산균"],
        ["idcc3201"],
        ["rht", "열처리"],
    ),
    _q(
        "2019-4",
        "L. curvatus HY7601 + L. plantarum KY1032",
        "2019-4",
        "미확인",
        ["HY7601", "KY1032"],
        ["hy7601"],
        ["ky1032"],
    ),
    _q(
        "2019-26",
        "리스펙타(복합)",
        "2019-26",
        "미확인",
        ["리스펙타 유산균", "Respecta 유산균"],
        ["리스펙타"],
        ["respecta"],
    ),
    _q("2021-5", "B. breve IDCC 4401 열처리(BBR)", "2021-5", "미확인", ["IDCC4401"], ["idcc4401"]),
    _q("2021-23", "L. plantarum Q180", "2021-23, 2026-19", "미확인", ["Q180 유산균"], ["q180"]),
    _q("2022-20", "W. cibaria JW15", "2022-20, 2022-35", "미확인/밖", ["JW15 유산균"], ["jw15"]),
    _q("2022-32", "L. plantarum TWK10", "2022-32", "미확인", ["TWK10"], ["twk10"]),
    _q(
        "2024-31",
        "L. plantarum PBS067 등(PBS)",
        "2024-31, 2024-5",
        "미확인/밖",
        ["PBS067"],
        ["pbs067"],
    ),
    _q("2025-5", "L. curvatus LB-P9", "2025-5, 2025-6", "미확인", ["LB-P9 유산균"], ["lbp9"]),
    _q(
        "2025-15",
        "L. mucosae NK41 + B. longum NK46(NVP-2106)",
        "2025-15",
        "미확인",
        ["NVP-2106", "NK41 NK46 유산균"],
        ["nvp2106"],
        ["nk41"],
        ["nk46"],
    ),
    _q("2025-32", "L. plantarum LMT1-48", "2025-32", "미확인", ["LMT1-48"], ["lmt148"]),
    _q(
        "2025-43",
        "L. paracasei 327(K-1) 열처리",
        "2025-43",
        "미확인",
        ["K-1 열처리 유산균"],
        ["327", "파라카세이"],
        ["327", "paracasei"],
        ["k1", "열처리"],
    ),
    _q("2025-55", "L. sakei LB-P12", "2025-55", "미확인", ["LB-P12 유산균"], ["lbp12"]),
    _q("2025-58", "L. plantarum ATG-K2", "2025-58", "미확인", ["ATG-K2"], ["atgk2"]),
    _q("2025-69", "L. paracasei HY7017", "2025-69", "미확인", ["HY7017"], ["hy7017"]),
    _q("2026-1", "L. lactis CAB701", "2026-1", "미확인", ["CAB701"], ["cab701"]),
    _q("2026-2", "W. cibaria CMU", "2026-2", "미확인", ["CMU 유산균", "웨이셀라 CMU"], ["cmu"]),
    _q("2026-5", "B. coagulans BC99", "2026-5", "미확인", ["BC99 유산균"], ["bc99"]),
    _q(
        "2026-6",
        "W. confusa WIKIM51(Wilac D001)",
        "2026-6",
        "미확인",
        ["WIKIM51"],
        ["wikim51"],
        ["wilac"],
    ),
    _q(
        "2026-10",
        "L. sakei K040706 열처리(노바사케이)",
        "2026-10",
        "미확인",
        ["K040706", "노바사케이"],
        ["k040706"],
        ["노바사케이"],
    ),
    _q("2026-13", "L. delbrueckii CKDB001", "2026-13, 2026-14", "미확인", ["CKDB001"], ["ckdb001"]),
    _q(
        "2026-22",
        "L. paracasei BEPC22 + L. plantarum BELP53",
        "2026-22",
        "미확인",
        ["BEPC22", "BELP53"],
        ["bepc22"],
        ["belp53"],
    ),
    _q(
        "2026-26",
        "L. plantarum NK151 + B. bifidum NK175(LB101)",
        "2026-26",
        "미확인",
        ["NK151 유산균", "NK175 유산균"],
        ["nk151"],
        ["nk175"],
    ),
    _q(
        "2026-33",
        "L. paracasei ABF21013(ACE-01)",
        "2026-33",
        "미확인",
        ["ABF21013", "ACE-01 유산균"],
        ["abf21013"],
        ["ace01"],
    ),
    _q("2013-17", "L. sakei Probio65", "2013-17", "밖", ["Probio65"], ["probio65"]),
    _q(
        "2014-16",
        "프로바이오틱스 ATP(쎌바이오텍)",
        "2014-16",
        "밖",
        ["듀오락 ATP"],
        ["듀오락", "atp"],
        ["프로바이오틱스atp"],
    ),
    _q("2014-27", "UREX(복합)", "2014-27", "밖", ["UREX 유산균"], ["urex"]),
    _q("2015-1", "L. plantarum HY7714", "2015-1, 2015-2", "밖", ["HY7714"], ["hy7714"]),
    _q("2019-22", "L. acidophilus YT1", "2019-22", "밖", ["YT1 유산균"], ["yt1"]),
    _q(
        "2019-28",
        "L. plantarum IM76 + B. longum IM55(NVP1703)",
        "2019-28",
        "밖",
        ["NVP1703", "IM76 IM55 유산균"],
        ["nvp1703"],
        ["im76"],
        ["im55"],
    ),
    _q("2022-43", "L. plantarum C29 + 발효대두(DW2009)", "2022-43", "밖", ["DW2009"], ["dw2009"]),
    _q(
        "2023-19",
        "L. plantarum LC27 + B. longum LC67(NVP-1702)",
        "2023-19",
        "밖",
        ["NVP-1702", "LC27 LC67 유산균"],
        ["nvp1702"],
        ["lc27"],
        ["lc67"],
    ),
    _q(
        "2025-1",
        "L. plantarum KC3 + 익모초(CKDB-315)",
        "2025-1",
        "밖",
        ["CKDB-315"],
        ["ckdb315"],
        ["kc3", "익모초"],
    ),
)


def norm(text: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", re.sub(r"<[^>]+>", "", text).lower())


def _has(token: str, text: str) -> bool:
    tail = r"(?![0-9])" if token[-1].isdigit() else ""
    return re.search(re.escape(token) + tail, text) is not None


def _distinct(group: tuple[str, ...]) -> bool:
    """한글 브랜드(드시모네 등)나 6자 이상 코드가 있으면 유산균 단어 없이도 판정한다."""
    return any(len(tok) >= 6 or re.search(r"[가-힣]", tok) for tok in group)


def title_matches(strain: StrainQuery, title: str) -> bool:
    t = norm(title)
    word = any(norm(w) in t for w in PROBIOTIC_WORDS)
    return any(
        all(_has(tok, t) for tok in group) and (word or _distinct(group)) for group in strain.match
    )


def product_key(title: str) -> str:
    """제품 동일성 키: 수량·용량·괄호·판촉 문구를 뺀 제목."""
    s = re.sub(r"<[^>]+>", "", title)
    for _ in range(2):  # 괄호 안 괄호, 수량 뒤 수량
        s = NOISE.sub(" ", s)
    return norm(s)


def display_title(title: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", "", title).split())


def maker_key(maker: str) -> str:
    return norm(CORP.sub(" ", maker or ""))


def same_product(a: dict, b: dict) -> bool:
    """제조사(있으면)와 제목 키를 비교. 한쪽 제목 키가 다른 쪽을 포함해도 같은 제품으로 본다."""
    ma, mb = maker_key(a.get("maker", "")), maker_key(b.get("maker", ""))
    if ma and mb and ma != mb and ma not in mb and mb not in ma:
        return False
    ka, kb = a["key"], b["key"]
    if not ka or not kb:
        return False
    short, long_ = sorted((ka, kb), key=len)
    return ka == kb or (len(short) >= 8 and short in long_)
