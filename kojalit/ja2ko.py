"""일본어 → 한국어 직역 엔진.

1) fugashi(MeCab) + UniDic 으로 형태소 분석
2) 한자어: 한국 한자음으로 그대로 읽기 (勉強 → 면강 / 의미 후보 공부) — Kiwi 사전에 있는 말을 우선
3) 조사·조동사·보조 동사 → 한국어 조사·어미·보조 용언 1:1 대응
4) 한국어 형태는 Kiwi.join 으로 생성 (이/가, 을/를, 습니다/ㅂ니다 같은 이형태 자동 선택)
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from functools import lru_cache

from . import aidict, grammar as G, hanja, krdict
from .result import Candidate, Phrase

SP = G.SP

JA_SUFFIX = {"さん": "씨", "様": "님", "さま": "님", "たち": "들", "達": "들", "君": "군", "くん": "군",
             "ちゃん": "짱", "ら": "들", "ども": "들", "方": "분", "がた": "들"}

_KANA2HANGUL: dict[str, str] = {}


def _init_translit():
    rows = {
        "あ": "아", "い": "이", "う": "우", "え": "에", "お": "오", "か": "카", "き": "키", "く": "쿠", "け": "케",
        "こ": "코", "さ": "사", "し": "시", "す": "스", "せ": "세", "そ": "소", "た": "타", "ち": "치", "つ": "쓰",
        "て": "테", "と": "토", "な": "나", "に": "니", "ぬ": "누", "ね": "네", "の": "노", "は": "하", "ひ": "히",
        "ふ": "후", "へ": "헤", "ほ": "호", "ま": "마", "み": "미", "む": "무", "め": "메", "も": "모", "や": "야",
        "ゆ": "유", "よ": "요", "ら": "라", "り": "리", "る": "루", "れ": "레", "ろ": "로", "わ": "와", "を": "오",
        "が": "가", "ぎ": "기", "ぐ": "구", "げ": "게", "ご": "고", "ざ": "자", "じ": "지", "ず": "즈", "ぜ": "제",
        "ぞ": "조", "だ": "다", "ぢ": "지", "づ": "즈", "で": "데", "ど": "도", "ば": "바", "び": "비", "ぶ": "부",
        "べ": "베", "ぼ": "보", "ぱ": "파", "ぴ": "피", "ぷ": "푸", "ぺ": "페", "ぽ": "포", "ゔ": "부",
        "きゃ": "캬", "きゅ": "큐", "きょ": "쿄", "しゃ": "샤", "しゅ": "슈", "しょ": "쇼", "ちゃ": "차", "ちゅ": "추",
        "ちょ": "초", "にゃ": "냐", "にゅ": "뉴", "にょ": "뇨", "ひゃ": "햐", "ひゅ": "휴", "ひょ": "효", "みゃ": "먀",
        "みゅ": "뮤", "みょ": "묘", "りゃ": "랴", "りゅ": "류", "りょ": "료", "ぎゃ": "갸", "ぎゅ": "규", "ぎょ": "교",
        "じゃ": "자", "じゅ": "주", "じょ": "조", "びゃ": "뱌", "びゅ": "뷰", "びょ": "뵤", "ぴゃ": "퍄", "ぴゅ": "퓨",
        "ぴょ": "표", "ふぁ": "파", "ふぃ": "피", "ふぇ": "페", "ふぉ": "포", "てぃ": "티", "でぃ": "디", "うぃ": "위",
        "うぇ": "웨", "うぉ": "워", "しぇ": "셰", "じぇ": "제", "ちぇ": "체",
    }
    _KANA2HANGUL.update(rows)


def _hira(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def transliterate(kana: str) -> str:
    """가나 → 한글 표기 (외래어 표기법 간이판: ン→ㄴ, ッ→ㅅ, 장음 생략)."""
    if not _KANA2HANGUL:
        _init_translit()
    s, out, i = _hira(kana), [], 0
    while i < len(s):
        two, one = s[i:i + 2], s[i]
        if two in _KANA2HANGUL:
            out.append(_KANA2HANGUL[two])
            i += 2
            continue
        if one in ("ん", "っ") and out:
            last = out[-1]
            code = ord(last) - 0xAC00
            if 0 <= code < 11172 and code % 28 == 0:
                out[-1] = chr(ord(last) + (4 if one == "ん" else 19))
            i += 1
            continue
        if one in ("ー", "ぁ", "ぃ", "ぅ", "ぇ", "ぉ", "ゃ", "ゅ", "ょ"):
            i += 1
            continue
        out.append(_KANA2HANGUL.get(one, one))
        i += 1
    return "".join(out)


@dataclass
class W:
    surface: str
    pos1: str
    pos2: str
    ctype: str
    cform: str
    lemma: str
    base: str
    kana: str
    start: int
    end: int
    goshu: str = ""
    pos3: str = ""

    @property
    def keys(self) -> set[str]:
        return {self.base, self.lemma.split("-")[0]}


@dataclass
class Base:
    morphs: list[tuple[str, str]]
    cand: Candidate
    verb: bool = False          # 동사처럼 활용 (ㄴ다 / 는)


@dataclass
class Seg:
    start: int
    end: int
    bases: list[Base]
    suffixes: list[list[list[tuple[str, str]]]] = field(default_factory=list)  # 뒤에 붙는 조사 후보들
    kind: str = "word"
    is_noun: bool = False
    pred: "Pred | None" = None
    space_before: bool = True
    word: W | None = None


@dataclass
class Pred:
    ops: list[list[str]] = field(default_factory=list)
    past: bool = False
    neg: bool = False
    polite: bool = False
    presum: bool = False
    mood: str = "decl"
    ec: list[str] | None = None
    attr: bool = False
    nominal: bool = False
    extra: str = ""
    last_cform: str = ""


class JaToKo:
    def __init__(self, tagger, kiwi, mode: str = "literal", max_cands: int = 5):
        self.tagger = tagger
        self.kiwi = kiwi
        self.mode = mode
        self.max = max_cands

    # ─────────────────────────────── 한국어 사전 확인 / 생성
    @lru_cache(maxsize=50000)  # noqa: B019
    def known_ko(self, word: str) -> bool:
        toks = self.kiwi.tokenize(word)
        return len(toks) == 1 and toks[0].form == word and toks[0].tag in ("NNG", "NNP", "XR", "NNB", "MAG", "NR")

    def join(self, morphs: list[tuple[str, str]]) -> str:
        parts, cur = [], []
        for m in morphs:
            if m == SP:
                if cur:
                    parts.append(cur)
                cur = []
            else:
                cur.append(m)
        if cur:
            parts.append(cur)
        out = []
        for p in parts:
            try:
                out.append(self.kiwi.join(p))
            except Exception:  # noqa: BLE001
                out.append("".join(f for f, _ in p))
        return " ".join(out)

    # ─────────────────────────────── 체언 후보
    def noun_bases(self, w: W) -> list[Base]:
        ai = []
        for key in dict.fromkeys([w.base, w.lemma.split("-")[0], w.surface]):
            ai.extend(e for e in aidict.lookup_ja(key) if e not in ai)
        ai.sort(key=lambda e: e.ko_pos == "NNB")  # 의존명사(명, 개 …)는 뒤로
        ai_b = [Base([(e.ko_stem, e.ko_pos if not e.ko_pos.startswith("V") else "NNG")],
                     Candidate(e.ko, "ai", lemma=w.base, note=e.note, hanja=e.hanja))
                for e in ai if not e.ko_pos.startswith("V")]
        # 한국어기초사전: 이 일본어를 대역어로 갖는 한국어 체언 (等級 순)
        kr = [x for key in dict.fromkeys([w.base, w.lemma.split("-")[0], w.surface]) for x in krdict.reverse(key)]
        kr_b = [Base([(x.stem, x.pos)], Candidate(x.lemma, "krdict", lemma=w.base, note=x.note,
                                                  hanja=",".join(x.hanja)))
                for x in kr if not x.pos.startswith("V")]
        shin = hanja.to_shinjitai(w.surface)
        known, unknown = [], []
        if hanja.is_all_kanji(w.surface):
            for r in hanja.word_readings(w.surface, limit=6):
                in_kr = any(shin in x.hanja for x in krdict.lookup(r, "NNG"))   # 기초사전 원어로 확인
                k = in_kr or self.known_ko(r) or any(e.ko == r for e in ai)
                b = Base([(r, "NNG")], Candidate(r, "hanja", lemma=w.surface, reading=w.kana, hanja=w.surface,
                                                  note="같은 한자어" if k else "한자음 직역 (한국어 사전 미확인)"))
                (known if k else unknown).append(b)
        ai_b = ai_b + kr_b
        native = w.goshu in ("和", "外", "混") or len(w.surface) == 1
        if self.mode == "meaning" or (native and ai_b):
            order = ai_b + known + unknown   # 훈독 고유어(私, 部屋 …)는 뜻 먼저
        else:
            order = known + ai_b + unknown   # 한자어는 같은 한자음이 먼저
        if not order:
            if hanja.is_all_kanji(w.surface[:1]) and w.goshu == "漢" or hanja.is_all_kanji(w.surface):
                h = hanja.to_hangul(w.surface)
                order = [Base([(h, "NNG")], Candidate(h, "hanja", hanja=w.surface, note="한자 부분만 음독"))]
            else:
                t = transliterate(w.kana or w.surface)
                order = [Base([(t, "NNG")], Candidate(t, "translit", lemma=w.surface, note="가나 음역"))]
        seen, out = set(), []
        for b in order:
            if b.cand.text not in seen:
                seen.add(b.cand.text)
                out.append(b)
        return out[: self.max]

    def verb_bases(self, w: W) -> list[Base]:
        out = []
        keys = dict.fromkeys([w.base, w.lemma.split("-")[0]])
        for key in keys:
            for e in aidict.lookup_ja(key):
                if e.ko_pos.startswith("V"):
                    tag = "VV" if e.ko_pos == "VV" else "VA"
                    out.append(Base([(e.ko_stem, tag)], Candidate(e.ko, "ai", lemma=w.base, note=e.note),
                                    verb=(tag == "VV")))
        for key in keys:
            for x in krdict.reverse(key):
                if x.pos in ("VV", "VA"):
                    out.append(Base([(x.stem, x.pos)], Candidate(x.lemma, "krdict", lemma=w.base, note=x.note),
                                    verb=(x.pos == "VV")))
        if not out:
            out.append(Base([(f"〔{w.base}〕", "NNG"), ("하", "XSV")],
                            Candidate(f"〔{w.base}〕하다", "keep", lemma=w.base, note="사전에 없는 용언"), verb=True))
        seen, res = set(), []
        for b in out:
            if b.cand.text not in seen:
                seen.add(b.cand.text)
                res.append(b)
        return res[: self.max]

    # ─────────────────────────────── 메인
    def translate(self, text: str) -> list[Phrase]:
        words: list[W] = []
        pos = 0
        for m in self.tagger(text):
            f = m.feature
            s = text.find(m.surface, pos)
            if s < 0:
                s = pos
            e = s + len(m.surface)
            pos = e
            words.append(W(m.surface, f.pos1, f.pos2 or "", f.cType or "", f.cForm or "",
                           f.lemma or m.surface, f.orthBase or m.surface, f.kana or "", s, e,
                           f.goshu or "", f.pos3 or ""))
        words = self._merge_compound_particles(self._merge_neg_copula(words))
        segs: list[Seg] = []
        cur: Seg | None = None

        def flush():
            nonlocal cur
            if cur is not None:
                segs.append(cur)
            cur = None

        for i, w in enumerate(words):
            nxt = words[i + 1] if i + 1 < len(words) else None
            prev = words[i - 1] if i > 0 else None
            p1, p2 = w.pos1, w.pos2
            gap = prev is not None and prev.end != w.start  # 원문 띄어쓰기

            # ── 문장 부호
            if p1 in ("補助記号", "空白"):
                flush()
                sym = G.JA_PUNCT.get(w.surface, w.surface)
                if sym.strip():
                    segs.append(Seg(w.start, w.end, [Base([], Candidate(sym, "keep"))], kind="punct",
                                    space_before=False))
                continue

            # ── 서술어에 붙는 요소
            if cur is not None and cur.pred is not None and self._attach_pred(cur, w, prev, nxt):
                cur.end = w.end
                if w.cform and w.cform != "*":
                    cur.pred.last_cform = w.cform
                continue

            # ── 체언 + する / だ・です
            if cur is not None and cur.is_noun and not cur.suffixes:
                if p1 == "動詞" and w.lemma in ("為る", "する") or w.base in ("する", "出来る", "できる") and p1 == "動詞":
                    self._to_pred(cur, "XSV" if w.base == "する" else "potential")
                    self._apply_cform(cur, w)
                    cur.end = w.end
                    continue
                if p1 == "助動詞" and w.base == "ではない":
                    self._to_pred(cur, "VCP")
                    cur.pred.neg = True
                    cur.end = w.end
                    continue
                if p1 == "助動詞" and w.base in ("だ", "です"):
                    is_na = cur.word is not None and (cur.word.pos1 == "形状詞" or (
                        cur.word.pos3 == "形状詞可能" and w.surface in ("な", "に")))
                    self._to_pred(cur, "XSA" if is_na else "VCP")
                    if w.base == "です":
                        cur.pred.polite = True
                    self._copula_cform(cur, w, is_na)
                    cur.end = w.end
                    continue
                aux = next((G.JA_STEM_AUX[k] for k in w.keys if k in G.JA_STEM_AUX), None)
                if aux and p1 in ("動詞", "接尾辞", "形容詞") and w.pos2 in ("非自立可能", "形容詞的"):
                    is_na = cur.word is not None and (cur.word.pos1 == "形状詞" or cur.word.pos3 == "形状詞可能")
                    self._to_pred(cur, "XSA" if is_na else "VCP")   # 静かすぎる → 너무 조용하다
                    cur.pred.ops.append([aux])
                    self._apply_cform(cur, w)
                    cur.end = w.end
                    continue
                if p1 == "助動詞" and w.base in ("らしい", "みたい"):
                    self._to_pred(cur, "VCP")
                    cur.pred.presum = True
                    cur.end = w.end
                    continue

            # ── 조사
            if p1 == "助詞":
                if cur is not None and cur.is_noun:
                    if p2 == "準体助詞":
                        cur.suffixes.append([[SP, ("것", "NNB")]])
                    else:
                        cur.suffixes.append(self._particle(w))
                    cur.end = w.end
                    continue
                if cur is not None and cur.pred is not None and p2 == "準体助詞":
                    cur.pred.attr = True
                    cur.pred.nominal = True
                    cur.is_noun = True
                    cur.end = w.end
                    continue
                flush()
                alts = self._particle(w)
                segs.append(Seg(w.start, w.end, [Base(a, Candidate(self.join(a), "grammar")) for a in alts],
                                kind="grammar", space_before=False))
                continue

            # ── 접미사 (さん, たち, 的 …) → 앞말에 붙여 쓴다
            if p1 == "接尾辞" and cur is not None and not cur.suffixes and cur.pred is None:
                ko = JA_SUFFIX.get(w.surface)
                alts = [[(ko, "XSN")]] if ko else [b.morphs for b in self.noun_bases(w)]
                cur.suffixes.append(alts)
                cur.end = w.end
                continue

            # ── 새 내용어 (연체형 서술어 + 체언 → 관형형: 読む本 → 읽는 책)
            if cur is not None and cur.pred is not None and not cur.pred.ec and p1 in ("名詞", "代名詞") \
                    and cur.pred.last_cform.startswith("連体形") and cur.pred.mood == "decl":
                cur.pred.attr = True
            # 형용사 연용형이 뒤 술어를 꾸밈: 早く寝た → 빠르게 잤다
            if cur is not None and cur.pred is not None and cur.word is not None and cur.word.pos1 == "形容詞" \
                    and cur.pred.last_cform == "連用形-一般" and not cur.pred.ec and not cur.pred.neg \
                    and not cur.pred.ops and p1 in ("動詞", "形容詞", "副詞", "形状詞"):
                cur.pred.ec = ["게"]
            flush()
            if p1 in ("名詞", "代名詞", "形状詞", "接頭辞", "接尾辞"):
                bases = self.noun_bases(w)
                if p1 == "形状詞":
                    va = [Base([(e.ko_stem[:-1], "XR")] if e.ko_stem.endswith("하") else [(e.ko_stem, "VA")],
                                Candidate(e.ko, "ai", lemma=w.base, note=e.note))
                          for e in aidict.lookup_ja(w.base) if e.ko_pos == "VA"]
                    if va:
                        hj = [b for b in bases if b.cand.source == "hanja" and hanja.is_all_kanji(w.surface)]
                        bases = (hj + va) if (w.goshu == "漢" and self.mode == "literal") else (va + hj)
                # 복합어: 접두사 뒤, 또는 한 글자 한자어 성분(日本+語, 外国+人)은 붙여 쓴다
                compound = prev is not None and not gap and segs and segs[-1].is_noun \
                    and not segs[-1].suffixes and segs[-1].pred is None \
                    and (prev.pos1 == "接頭辞" or (prev.pos1 == "名詞" and len(w.surface) == 1 and w.goshu == "漢"))
                cur = Seg(w.start, w.end, bases[: self.max], is_noun=True, word=w,
                          space_before=not compound)
                continue
            if p1 == "動詞":
                cur = Seg(w.start, w.end, self.verb_bases(w), pred=Pred(), word=w)
                self._apply_cform(cur, w)
                continue
            if p1 == "形容詞":
                cur = Seg(w.start, w.end, self.verb_bases(w), pred=Pred(), word=w)
                self._apply_cform(cur, w)
                continue
            if p1 in ("副詞", "連体詞", "接続詞", "感動詞"):
                bases = []
                for e in aidict.lookup_ja(w.base):
                    bases.append(Base([(e.ko_stem, e.ko_pos if e.ko_pos in ("MAG", "MAJ", "MM", "IC") else "MAG")],
                                      Candidate(e.ko, "ai", lemma=w.base, note=e.note)))
                if not bases or hanja.is_all_kanji(w.surface):
                    bases += self.noun_bases(w)
                cur = Seg(w.start, w.end, bases[: self.max], word=w)
                continue
            # 기타
            cur = Seg(w.start, w.end, [Base([(w.surface, "SW")], Candidate(w.surface, "keep"))], word=w)
        flush()
        return [self._phrase(text, s) for s in segs]

    # ─────────────────────────────── 서술어 처리
    def _to_pred(self, seg: Seg, kind: str):
        new = []
        for b in seg.bases:
            m = list(b.morphs)
            if kind == "XSV":
                new.append(Base(m + [("하", "XSV")], b.cand, verb=True))
            elif kind == "XSA":
                if m and m[-1][1] == "VA":       # みたい → 같다 (이미 형용사 어간)
                    new.append(Base(m, b.cand))
                else:                            # 静か → 조용 + 하다
                    new.append(Base(m + [("하", "XSA")], b.cand))
            elif kind == "potential":
                new.append(Base(m + [("하", "XSV")], b.cand, verb=True))
            else:
                new.append(Base(m + [("이", "VCP")], b.cand))
        if kind == "XSV" and seg.word is not None:
            # 怪我する → 다치다, 用意する → 차리다 (AI 사전의 용언 대응어)
            ai_v = [Base([(e.ko_stem, "VV")], Candidate(e.ko, "ai", lemma=seg.word.base + "する", note=e.note),
                         verb=True)
                    for e in aidict.lookup_ja(seg.word.base) if e.ko_pos == "VV"]
            ai_v += [Base([(x.stem, "VV")], Candidate(x.lemma, "krdict", lemma=seg.word.base + "する", note=x.note),
                          verb=True)
                     for x in krdict.reverse(seg.word.base) if x.pos == "VV"]
            # 순위: (한자어이고 직역 모드면) 한국어에 있는 같은 한자어 → AI 용언 → 나머지
            known = [b for b in new if b.cand.source == "hanja" and b.cand.note == "같은 한자어"]
            rest = [b for b in new if b not in known]
            if seg.word.goshu == "漢" and self.mode == "literal":
                new = known + ai_v + rest
            else:
                new = ai_v + known + rest
            new = new[: self.max]
        seg.bases = new
        seg.is_noun = False
        seg.pred = Pred()
        if kind == "potential":
            seg.pred.ops.append(["potential"])

    def _apply_cform(self, seg: Seg, w: W):
        cf = w.cform
        seg.pred.last_cform = cf
        if cf.startswith("命令形"):
            seg.pred.mood = "imp"
        elif cf.startswith("意志推量形"):
            seg.pred.mood = "vol"
        elif cf.startswith("仮定形"):
            seg.pred.ec = ["면"]

    def _copula_cform(self, seg: Seg, w: W, is_na: bool):
        cf = w.cform
        p = seg.pred
        if cf.startswith("連体形"):
            p.attr = True
        elif cf.startswith("連用形-ニ"):
            p.ec = ["게"]
        elif cf.startswith("連用形"):
            p.ec = ["고", "어서"] if w.surface == "で" else None
            if w.surface in ("でし", "だっ"):
                pass
        elif cf.startswith("仮定形"):
            p.ec = ["면"]
        elif cf.startswith("意志推量形"):
            p.presum = True

    def _attach_pred(self, seg: Seg, w: W, prev: W | None, nxt: W | None) -> bool:
        p = seg.pred
        p1, base = w.pos1, w.base
        if p1 == "助動詞" and "た" in w.keys:
            base = "た"
        if p1 == "助動詞" and "ず" in w.keys:
            base = "ぬ"
        if p1 == "助動詞":
            if base == "ます":
                p.polite = True
                if w.cform.startswith("意志推量形"):
                    p.mood = "vol"
                elif w.cform.startswith("命令形"):
                    p.mood = "imp"
                return True
            if base == "です":
                p.polite = True
                if w.cform.startswith("意志推量形"):
                    p.presum = True
                return True
            if base == "た":
                p.past = True
                if w.cform.startswith("仮定形"):
                    p.ec = ["면"]
                return True
            if base in ("ない", "ぬ", "ん"):
                p.neg = True
                if w.cform.startswith("仮定形"):
                    p.ec = ["면"]
                return True
            if base == "たい":
                p.ops.append(["want"])
                return True
            if base in ("れる", "られる"):
                if self._swap_xsv(seg, "되"):
                    return True
                p.ops.append(["passive"])
                return True
            if base in ("せる", "させる"):
                if self._swap_xsv(seg, "시키"):
                    return True
                p.ops.append(["causative"])
                return True
            if base in ("う", "よう"):
                p.mood = "vol"
                return True
            if base in ("だ",) and w.cform.startswith("意志推量形"):
                p.presum = True
                return True
            if base in ("らしい", "ようだ", "みたい", "そうだ", "よう"):
                p.presum = True
                return True
            if base == "だ" and w.cform.startswith("連体形") and p.attr:
                return True
            return False
        aux = next((G.JA_STEM_AUX[k] for k in w.keys if k in G.JA_STEM_AUX), None)
        if aux and p1 in ("動詞", "接尾辞", "形容詞") and w.pos2 in ("非自立可能", "形容詞的") and prev is not None                 and prev.cform.startswith(("連用形", "語幹")):
            p.ops.append([aux])            # 食べすぎる → 너무 먹다, 読みやすい → 읽기 쉽다
            self._apply_cform(seg, w)
            return True
        if p1 == "形容詞" and w.pos2 == "非自立可能" and base in ("ない", "無い"):
            p.neg = True
            if w.cform.startswith("仮定形"):
                p.ec = ["면"]
            return True
        if p1 == "動詞" and w.pos2 == "非自立可能" and prev is not None and prev.surface in ("て", "で"):
            op = G.JA_TE_AUX.get(base) or G.JA_TE_AUX.get(w.lemma.split("-")[0])
            if op:
                p.ec = None
                p.ops.append([op])
                if base in ("くださる", "下さる") and w.cform.startswith("命令形"):
                    p.mood = "imp"
                    p.polite = True
                else:
                    self._apply_cform(seg, w)
                return True
        if p1 == "助詞":
            if w.pos2 == "接続助詞":
                if w.surface in ("て", "で") and nxt is not None and nxt.pos1 == "動詞" and nxt.pos2 == "非自立可能":
                    p.ec = ["어"]
                    return True
                alts = G.JA_CONJ.get(w.surface)
                if alts:
                    if w.surface in ("て", "で") and nxt is not None and nxt.surface == "も":
                        alts = ["어도"]
                    p.ec = list(alts)
                    return True
            if w.pos2 == "係助詞" and w.surface == "も" and p.ec and p.ec[0] in ("어서", "어도"):
                p.ec = ["어도"]
                return True
            if w.pos2 == "終助詞":
                if w.surface in ("か", "の") and nxt is None or w.surface == "か":
                    p.mood = "q"
                    return True
                if w.surface == "ね":
                    p.extra = "ね"
                    return True
                if w.surface in ("よ", "な", "わ", "ぞ", "ぜ", "さ"):
                    return True
            if w.pos2 == "準体助詞":
                return False
        return False

    @staticmethod
    def _merge_compound_particles(words: list[W]) -> list[W]:
        """に+つい+て → 합성 조사 'について' (→ 에 대해서). 긴 패턴부터 맞춘다."""
        out: list[W] = []
        i = 0
        pats = sorted(G.JA_COMPOUND, key=len, reverse=True)
        while i < len(words):
            hit = None
            if words[i].pos1 == "助詞":
                for pat in pats:
                    seg = words[i:i + len(pat)]
                    if len(seg) == len(pat) and tuple(w.surface for w in seg) == pat:
                        hit = pat
                        break
            if hit:
                name = G.JA_COMPOUND[hit][0]
                out.append(W(name, "助詞", "複合助詞", "", "", name, name, "", words[i].start,
                             words[i + len(hit) - 1].end, "和", ""))
                i += len(hit)
                continue
            out.append(words[i])
            i += 1
        return out

    @staticmethod
    def _merge_neg_copula(words: list[W]) -> list[W]:
        """명사 + で/じゃ + (は) + ある/ない → 합성 토큰 'ではない' (→ 이/가 아니다)."""
        out: list[W] = []
        i = 0
        while i < len(words):
            w = words[i]
            prev_noun = out and out[-1].pos1 in ("名詞", "代名詞", "形状詞", "接尾辞")
            if prev_noun and w.surface in ("で", "じゃ") and w.pos1 in ("助詞", "助動詞"):
                j = i + 1
                if j < len(words) and words[j].surface == "は":
                    j += 1
                if j < len(words) and words[j].base in ("ある", "ない") and words[j].pos1 in ("動詞", "形容詞"):
                    last = words[j]
                    out.append(W("".join(x.surface for x in words[i:j + 1]), "助動詞", "", "", last.cform,
                                 "ではない", "ではない", "", w.start, last.end, "和", ""))
                    i = j + 1
                    continue
            out.append(w)
            i += 1
        return out

    def _swap_xsv(self, seg: Seg, new_stem: str) -> bool:
        changed = False
        for b in seg.bases:
            if b.morphs and b.morphs[-1] == ("하", "XSV"):
                b.morphs[-1] = (new_stem, "XSV")
                changed = True
        return changed

    def _particle(self, w: W) -> list[list[tuple[str, str]]]:
        if w.pos2 == "複合助詞":
            return next([list(m) for m in v] for _, (name, v) in G.JA_COMPOUND.items() if name == w.surface)
        key = f"{w.surface}/{w.pos2}"
        if key in G.JA_PARTICLE:
            return [[m] for m in G.JA_PARTICLE[key]]
        for k, v in G.JA_PARTICLE.items():
            if k.split("/")[0] == w.surface:
                return [[m] for m in v]
        if w.pos2 == "接続助詞" and w.surface in G.JA_CONJ:
            return [[(e, "EC")] for e in G.JA_CONJ[w.surface]]
        return [[(f"〔{w.surface}〕", "SW")]]

    # ─────────────────────────────── 어미 생성
    def _pred_morphs(self, b: Base, p: Pred, ops: tuple[str, ...], ec: str | None) -> list[tuple[str, str]]:
        m = list(b.morphs)
        verb = b.verb
        copula = bool(m) and m[-1][1] == "VCP"
        prefix = [G.KO_OP_PREFIX[op] for op in ops if op in G.KO_OP_PREFIX]
        if prefix:  # 〜すぎる → 너무 〜, 〜続ける → 계속 〜
            if copula:
                m = m[:-1] + [("이", "VCP")]
            pre: list[tuple[str, str]] = []
            for adv in prefix:
                pre += [(adv, "MAG"), SP]
            m = pre + m
        for op in ops:
            if op in G.KO_OP_PREFIX:
                continue
            if op == "potential" and m and m[-1] == ("하", "XSV"):
                m = m[:-1] + [("하", "XSV")]
            m += G.KO_OP_MORPHS.get(op, [])
            if op in G.KO_OP_ADJ:
                verb = False
            elif op in ("completive", "try", "prepare", "go", "come", "give", "give_out", "receive",
                        "passive", "causative"):
                verb = True
            copula = False
        if p.neg:
            if copula:
                m = m[:-1] + [("이", "JKC"), SP, ("아니", "VCN")]
                copula = False
                verb = False
            else:
                m += [("지", "EC"), SP, ("않", "VX")]
        if p.nominal or p.attr:
            if p.past:
                m += [("ᆫ", "ETM")] if verb else [("었", "EP"), ("던", "ETM")]
            elif verb or (m and m[-1][0] in ("있", "없")):
                m += [("는", "ETM")]
            else:
                m += [("ᆫ", "ETM")]
            if p.nominal:
                m += [SP, ("것", "NNB")]
            return m
        if ec:
            if p.past and ec not in ("어서", "고", "어", "게", "러", "면서"):
                m += [("었", "EP")]
            m += [(ec, "EC")]
            return m
        if p.past:
            m += [("었", "EP")]
        if p.presum:
            m += [("겠", "EP")]
        if p.mood == "imp":
            m += [("세요", "EF")] if p.polite else [("어라", "EF")]
        elif p.mood == "vol":
            m += [("ᆸ시다", "EF")] if p.polite else [("자", "EF")]
        elif p.mood == "q":
            m += [("ᆸ니까", "EF")] if p.polite else [("니", "EF")]
        elif p.extra == "ね":
            m += [("네요", "EF")] if p.polite else [("네", "EF")]
        elif p.polite:
            m += [("ᆸ니다", "EF")]
        elif verb and not p.past and not p.presum and not copula:
            m += [("ᆫ다", "EF")]
        else:
            m += [("다", "EF")]
        return m

    def _phrase(self, text: str, s: Seg) -> Phrase:
        cands: list[Candidate] = []
        seen = set()
        suffix_choices = list(itertools.product(*s.suffixes)) if s.suffixes else [()]
        if s.pred is not None and not s.is_noun or (s.pred is not None and s.pred.nominal):
            p = s.pred
            ops_choices = list(itertools.product(*p.ops)) if p.ops else [()]
            ec_choices = p.ec or [None]
            combos = itertools.product(s.bases, ops_choices, ec_choices, suffix_choices)
            for b, ops, ec, suf in combos:
                m = self._pred_morphs(b, p, ops, ec)
                for part in suf:
                    m = m + list(part)
                t = self.join(m)
                if t not in seen:
                    seen.add(t)
                    cands.append(Candidate(t, b.cand.source, lemma=b.cand.lemma, reading=b.cand.reading,
                                           note=b.cand.note, hanja=b.cand.hanja))
                if len(cands) >= self.max:
                    break
        else:
            for b, suf in itertools.product(s.bases, suffix_choices):
                m = list(b.morphs)
                for part in suf:
                    m += list(part)
                t = self.join(m) if m else b.cand.text
                if t not in seen:
                    seen.add(t)
                    cands.append(Candidate(t, b.cand.source, lemma=b.cand.lemma, reading=b.cand.reading,
                                           note=b.cand.note, hanja=b.cand.hanja))
                if len(cands) >= self.max:
                    break
        return Phrase(text[s.start:s.end], cands, s.kind, space_before=s.space_before)
