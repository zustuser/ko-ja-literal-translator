"""통합 번역 API.

    from kojalit import Translator
    tr = Translator()
    r = tr.translate("저는 학교에서 공부했습니다.")
    r.text          # 기본 후보로 만든 문장
    r.phrases       # 구(句)별 후보 목록 — 동음이의어는 후보가 여러 개
"""
from __future__ import annotations

import re
import threading

from .result import Result

_KANA = re.compile(r"[぀-ヿ]")
_HANGUL = re.compile(r"[가-힣]")


def detect_direction(text: str) -> str:
    if _KANA.search(text):
        return "ja2ko"
    if _HANGUL.search(text):
        return "ko2ja"
    # 한자만 있는 문장은 일본어로 본다
    return "ja2ko"


class Translator:
    def __init__(self):
        self._kiwi = None
        self._tagger = None
        self._lock = threading.Lock()

    @property
    def kiwi(self):
        if self._kiwi is None:
            from kiwipiepy import Kiwi

            self._kiwi = Kiwi()
        return self._kiwi

    @property
    def tagger(self):
        if self._tagger is None:
            import fugashi

            self._tagger = fugashi.Tagger()
        return self._tagger

    def translate(self, text: str, direction: str = "auto", mode: str = "literal",
                  max_cands: int = 5) -> Result:
        if direction == "auto":
            direction = detect_direction(text)
        if mode not in ("literal", "meaning"):
            raise ValueError("mode 는 literal 또는 meaning")
        with self._lock:  # Kiwi / MeCab 객체는 스레드 안전하지 않다
            if direction == "ko2ja":
                from .ko2ja import KoToJa

                phrases = KoToJa(self.kiwi, mode, max_cands).translate(text)
            elif direction == "ja2ko":
                from .ja2ko import JaToKo

                phrases = JaToKo(self.tagger, self.kiwi, mode, max_cands).translate(text)
            else:
                raise ValueError("direction 은 auto, ko2ja, ja2ko 중 하나")
        res = Result(direction, text, phrases)
        if res.ambiguous_count:
            res.notes.append(f"동음이의어·다의어 {res.ambiguous_count}곳에 후보가 여러 개 있습니다.")
        return res


_default: Translator | None = None


def translate(text: str, direction: str = "auto", mode: str = "literal", max_cands: int = 5) -> Result:
    global _default
    if _default is None:
        _default = Translator()
    return _default.translate(text, direction, mode, max_cands)
