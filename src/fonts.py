"""
폰트명 정규화 및 한글 글꼴 ↔ PDF PostScript명 별칭 매핑.

PDF에 임베딩된 한글 글꼴은 보통 영문 PostScript명(예: 'HCRBatang')으로 나오고,
서브셋 접두사('ABCDEF+')와 스타일 토큰('-Bold')이 붙는다. HWPX의 한글 글꼴명
(예: '함초롬바탕')과 동일 글꼴인지 판정하려면 정규화 + 별칭 그룹 매핑이 필요하다.
"""

from __future__ import annotations

import re

_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")

# 스타일/메타 토큰 — 폰트 동일성 판정 시 제거
_STYLE_TOKENS = {
    "bold", "italic", "oblique", "regular", "medium", "light", "semibold",
    "demibold", "heavy", "black", "thin", "roman", "book", "normal",
    "mt", "ps", "std", "pro", "tr", "che",
}

# 별칭 그룹: canonical -> 변형들(한글명/영문 PS명). 변형은 normalize 후 비교된다.
# 한글 글꼴의 "체"(고정폭) 변형(굴림/굴림체 등)은 같은 글꼴군으로 취급한다.
_ALIAS_GROUPS: dict[str, list[str]] = {
    "hamchorombatang": ["함초롬바탕", "함초롬바탕체", "HCRBatang", "HamchoromBatang",
                        "HancomBatang", "HanyrGTR"],
    "hamchoromdotum": ["함초롬돋움", "함초롬돋움체", "HCRDotum", "HamchoromDotum",
                       "HancomDotum"],
    "hamchoromdolgum": ["함초롬돋움", "HCRDolgum"],
    "malgungothic": ["맑은 고딕", "MalgunGothic", "Malgun Gothic", "Malgun"],
    "batang": ["바탕", "바탕체", "Batang", "BatangChe", "Haansoft Batang",
               "HaansoftBatang", "HYSMyeongJo", "HYSMyeongJoStd"],
    "dotum": ["돋움", "돋움체", "Dotum", "DotumChe", "Haansoft Dotum", "HaansoftDotum"],
    "gulim": ["굴림", "굴림체", "Gulim", "GulimChe", "Haansoft Gulim", "HaansoftGulim"],
    "gungsuh": ["궁서", "궁서체", "Gungsuh", "GungsuhChe"],
    "humanmyeongjo": ["휴먼명조", "휴먼명조체", "HumanMyeongjo", "HYhwpEQ", "HYMyeongJo"],
    "humangothic": ["휴먼고딕", "HumanGothic"],
    "nanumgothic": ["나눔고딕", "NanumGothic"],
    "nanummyeongjo": ["나눔명조", "NanumMyeongjo"],
    "times": ["Times", "Times New Roman", "TimesNewRoman", "TimesNewRomanPSMT",
              "TimesNewRomanPS"],
    "arial": ["Arial", "ArialMT"],
    "helvetica": ["Helvetica"],
}


def _demojibake(name: str) -> str:
    """Latin-1로 잘못 디코딩된 CP949/EUC-KR 한글 글꼴명을 복구한다.

    예: 'ÈÞ¸Õ¸íÁ¶'(휴먼명조의 EUC-KR 바이트가 Latin-1로 표시됨) → '휴먼명조'.
    이미 한글이 들어있으면 그대로 둔다.
    """
    if not name or re.search(r"[가-힣]", name):
        return name
    # 고위 Latin-1(¡~ÿ) 문자가 섞여 있을 때만 복구 시도
    if not re.search(r"[\u00a1-\u00ff]", name):
        return name
    for enc in ("cp949", "euc-kr"):
        try:
            recovered = name.encode("latin-1").decode(enc)
        except Exception:
            continue
        if re.search(r"[가-힣]", recovered):
            return recovered
    return name


def normalize_font_name(name: str | None) -> str:
    """서브셋 접두사/스타일 토큰/구분자를 제거해 비교용 키로 정규화."""
    if not name:
        return ""
    n = _SUBSET_PREFIX.sub("", name)
    n = _demojibake(n)
    n = n.lower()
    n = re.sub(r"[\s_,\-.]+", " ", n).strip()
    parts = [p for p in n.split(" ") if p and p not in _STYLE_TOKENS]
    n = "".join(parts)
    n = re.sub(r"[^0-9a-z가-힣]", "", n)
    # 한글 글꼴명 끝의 '체'(고정폭 변형)는 같은 글꼴군으로 보고 제거
    if re.search(r"[가-힣]", n) and n.endswith("체") and len(n) > 2:
        n = n[:-1]
    return n


# normalize된 변형 -> canonical 역매핑
_REVERSE: dict[str, str] = {}
for _canon, _variants in _ALIAS_GROUPS.items():
    _REVERSE[_canon] = _canon
    for _v in _variants:
        _REVERSE[normalize_font_name(_v)] = _canon


def canonical_key(name: str | None) -> str:
    """폰트명을 canonical 별칭 키로. 매핑 없으면 정규화명 그대로 반환."""
    nn = normalize_font_name(name)
    return _REVERSE.get(nn, nn)


def fonts_equivalent(a: str | None, b: str | None) -> bool:
    """두 폰트명이 (별칭 포함) 동일 글꼴을 가리키는지."""
    if not a or not b:
        return False
    return canonical_key(a) == canonical_key(b)


def strip_subset_prefix(name: str | None) -> str:
    """PDF 서브셋 접두사('ABCDEF+') 제거 + 모지바케 한글명 복구(표시용 베이스명)."""
    if not name:
        return ""
    return _demojibake(_SUBSET_PREFIX.sub("", name))


# 치환/폴백 의심 신호: 비임베딩 기본 글꼴군
_FALLBACK_HINTS = {
    "helvetica", "arial", "times", "couriernew", "courier",
    "timesnewroman", "symbol", "zapfdingbats",
}


def looks_like_fallback(name: str | None) -> bool:
    """치환/폴백으로 의심되는 일반 글꼴인지(휴리스틱)."""
    return canonical_key(name) in _FALLBACK_HINTS or normalize_font_name(name) in _FALLBACK_HINTS
