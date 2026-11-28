"""한자 ↔ 한글 음(音) 변환.

Unicode Unihan 의 kHangul 필드에서 만든 표(data/hanja_hangul.tsv)를 사용한다.
일본 신자체(学, 駅 …)는 Unihan 의 kJapaneseOldVariant / kTraditionalVariant 를 통해
구자체(學, 驛 …)의 한국 한자음도 함께 갖도록 빌드 단계에서 합쳐 둔다.
"""
from __future__ import annotations

import itertools
from functools import lru_cache

from .paths import HANJA_TSV

_S_BASE, _L_COUNT, _V_COUNT, _T_COUNT = 0xAC00, 19, 21, 28
_N_COUNT = _V_COUNT * _T_COUNT

# 초성 인덱스
_NIEUN, _RIEUL, _IEUNG = 2, 5, 11
# ㅑ ㅕ ㅖ ㅛ ㅠ ㅣ (두음법칙 ㄴ/ㄹ → ㅇ 대상 모음)
_Y_VOWELS = {2, 6, 7, 12, 17, 20}


def _decompose(ch: str):
    code = ord(ch) - _S_BASE
    if not 0 <= code < _L_COUNT * _N_COUNT:
        return None
    return code // _N_COUNT, (code % _N_COUNT) // _T_COUNT, code % _T_COUNT


def _compose(l: int, v: int, t: int) -> str:
    return chr(_S_BASE + l * _N_COUNT + v * _T_COUNT + t)


def dueum_initial(syl: str) -> str:
    """단어 첫 음절에 두음법칙 적용 (녀→여, 력→역, 로→노 …)."""
    d = _decompose(syl)
    if not d:
        return syl
    l, v, t = d
    if l == _RIEUL:
        return _compose(_IEUNG if v in _Y_VOWELS else _NIEUN, v, t)
    if l == _NIEUN and v in _Y_VOWELS:
        return _compose(_IEUNG, v, t)
    return syl


def apply_dueum(word: str) -> str:
    """한자어 한글 표기에 두음법칙 + 렬/률 규칙 적용."""
    if not word:
        return word
    out = [dueum_initial(word[0])]
    for i in range(1, len(word)):
        syl = word[i]
        if syl in ("렬", "률"):
            prev = _decompose(out[-1])
            # 모음 또는 ㄴ 받침 뒤의 렬/률 → 열/율 (比率 비율, 羅列 나열)
            if prev and prev[2] in (0, 4):
                syl = "열" if syl == "렬" else "율"
        out.append(syl)
    return "".join(out)


@lru_cache(maxsize=1)
def _table() -> dict[str, tuple[str, ...]]:
    table: dict[str, tuple[str, ...]] = {}
    if not HANJA_TSV.exists():
        raise FileNotFoundError(
            f"{HANJA_TSV} 가 없습니다. 먼저 `python scripts/build_data.py` 를 실행하세요."
        )
    with HANJA_TSV.open(encoding="utf-8") as f:
        for line in f:
            ch, readings = line.rstrip("\n").split("\t")
            table[ch] = tuple(readings.split(","))
    return table


# Unihan kJapaneseOldVariant 에 없는 흔한 구자체 보충
_EXTRA_KYUJI = {"敎": "教", "飮": "飲", "劃": "画", "遞": "逓", "眞": "真", "淸": "清", "卽": "即",
                "說": "説", "靑": "青", "晝": "昼", "黃": "黄", "內": "内", "兩": "両", "絕": "絶"}


@lru_cache(maxsize=1)
def _kyuji() -> dict[str, str]:
    from .paths import KYUJI_TSV

    table = dict(_EXTRA_KYUJI)
    if KYUJI_TSV.exists():
        with KYUJI_TSV.open(encoding="utf-8") as f:
            for line in f:
                old, new = line.rstrip("\n").split("\t")
                table.setdefault(old, new)
    return table


def to_shinjitai(text: str) -> str:
    """한국식 구자체(學, 醫 …) → 일본 신자체(学, 医 …)."""
    t = _kyuji()
    return "".join(t.get(c, c) for c in text)


def is_kanji(ch: str) -> bool:
    o = ord(ch)
    return (
        0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0xF900 <= o <= 0xFAFF
        or 0x20000 <= o <= 0x3134F
        or ch == "々"
    )


def is_all_kanji(word: str) -> bool:
    return bool(word) and all(is_kanji(c) for c in word)


def char_readings(ch: str) -> tuple[str, ...]:
    return _table().get(ch, ())


def word_readings(word: str, limit: int = 16) -> list[str]:
    """한자 단어 → 가능한 한글 음 목록 (두음법칙 적용, 첫 번째가 대표음)."""
    per_char: list[tuple[str, ...]] = []
    prev: tuple[str, ...] = ()
    for ch in word:
        if ch == "々":
            r = prev
        else:
            r = char_readings(ch)
        if not r:
            return []
        per_char.append(r)
        prev = r
    results: list[str] = []
    seen = set()
    for combo in itertools.product(*per_char):
        w = apply_dueum("".join(combo))
        if w not in seen:
            seen.add(w)
            results.append(w)
            if len(results) >= limit:
                break
    return results


def to_hangul(text: str) -> str:
    """문자열 안의 한자를 대표음으로 바꾼다 (모르는 글자는 그대로)."""
    out = []
    for ch in text:
        r = char_readings(ch) if is_kanji(ch) else ()
        out.append(r[0] if r else ch)
    return apply_dueum("".join(out)) if is_all_kanji(text) else "".join(out)
