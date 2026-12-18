"""제품-균주 연결 검증 규칙(원재료 원문 대조, 순수 함수).

link_verify가 pending 연결마다 classify()로 approve / reject / review(사람 확인)를 정한다.
잘못된 연결이 놓친 연결보다 비싸므로(strain_token 서두) 애매하면 review, 틀린 근거가 보이면 reject.
규칙 코드(Verdict.rule)는 reviewer 기록과 리포트에 그대로 남는다.

공통: 원재료에서 근거 문자열이 든 최상위 항목(괄호 밖 쉼표·세미콜론 사이)을 본다.
- 개별인정 번호("제2013-11호")가 항목에 있으면 그 원료가 어느 인정 원료인지 정해진다.
  이 균주의 인정번호면 같은 균주, 다른 번호면 다른 원료다.
- 발효물·추출물·사균·열처리 등(species_match.EXCLUDED)은 살아 있는 균주 원료가 아니다.

L1(C003_token): 현재 원문에서 정확 토큰이 다시 잡히고, 항목 인정번호가 다른 원료를 가리키지 않으면
  승인. 다른 인정번호·비생균 문맥은 사람 확인.
L2(C003_species): 종 일치가 다시 잡히면 승인(고시형 = 균주 미지정, "같은 종, 균주 미확인"이 맞다).
  그 종 언급이 모두 다른 인정 원료 항목에 있으면 거절, 이 균주 인정번호 항목이면 사람 확인(L1 후보).
trgm_candidate: 항목의 학명을 다시 읽어 속·종소명·아종이 이 균주와 같고 균주 표지가 없으면 L2 승인.
  다른 종·아종 미기재·다른 균주 표지·다른 인정 원료·비생균·같은 종 L1이 있는 제품은 거절,
  오타 수준 차이와 이 균주 표지(L1이 못 잡은 것)는 사람 확인.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from probiofit_backend.species import ABBREVIATIONS
from probiofit_backend.species_match import (
    ADJACENT_LABEL,
    EXCLUDED,
    UNIT,
    SpeciesMatcher,
    _top_item,
)
from probiofit_backend.strain_token import Strain, StrainMatcher, designation_key

APPROVE, REJECT, REVIEW = "approve", "reject", "review"
RANK = {APPROVE: 0, REVIEW: 1, REJECT: 2}
REC_NO = re.compile(r"(?<!\d)제?\s*((?:19|20)\d{2})\s*[-–]\s*(\d{1,3})\s*호")
# C003에 자주 나오는 젖산균·비피더스균 종소명(다른 종 판정용, 오타 판정의 비교 대상)
COMMON_EPITHETS = frozenset(
    "acidophilus animalis brevis breve bifidum bulgaricus casei cibaria coagulans confusa "
    "crispatus curvatus delbrueckii faecalis faecium fermentum gasseri helveticus infantis "
    "johnsonii kimchii lactis longum mesenteroides mucosae paracasei paraplantarum pentosaceus "
    "plantarum reuteri rhamnosus sakei salivarius subtilis thermophilus adolescentis "
    "licheniformis boulardii cerevisiae".split()
)
LOOSE_MENTION = re.compile(
    r"(?<![A-Za-z])(?:(?P<a>[A-Za-z]{1,2}\.)\s*|(?P<g>[A-Za-z]{4,})(?:\s+|\.\s*))(?P<ep>[A-Za-z]{3,})"
    r"(?:\s*(?i:subsp|ssp|spp)[.,]?\s*(?P<sub>[A-Za-z]+))?",
)
STRAIN_CODE = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Za-z]{1,8}[\s\-]?\d[\dA-Za-z\-]*|\d+[A-Za-z]{1,3}\d*)(?![A-Za-z0-9])"
)
# 함량·단위(1x10, 10g, 100mg, CFU)는 균주 표지가 아니다. 299v처럼 숫자로 시작하는 표지는 남긴다.
NOT_CODE = re.compile(
    r"^(?:\d+(?:[.,]\d+)?\s*(?:[x×]\s*\d.*|mg|g|kg|ml|l|iu|cfu.*)|[x×]\s*\d.*|e\d+(?:cfu.*)?|cfu.*"
    r"|mg\d*|g\d*|iu\d*|ml\d*)$",
    re.IGNORECASE,
)
TYPO_RATIO = 0.8
LOCAL_MAX = 200


@dataclass(frozen=True)
class Verdict:
    decision: str
    rule: str
    note: str = ""


@dataclass
class Context:
    """제품 하나의 검증 문맥."""

    strain: Strain
    recognition_nos: frozenset[str]
    other_rec_nos: frozenset[str]  # 다른 KB 균주의 인정번호
    other_designations: frozenset[str]  # 다른 KB 균주의 designation_key
    l1_same_species_others: bool = False  # 같은 종의 다른 균주 L1(rejected 제외)이 제품에 있음
    known_genera: frozenset[str] = field(default_factory=frozenset)


def rec_nos(text: str) -> set[str]:
    return {f"{y}-{int(n)}" for y, n in REC_NO.findall(text)}


def _items_of(text: str, needle: str) -> list[str]:
    out, start = [], text.find(needle)
    while start >= 0 and needle:
        out.append(local_item(text, needle, start))
        start = text.find(needle, start + 1)
    return out


def local_item(text: str, needle: str, at: int | None = None) -> str:
    """근거 문자열을 감싸는 원재료 항목. 괄호가 안 닫혀 최상위 항목이 너무 길면(> LOCAL_MAX)
    괄호 깊이와 관계없이 쉼표·세미콜론 사이로 줄인다(닫히지 않은 괄호가 뒤 원료 전부를 삼킴)."""
    lo, hi = _span(text, needle) if at is None else (at, at + len(needle))
    top = _top_item(text, lo, hi)
    if len(top) <= LOCAL_MAX:
        return top
    left = max(text.rfind(c, 0, lo) for c in ",;")
    rights = [i for i in (text.find(c, hi) for c in ",;") if i >= 0]
    return text[left + 1 : min(rights) if rights else len(text)]


def nonlive(item: str, needle: str) -> bool:
    """근거 문자열, 항목의 원료 이름(첫 괄호 앞), 근거 바로 뒤(다음 쉼표 전 30자)에
    발효물·사균 등이 있는가."""
    i = item.find(needle) if needle else -1
    after = re.split(r"[,;]", item[i + len(needle) :])[0][:30] if i >= 0 else ""
    head = re.split(r"[(（\[]", item)[0]
    return any(EXCLUDED.search(x) for x in (needle, head, after))


def _rec_verdict(item: str, ctx: Context, prefix: str) -> Verdict | None:
    recs = rec_nos(item)
    if not recs:
        return None
    if recs & ctx.recognition_nos:
        return Verdict(APPROVE, f"{prefix}-OWN-REC", ",".join(sorted(recs)))
    return Verdict(REJECT, f"{prefix}-OTHER-REC", ",".join(sorted(recs)))


def verify_l1(text: str, matched: str | None, ctx: Context) -> Verdict:
    hits = StrainMatcher([ctx.strain]).match(text)
    if not hits:
        return Verdict(REJECT, "L1-STALE", "현재 원재료에 토큰 없음")
    raw = hits[0].matched_source_string
    item = local_item(text, raw)
    if nonlive(item, raw):
        return Verdict(REVIEW, "L1-NONLIVE", item.strip()[:120])
    rec = _rec_verdict(item, ctx, "L1")
    if rec and rec.decision == REJECT:
        return Verdict(REVIEW, "L1-REC-MISMATCH", rec.note)
    return Verdict(APPROVE, "L1-TOKEN+REC" if rec else "L1-TOKEN", hits[0].matched_source_string)


def _span(text: str, needle: str) -> tuple[int, int]:
    i = text.find(needle)
    return (i, i + len(needle)) if i >= 0 else (0, len(text))


def verify_l2(text: str, matched: str | None, ctx: Context, sp: SpeciesMatcher) -> Verdict:
    hits = sp.match(text)
    if not hits:
        return Verdict(REJECT, "L2-STALE", "현재 원재료에 종 일치 없음")
    if ctx.l1_same_species_others:
        return Verdict(REJECT, "L2-SAME-SPECIES-L1", "같은 종 다른 균주가 L1로 확인된 제품")
    raw = hits[0].matched_source_string
    items = [it for it in _items_of(text, raw) if not nonlive(it, raw)]
    if not items:
        return Verdict(REJECT, "L2-NONLIVE", raw)
    verdicts = [_rec_verdict(it, ctx, "L2") for it in items]
    if any(v is None for v in verdicts):
        return Verdict(APPROVE, "L2-SPECIES", raw)
    if any(v.decision == APPROVE for v in verdicts if v):
        return Verdict(REVIEW, "L2-OWN-REC", "이 균주 인정번호 항목: 수작업 L1 검토")
    return Verdict(REJECT, "L2-OTHER-REC", verdicts[0].note if verdicts[0] else "")


def _genus_of(word: str, ctx: Context) -> tuple[str, str]:
    """속 표기 → (판정, 속 소문자). 판정: own | other | typo | none."""
    w = word.lower()
    own = {g.lower() for g in ctx.strain.genera}
    if w.endswith("."):
        letters = w[:-1]
        full = ABBREVIATIONS.get(letters)
        if full:
            return ("own" if full in own else "other"), full
        return ("own" if any(g.startswith(letters) for g in own) else "other"), letters
    for g in sorted(own | ctx.known_genera, key=len, reverse=True):
        if w == g:
            return ("own" if g in own else "other"), g
    best = max(own, key=lambda g: SequenceMatcher(None, w, g).ratio())
    if SequenceMatcher(None, w, best).ratio() >= 0.85:
        return "typo", best
    return "none", w


def _split_glued(word: str, ctx: Context) -> tuple[str, str] | None:
    """ "Bifidobacteriumbifidum" → (속, 종소명)."""
    w = word.lower()
    for g in sorted({x.lower() for x in ctx.strain.genera} | ctx.known_genera, key=len):
        if w.startswith(g) and len(w) - len(g) >= 3:
            return word[: len(g)], word[len(g) :]
    return None


def _mentions(item: str, ctx: Context) -> list[tuple[str, str, str | None, str]]:
    """(속 표기, 종소명, 아종, 뒤 구간)."""
    found = []
    for m in LOOSE_MENTION.finditer(item):
        g = m.group("a") or m.group("g")
        found.append((m.start(), m.end(), g, m.group("ep"), m.group("sub")))
    for w in re.finditer(r"[A-Za-z]{8,}", item):
        glued = _split_glued(w.group(0), ctx)
        if glued and not any(s <= w.start() < e for s, e, *_ in found):
            found.append((w.start(), w.end(), glued[0], glued[1], None))
    found.sort()
    out = []
    for i, (_, end, g, ep, sub) in enumerate(found):
        stop = found[i + 1][0] if i + 1 < len(found) else len(item)
        out.append((g, ep, sub, item[end:stop]))
    return out


def _epithet(ep: str, own: str) -> str:
    """own | typo | other."""
    e = ep.lower()
    if e == own:
        return "own"
    if e in COMMON_EPITHETS:
        return "other"
    scores = {k: SequenceMatcher(None, e, k).ratio() for k in COMMON_EPITHETS | {own}}
    best = max(scores, key=lambda k: scores[k])
    return "typo" if best == own and scores[best] >= TYPO_RATIO else "other"


def _strain_label(window: str, ctx: Context) -> str | None:
    """뒤 구간의 균주 표지 → 'own' | 'other' | None."""
    norm = re.sub(r"[\s.\-–]", "", window).upper()
    own = designation_key(ctx.strain.strain_designation or "")
    if own and own in norm:
        return "own"
    for code in STRAIN_CODE.findall(window):
        c = code.strip()
        if not NOT_CODE.match(c):
            return "own" if designation_key(c) == own else "other"
    if any(d and d in norm for d in ctx.other_designations):
        return "other"
    # 숫자 없는 표지(BORI, GG, NCFM, Shirota): L2 종 일치와 같은 기준(species_match)
    adj = ADJACENT_LABEL.match(window)
    if (
        adj
        and adj.group("w").lower() not in ctx.known_genera
        and not UNIT.fullmatch(adj.group("w"))
    ):
        return "own" if designation_key(adj.group("w")) == own else "other"
    return None


def _one_mention(g: str, ep: str, sub: str | None, window: str, ctx: Context) -> Verdict:
    s = ctx.strain
    gk, _ = _genus_of(g, ctx)
    if gk in ("none", "other"):
        return Verdict(REJECT, "TRGM-OTHER-GENUS", f"{g} {ep}")
    ek = _epithet(ep, s.species)
    if ek == "other":
        return Verdict(REJECT, "TRGM-OTHER-SPECIES", f"{g} {ep}")
    subl = sub.lower() if sub else None
    if s.subspecies and subl is None:
        return Verdict(REJECT, "TRGM-SUBSP-UNSPECIFIED", f"{g} {ep}: 아종 {s.subspecies} 미기재")
    if (s.subspecies and subl != s.subspecies) or (not s.subspecies and subl not in (None, ep)):
        return Verdict(REJECT, "TRGM-OTHER-SUBSP", f"{g} {ep} subsp. {sub}")
    label = _strain_label(window, ctx)
    if label == "other":
        return Verdict(REJECT, "TRGM-OTHER-STRAIN", window.strip()[:80])
    if label == "own":
        return Verdict(REVIEW, "TRGM-OWN-LABEL", "이 균주 표지: L1 누락 여부 확인")
    if gk == "typo" or ek == "typo":
        return Verdict(REVIEW, "TRGM-TYPO", f"{g} {ep}")
    return Verdict(APPROVE, "TRGM-SPECIES", f"{g} {ep}")


def verify_trgm(text: str, matched: str | None, ctx: Context) -> Verdict:
    item = matched or ""
    if not item or item not in text:
        return Verdict(REJECT, "TRGM-STALE", "현재 원재료에 후보 항목 없음")
    top = local_item(text, item)
    # 후보 항목은 괄호에서 잘려 있다(trgm_candidates). 괄호 안 균주 표지("plantarum(299v)")를
    # 보려고 항목 뒤를 다음 쉼표 전까지 붙여 읽는다.
    i = top.find(item)
    item += re.split(r"[,;]", top[i + len(item) :])[0] if i >= 0 else ""
    if nonlive(top, item):
        return Verdict(REJECT, "TRGM-NONLIVE", top.strip()[:80])
    if ctx.l1_same_species_others:
        return Verdict(REJECT, "TRGM-SAME-SPECIES-L1", "같은 종 다른 균주가 L1로 확인된 제품")
    rec = _rec_verdict(top, ctx, "TRGM")
    if rec and rec.decision == REJECT:
        return rec
    verdicts = [_one_mention(*m, ctx) for m in _mentions(item, ctx)]
    if not verdicts:
        return Verdict(REVIEW, "TRGM-UNPARSED", item[:80])
    best = min(verdicts, key=lambda v: RANK[v.decision])
    if rec and best.decision == APPROVE:
        return Verdict(REVIEW, "TRGM-OWN-REC", "이 균주 인정번호 항목: 수작업 L1 검토")
    return best
