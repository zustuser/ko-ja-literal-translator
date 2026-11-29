"""한국어 → 일본어 직역 엔진.

1) Kiwi 로 형태소 분석
2) 체언: AI 사전(의미) + 한자음 역색인(같은 한자어원)으로 후보 생성 — 동음이의어는 전부 후보
3) 용언: 어간 + 선어말/연결/종결/전성 어미 + 보조 용언을 모아 일본어 활용형으로 실현
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from . import aidict, grammar as G, hanja, jmdict, krdict
from .jconj import JWord, derive, normalize_class, realize
from .result import Candidate, Phrase

NOUNISH = {"NNG", "NNP", "NNB", "NP", "NR", "XR", "SN", "SL", "SH", "XPN"}
PRED_STEMS = {"VV", "VA", "VX", "VCN"}
HANGUL = lambda s: bool(s) and all("가" <= c <= "힣" for c in s)  # noqa: E731


@dataclass
class Tok:
    form: str
    tag: str
    start: int
    end: int


@dataclass
class NounCand:
    text: str
    pos: list[str]
    cand: Candidate


@dataclass
class Seg:
    """출력 조각. 체언 조각은 뒤에 하다/이다가 오면 용언 어간으로 바뀐다."""
    src_start: int
    src_end: int
    cands: list[Candidate]
    kind: str = "word"
    nouns: list[NounCand] | None = None
    form: str = ""
    tag: str = ""


@dataclass
class Pred:
    start: int
    end: int
    bases: list[tuple[JWord, Candidate]]
    ops: list[list[str]] = field(default_factory=list)
    past: bool = False
    presum: bool = False
    honor: bool = False
    neg: bool = False
    polite: bool = False
    mood: str = "decl"
    extra: str = ""
    pending_ec: str | None = None


def _cls_for_exp(ja: str, pos: str) -> str:
    c = normalize_class(pos, ja)
    if c == "n" and ja.endswith("ない"):
        return "adj-i"
    return c


def ai_jword(ja: str, pos: str) -> JWord:
    """AI 사전 용언 항목 → JWord. 'vs'(명사+する) 항목은 する를 붙인다 (用意 → 用意する)."""
    if pos in ("vs", "vs-c") and not ja.endswith("する"):
        return JWord(ja + "する", "vs-i")
    return JWord(ja, _cls_for_exp(ja, pos))


class KoToJa:
    def __init__(self, kiwi, mode: str = "literal", max_cands: int = 5):
        self.kiwi = kiwi
        self.mode = mode
        self.max = max_cands

    # ───────────────────────────────────────── 후보 생성
    def noun_cands(self, form: str, tag: str, next_tag: str = "") -> list[NounCand]:
        ai = aidict.lookup_ko(form, tag)
        kr = krdict.lookup(form, tag) if HANGUL(form) else ()
        # 원어 한자 순서: AI 사전 → 한국어기초사전(등급·동형어 순)
        hanja_order: list[str] = []
        for h in [hanja.to_shinjitai(e.hanja) for e in ai if e.hanja and hanja.is_all_kanji(e.hanja)] + \
                [h for s in kr for h in s.hanja]:
            if h not in hanja_order:
                hanja_order.append(h)
        ai_hanja = set(hanja_order)
        ai_c = [
            NounCand(e.ja, [e.ja_pos], Candidate(e.ja, "ai", lemma=e.ja, note=e.note, hanja=e.hanja))
            for e in ai
        ]
        kr_c = [NounCand(s.ja, list(s.ja_pos), Candidate(s.ja, "krdict", lemma=s.ja, note=s.note,
                                                       hanja=",".join(s.hanja)))
                for s in krdict.ja_words(form, tag)]
        native = (bool(ai) and not any(e.hanja for e in ai)) or (not ai and bool(kr) and not ai_hanja)
        hj: list[NounCand] = []
        lookup = HANGUL(form) and not ((ai or kr_c) and tag in ("NP", "NR", "NNB", "MM"))
        if lookup:
            all_ents = list(jmdict.by_hangul(form))
            ents = all_ents
            if len(form) == 1 or tag == "NNP":  # 한 글자 한자어·고유명사는 잡음이 많아 흔한 말만
                ents = [e for e in ents if e.common and not e.uk][:3]
            if native:  # 고유어: 한 글자 동음 한자어만 최대 2개 덧붙인다 (배→倍, 눈→…)
                ents = [e for e in ents if e.common and not e.uk][:2] if len(form) == 1 else []
            # 사전이 짚은 원어 한자는 거르기와 상관없이 항상 넣는다
            ents += [e for e in all_ents if e.form in ai_hanja and e not in ents]

            def score(e):
                pos_ok = ((next_tag == "XSV" and e.is_suru) or (next_tag == "XSA" and e.is_na)
                          or next_tag not in ("XSV", "XSA"))
                return (e.form not in ai_hanja, not e.common, e.uk, not pos_ok, e.rank, e.id)

            seen = set()
            for e in sorted(ents, key=score):
                if e.form in seen:
                    continue
                seen.add(e.form)
                hj.append(NounCand(e.form, e.pos, Candidate(
                    e.form, "hanja", lemma=e.form, reading=e.reading, gloss=e.gloss, hanja=e.form,
                    note="같은 한자어" + ("" if e.common else " (드묾)"))))
        raw = [NounCand(h, ["n"], Candidate(h, "hanja-raw", hanja=h, note="한국 한자어 그대로 (일본어 사전에 없음)"))
               for h in hanja_order if h not in {n.text for n in hj}]
        if self.mode == "meaning":
            order = ai_c + kr_c + hj + raw
        elif native:
            order = ai_c + kr_c + hj   # 고유어: 뜻 먼저, 우연히 음이 같은 한자어는 뒤로
        else:
            # 한자어: 같은 한자어원(사전이 짚은 원어 한자 → 그 밖의 동음 한자어)이 먼저
            first = sorted((n for n in hj if n.text in ai_hanja), key=lambda n: hanja_order.index(n.text))
            rest = [n for n in hj if n.text not in ai_hanja]
            order = first + ai_c + kr_c + raw + rest if ai_hanja else hj + ai_c + kr_c
        out, seen = [], set()
        for n in order:
            if n.text not in seen:
                seen.add(n.text)
                out.append(n)
        if not out:
            if tag in ("SN", "SL", "SH"):
                out = [NounCand(form, ["n"], Candidate(form, "keep"))]
            else:
                out = [NounCand(f"〔{form}〕", ["n"], Candidate(f"〔{form}〕", "keep", note="사전에 없음"))]
        return out[: self.max]

    @staticmethod
    def kr_verbs(stem: str, tag: str, skip: set[str]) -> list[tuple[JWord, Candidate]]:
        """한국어기초사전 일본어 대역어 중 용언으로 활용할 수 있는 것 (燃焼 → 燃焼する)."""
        out = []
        for s in krdict.ja_words(stem, tag):
            pos = list(s.ja_pos)
            cls = normalize_class(pos, s.ja)
            if cls.startswith(("v1", "v5", "vk", "vs", "vz")) or cls in ("adj-i", "adj-ix", "adj-na"):
                w = JWord(s.ja, cls)
            elif "vs" in pos:
                w = JWord(s.ja + "する", "vs-i")
            else:
                continue  # 부사·명사뿐인 대역어는 용언으로 쓰지 않는다
            if w.text not in skip:
                skip.add(w.text)
                out.append((w, Candidate(s.ja, "krdict", lemma=s.ja, note=s.note, hanja=",".join(s.hanja))))
        return out

    def verb_bases(self, stem: str, tag: str) -> list[tuple[JWord, Candidate]]:
        out = []
        for e in aidict.lookup_ko(stem, tag):
            out.append((ai_jword(e.ja, e.ja_pos),
                        Candidate(e.ja, "ai", lemma=e.ja, note=e.note, hanja=e.hanja)))
        out += self.kr_verbs(stem, tag, {w.text for w, _ in out})
        if not out and stem.endswith("하") and len(stem) > 1:
            for n in self.noun_cands(stem[:-1], "NNG", "XSV"):
                out.append((JWord(n.text + "する", "vs-i"), n.cand))
        if not out:
            out.append((JWord(f"〔{stem}〕する", "vs-i"),
                        Candidate(f"〔{stem}다〕", "keep", note="사전에 없는 용언")))
        return out[: self.max]

    # ───────────────────────────────────────── 메인
    def translate(self, text: str) -> list[Phrase]:
        toks = []
        for t in self.kiwi.tokenize(text):
            toks.append(Tok(t.form, t.tag.split("-")[0], t.start, t.start + t.len))
        self.text = text
        out: list[Seg] = []
        pred: Pred | None = None
        pending_neg: str | None = None
        pending_adv: list[str] = []

        def close(form_override: str | None = None, attr_past: bool | None = None, suffix: str = ""):
            nonlocal pred
            if pred is None:
                return
            out.append(self._realize(pred, form_override, attr_past, suffix))
            pred = None

        def start_pred(start, end, bases):
            nonlocal pred, pending_neg, pending_adv
            pred = Pred(start, end, bases)
            for op in pending_adv:               # 너무 먹다 → 食べすぎる / あまりに食べる
                pred.ops.append([op, "none"])
            pending_adv = []
            if pending_neg == "neg":
                pred.neg = True
            elif pending_neg == "potneg":
                pred.ops.append(["potential"])
                pred.neg = True
            pending_neg = None

        i = 0
        while i < len(toks):
            t = toks[i]
            nxt = toks[i + 1] if i + 1 < len(toks) else None
            key = f"{t.form}/{t.tag}"

            # ── 열린 용언에 붙는 요소
            if pred is not None:
                if t.tag == "EP":
                    kind = G.KO_EP.get(t.form, "")
                    if kind in ("past", "honor_past"):
                        pred.past = True
                    if kind == "presum":
                        pred.presum = True
                    if kind.startswith("honor"):
                        pred.honor = True
                    pred.end = t.end
                    i += 1
                    continue
                if t.tag == "EC" and pred.pending_ec is None:
                    # 문장 끝의 연결 어미(먹었니?, 먹어?)는 종결로 처리
                    if (nxt is None or nxt.tag in ("SF",)) and t.form in G.KO_EF:
                        t = Tok(t.form, "EF", t.start, t.end)
                    else:
                        pred.pending_ec = t.form
                        pred.end = t.end
                        i += 1
                        continue
                if t.tag in ("VX", "VA", "VV") and pred.pending_ec is not None:
                    grp = G.EC_GROUP.get(pred.pending_ec)
                    ops = G.KO_AUX.get((grp, t.form)) if grp else None
                    if ops:
                        if ops == ["neg"]:
                            pred.neg = True
                        elif ops == ["potneg"]:
                            pred.ops.append(["potential"])
                            pred.neg = True
                        elif ops == ["prohibit"]:
                            pred.neg = True
                            pred.mood = "imp"
                        else:
                            pred.ops.append(ops)
                        pred.pending_ec = None
                        pred.end = t.end
                        i += 1
                        continue
                if t.tag == "EF":
                    pol, mood, extra = G.KO_EF.get(t.form, (False, "decl", ""))
                    pred.polite, pred.mood, pred.extra = pol, mood, extra
                    if mood == "decl" and nxt is not None and nxt.form == "?":
                        pred.mood = "q" if pol else "decl"
                    pred.end = t.end
                    if pred.pending_ec:
                        pred.pending_ec = None
                    close()
                    i += 1
                    continue
                if t.tag == "ETM":
                    # ㄹ 수 있다 / 없다
                    if t.form in ("ᆯ", "을") and nxt and nxt.form == "수" and i + 2 < len(toks) \
                            and toks[i + 2].form in ("있", "없"):
                        pred.ops.append(["can"])
                        if toks[i + 2].form == "없":
                            pred.neg = True
                        pred.end = toks[i + 2].end
                        i += 3
                        continue
                    # ㄹ 것이다 → 추측
                    if t.form in ("ᆯ", "을") and nxt and nxt.form in ("것", "거") and i + 2 < len(toks) \
                            and toks[i + 2].tag == "VCP":
                        pred.presum = True
                        pred.end = toks[i + 2].end
                        i += 3
                        continue
                    # ㄴ 적이 있다 → 경험
                    if t.form in ("ᆫ", "은") and nxt and nxt.form == "적" and i + 3 < len(toks) \
                            and toks[i + 3].form in ("있", "없"):
                        pred.ops.append(["experience"])
                        if toks[i + 3].form == "없":
                            pred.neg = True
                        pred.end = toks[i + 3].end
                        i += 4
                        continue
                    pred.end = t.end
                    close("attr", G.KO_ETM.get(t.form, False))
                    i += 1
                    continue
                if t.tag == "ETN" and t.form == "기" and nxt and nxt.form in G.KO_ETN_AUX:
                    # 읽기 쉽다 → 読みやすい, 내리기 시작하다 → 降り始める
                    pred.ops.append([G.KO_ETN_AUX[nxt.form]])
                    skip = 2 if nxt.form == "시작" and i + 2 < len(toks) and toks[i + 2].tag == "XSV" else 1
                    pred.end = toks[i + skip].end
                    i += 1 + skip
                    continue
                if t.tag == "ETN":
                    pred.end = t.end
                    close("attr", False, G.KO_ETN.get(t.form, "こと"))
                    i += 1
                    continue
                if t.tag == "JX" and t.form == "요":  # 먹고요
                    pred.end = t.end
                    i += 1
                    continue
                close()

            # ── 체언 + 하다/되다/이다 → 용언
            if t.tag in ("XSV", "XSA", "VCP") and out and out[-1].nouns is not None:
                noun = out.pop()
                bases = self._derived_bases(noun, t)
                start_pred(noun.src_start, t.end, bases)
                if t.tag == "XSV" and t.form == "되":
                    pred.ops.append(["passive"])
                if t.tag == "XSV" and t.form == "시키":
                    pred.ops.append(["causative"])
                i += 1
                continue
            if t.tag == "VCP":  # 체언 없이 이다
                start_pred(t.start, t.end, [(JWord("", "n"), Candidate("", "grammar"))])
                i += 1
                continue

            # ── 용언 어간
            if t.tag in PRED_STEMS or t.tag in ("XSV", "XSA"):
                if t.tag == "VCN":  # 아니다
                    start_pred(t.start, t.end, [(JWord("", "n"), Candidate("", "grammar"))])
                    pred.neg = True
                else:
                    start_pred(t.start, t.end, self.verb_bases(t.form, t.tag))
                i += 1
                continue

            # ── 부정 부사 (안/못) → 뒤 용언에 반영
            if t.tag == "MAG" and t.form in ("안", "못") and nxt and (
                    nxt.tag in PRED_STEMS or (nxt.tag in NOUNISH and i + 2 < len(toks)
                                              and toks[i + 2].tag in ("XSV", "XSA"))):
                pending_neg = "neg" if t.form == "안" else "potneg"
                out.append(Seg(t.start, t.end, [Candidate("", "grammar", note=f"부정 '{t.form}' → 뒤 술어에 반영")],
                               kind="grammar"))
                i += 1
                continue

            # ── 너무/계속 + 용언 → 〜すぎる/〜続ける (보조 성분으로 반영하는 후보가 기본)
            if t.tag == "MAG" and t.form in G.KO_ADV_OP and nxt and (
                    nxt.tag in PRED_STEMS or nxt.tag == "MAG" and nxt.form in ("안", "못") or (
                    nxt.tag in NOUNISH and i + 2 < len(toks) and toks[i + 2].tag in ("XSV", "XSA"))):
                op = G.KO_ADV_OP[t.form]
                aux = {"excess": "すぎる", "continue": "続ける"}[op]
                cands = [Candidate("", "grammar", note=f"'{t.form}' → 뒤 술어에 〜{aux}로 반영")]
                cands += [Candidate(e.ja, "ai", lemma=e.ja, note=e.note + " (〜" + aux + " 없이 쓸 때)")
                          for e in aidict.lookup_ko(t.form, t.tag)]
                out.append(Seg(t.start, t.end, cands[: self.max], kind="grammar"))
                pending_adv.append(op)
                i += 1
                continue

            # ── 체언
            if t.tag in NOUNISH:
                ncs = self.noun_cands(t.form, t.tag, nxt.tag if nxt else "")
                out.append(Seg(t.start, t.end, [n.cand for n in ncs], nouns=ncs, form=t.form, tag=t.tag))
                i += 1
                continue

            # ── 조사
            if t.tag.startswith("J"):
                ja = G.KO_PARTICLE.get(key)
                if t.tag == "JKC" and nxt and nxt.tag == "VCN":   # 학생이 아니다 → 学生ではない
                    ja = [""]
                cands = [Candidate(j, "grammar", lemma=t.form) for j in ja] if ja else \
                    [Candidate(f"〔{t.form}〕", "keep", note="대응 없는 조사")]
                out.append(Seg(t.start, t.end, cands, kind="grammar"))
                i += 1
                continue
            if t.tag in ("XSN",):
                ja = G.KO_SUFFIX.get(key)
                if ja:
                    out.append(Seg(t.start, t.end, [Candidate(j, "grammar") for j in ja], kind="grammar"))
                else:
                    ncs = self.noun_cands(t.form, "NNG")
                    out.append(Seg(t.start, t.end, [n.cand for n in ncs], nouns=ncs, form=t.form, tag=t.tag))
                i += 1
                continue

            # ── 수식언·독립언
            if t.tag in ("MAG", "MAJ", "MM", "IC"):
                ai = aidict.lookup_ko(t.form, t.tag)
                cands = [Candidate(e.ja, "ai", lemma=e.ja, note=e.note, hanja=e.hanja) for e in ai]
                cands += [Candidate(k.ja, "krdict", lemma=k.ja, note=k.note) for k in krdict.ja_words(t.form, t.tag)
                          if k.ja not in {c.text for c in cands}]
                if HANGUL(t.form) and t.tag in ("MAG", "IC"):
                    for n in self.noun_cands(t.form, "NNG"):
                        if n.cand.source != "keep" and n.text not in {c.text for c in cands}:
                            cands.append(n.cand)
                if not cands:
                    cands = [Candidate(f"〔{t.form}〕", "keep", note="사전에 없음")]
                out.append(Seg(t.start, t.end, cands[: self.max]))
                i += 1
                continue

            # ── 문장 부호 / 기타
            if t.tag.startswith("S"):
                out.append(Seg(t.start, t.end, [Candidate(G.KO_PUNCT.get(t.form, t.form), "keep")], kind="punct"))
            else:
                out.append(Seg(t.start, t.end, [Candidate(t.form, "keep")], kind="word"))
            i += 1
        close()
        return [Phrase(text[s.src_start:s.src_end], s.cands, s.kind) for s in out]

    # ───────────────────────────────────────── 하다/되다/이다 파생
    def _derived_bases(self, noun: Seg, t: Tok) -> list[tuple[JWord, Candidate]]:
        bases: list[tuple[JWord, Candidate]] = []
        whole: list[tuple[JWord, Candidate]] = []
        if t.tag in ("XSV", "XSA"):
            for e in aidict.lookup_ko(noun.form + t.form, "VV"):
                whole.append((ai_jword(e.ja, e.ja_pos),
                              Candidate(e.ja, "ai", lemma=e.ja, note=e.note, hanja=e.hanja)))
            whole += self.kr_verbs(noun.form + t.form, "VA" if t.tag == "XSA" else "VV", {w.text for w, _ in whole})
        for n in noun.nouns or []:
            if n.cand.source == "keep" and whole:
                continue
            if t.tag == "VCP":
                bases.append((JWord(n.text, "n"), n.cand))
            elif t.tag == "XSA":
                cls = normalize_class(n.pos, n.text)
                if cls not in ("adj-i", "adj-ix") and not cls.startswith("v"):
                    cls = "adj-na"
                bases.append((JWord(n.text, cls), n.cand))
            else:
                cls = normalize_class(n.pos, n.text)
                if cls.startswith(("v1", "v5", "vk")):     # AI 사전이 동사로 준 경우
                    bases.append((JWord(n.text, cls), n.cand))
                else:
                    bases.append((JWord(n.text + "する", "vs-i"), n.cand))
        hanja_first = any(b[1].source in ("hanja", "hanja-raw") for b in bases[:1])
        whole_native = bool(whole) and not any(c.hanja for _, c in whole)  # 조용하다 → 静か
        if self.mode == "meaning" or not hanja_first or whole_native:
            merged = whole + bases
        else:
            merged = bases + whole
        seen, res = set(), []
        for b in merged:
            if b[0].text not in seen:
                seen.add(b[0].text)
                res.append(b)
        return res[: self.max]

    # ───────────────────────────────────────── 실현
    def _realize(self, p: Pred, form_override, attr_past, suffix) -> Seg:
        cands: list[Candidate] = []
        seen = set()
        op_choices = list(itertools.product(*p.ops)) if p.ops else [()]
        for (w0, meta), ops in itertools.product(p.bases, op_choices):
            w = w0
            try:
                for op in ops:
                    w = derive(w, op)
                s = self._form(w, p, form_override, attr_past) + suffix
            except (ValueError, KeyError):
                s = w.text
            if s in seen:
                continue
            seen.add(s)
            note = meta.note
            if p.honor:
                note = (note + " · " if note else "") + "높임 '시' (직역에서 생략)"
            cands.append(Candidate(s, meta.source, lemma=meta.lemma or w0.text, reading=meta.reading,
                                   gloss=meta.gloss, note=note, hanja=meta.hanja))
            if len(cands) >= self.max:
                break
        return Seg(p.start, p.end, cands)

    def _form(self, w: JWord, p: Pred, form_override, attr_past) -> str:
        if form_override == "attr":
            past = p.past or (bool(attr_past) and w.is_verb)
            return realize(w, past=past, neg=p.neg, form="attr")
        if p.pending_ec:
            jform, suf = G.KO_EC.get(p.pending_ec, ("te", ""))
            if jform == "conc":
                s = realize(w, past=p.past, neg=p.neg, form="final")
            elif jform == "tari":
                s = realize(w, past=True, neg=p.neg, form="final") + "り"
            elif jform == "adv":
                if w.is_verb:
                    s = realize(w, neg=p.neg, form="attr") + "ように"
                else:
                    s = realize(w, form="stem") if w.cls != "n" else w.text + "に"
            elif jform == "attr":
                s = realize(w, neg=p.neg, form="attr")
            else:
                s = realize(w, past=p.past, neg=p.neg, form=jform)
            return s + suf
        if p.mood == "imp":
            return realize(w, polite=p.polite, neg=p.neg, form="imp")
        if p.mood == "vol":
            return realize(w, polite=p.polite, form="vol") + p.extra
        if p.presum:
            s = realize(w, past=p.past, neg=p.neg, form="final") + ("でしょう" if p.polite else "だろう")
            if w.cls == "n" or w.cls == "adj-na":
                s = s.replace("だでしょう", "でしょう").replace("だだろう", "だろう")
        else:
            s = realize(w, polite=p.polite, past=p.past, neg=p.neg, form="final")
        if p.mood == "q":
            if not p.polite and s.endswith("だ"):
                s = s[:-1]
            s += "か"
        return s + p.extra
