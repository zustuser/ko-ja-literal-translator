"""일본어 활용 엔진.

JWord(표기, 활용류) 를 받아 정중/과거/부정 + 형태(종지·연체·て·ば·…) 로 활용한다.
활용류는 JMdict 품사 코드를 그대로 쓴다:
    v1, v5u v5k v5k-s v5g v5s v5t v5n v5b v5m v5r v5r-i v5aru v5u-s,
    vs-i(〜する), vk(来る), adj-i, adj-ix(いい), adj-na, n(명사+だ)
"""
from __future__ import annotations

from dataclasses import dataclass

_U = "うくぐすつぬぶむる"
_ROWS = {  # 오단 어미 → (a, i, e, o) 단
    "う": "わいえお", "く": "かきけこ", "ぐ": "がぎげご", "す": "さしせそ", "つ": "たちてと",
    "ぬ": "なにねの", "ぶ": "ばびべぼ", "む": "まみめも", "る": "らりれろ",
}
_TE = {"う": "って", "つ": "って", "る": "って", "く": "いて", "ぐ": "いで",
       "す": "して", "ぬ": "んで", "ぶ": "んで", "む": "んで"}


@dataclass(frozen=True)
class JWord:
    text: str
    cls: str  # JMdict 활용류

    @property
    def is_verb(self) -> bool:
        return self.cls.startswith(("v1", "v5", "vk", "vs", "vz"))


def normalize_class(pos_list: list[str] | str, text: str) -> str:
    if isinstance(pos_list, str):
        pos_list = [pos_list]
    for p in pos_list:
        if p in ("v1", "v1-s") or p.startswith("v5") or p in ("vk", "vs-i", "vs-s", "vz"):
            if p == "vs-s":
                return "vs-i"
            return p
        if p in ("adj-i", "adj-ix"):
            return p
    if "adj-na" in pos_list:
        return "adj-na"
    if text.endswith("する"):
        return "vs-i"
    return "n"


# ---------------------------------------------------------------- 어간
def _godan_last(w: JWord) -> tuple[str, str]:
    return w.text[:-1], w.text[-1]


def masu_stem(w: JWord) -> str:
    c, t = w.cls, w.text
    if c.startswith("v1"):
        return t[:-1]
    if c == "vk":
        return t[:-2] + "来" if t.endswith("来る") else t[:-2] + "き"
    if c in ("vs-i", "vz"):
        return t[:-2] + ("し" if c == "vs-i" else "じ")
    if c == "v5aru":  # なさる → なさい
        return t[:-1] + "い"
    if c.startswith("v5"):
        b, u = _godan_last(w)
        return b + _ROWS[u][1]
    raise ValueError(f"not a verb: {w}")


def nai_stem(w: JWord) -> str:
    c, t = w.cls, w.text
    if c.startswith("v1"):
        return t[:-1]
    if c == "vk":
        return t[:-2] + "来" if t.endswith("来る") else t[:-2] + "こ"
    if c == "vs-i":
        return t[:-2] + "し"
    if c == "vz":
        return t[:-2] + "じ"
    if c.startswith("v5"):
        b, u = _godan_last(w)
        return b + _ROWS[u][0]
    raise ValueError(f"not a verb: {w}")


def te_form(w: JWord) -> str:
    c, t = w.cls, w.text
    if c.startswith("v1"):
        return t[:-1] + "て"
    if c in ("vk", "vs-i", "vz"):
        return masu_stem(w) + "て"
    if c == "v5k-s" or t.endswith(("行く", "いく", "逝く")) and c.startswith("v5k"):
        return t[:-1] + "って"
    if c == "v5u-s":  # 問う → 問うて
        return t + "て"
    if c.startswith("v5"):
        b, u = _godan_last(w)
        return b + _TE[u]
    if c in ("adj-i", "adj-ix"):
        return _adj_stem(w) + "くて"
    return t + "で"


def _past(te: str) -> str:
    return te[:-1] + ("た" if te.endswith("て") else "だ")


def _adj_stem(w: JWord) -> str:
    if w.cls == "adj-ix":  # いい / よい → よ
        return w.text[:-2] + "よ"
    return w.text[:-1]


# ---------------------------------------------------------------- 파생
_VERB_ONLY = {"progressive", "resultative", "completive", "try", "prepare", "go", "come", "give", "give_out",
              "receive", "want", "potential", "can", "passive", "causative", "easy", "hard", "begin",
              "continue", "finish", "redo"}
def derive(w: JWord, op: str) -> JWord:
    """보조 표현을 붙여 새 활용류의 단어로 만든다. 동사 전용 파생을 형용사에 쓰면 ValueError."""
    if op in _VERB_ONLY and not w.is_verb:
        raise ValueError(f"{op} 은 동사에만 붙는다: {w}")
    if op == "progressive":           # 〜ている
        return JWord(te_form(w) + "いる", "v1")
    if op == "resultative":           # 〜てある
        return JWord(te_form(w) + "ある", "v5r-i")
    if op == "completive":            # 〜てしまう
        return JWord(te_form(w) + "しまう", "v5u")
    if op == "try":                   # 〜てみる
        return JWord(te_form(w) + "みる", "v1")
    if op == "prepare":               # 〜ておく
        return JWord(te_form(w) + "おく", "v5k")
    if op == "go":                    # 〜ていく
        return JWord(te_form(w) + "いく", "v5k-s")
    if op == "come":                  # 〜てくる
        return JWord(te_form(w) + "くる", "vk")
    if op == "give":                  # 〜てくれる
        return JWord(te_form(w) + "くれる", "v1")
    if op == "give_out":              # 〜てあげる
        return JWord(te_form(w) + "あげる", "v1")
    if op == "receive":               # 〜てもらう
        return JWord(te_form(w) + "もらう", "v5u")
    if op == "want":                  # 〜たい
        return JWord(masu_stem(w) + "たい", "adj-i")
    if op == "become":                # 〜ようになる / 〜くなる / 〜になる
        if w.is_verb:
            return JWord(w.text + "ようになる", "v5r")
        if w.cls in ("adj-i", "adj-ix"):
            return JWord(_adj_stem(w) + "くなる", "v5r")
        return JWord(w.text + "になる", "v5r")
    if op == "obligation":            # 〜なければならない
        if w.is_verb:
            return JWord(nai_stem(w) + "なければならない", "adj-i")
        if w.cls in ("adj-i", "adj-ix"):
            return JWord(_adj_stem(w) + "くなければならない", "adj-i")
        return JWord(w.text + "でなければならない", "adj-i")
    if op == "potential":
        c, t = w.cls, w.text
        if c == "vs-i":
            return JWord(t[:-2] + "できる", "v1")
        if c.startswith("v1") or c == "vk":
            return JWord(nai_stem(w) + "られる", "v1")
        if c.startswith("v5"):
            b, u = _godan_last(w)
            return JWord(b + _ROWS[u][2] + "る", "v1")
        return JWord(t + "であり得る", "v1")
    if op == "can":                   # 〜ことができる
        return JWord(realize(w, form="attr") + "ことができる", "v1")
    if op == "passive":
        c, t = w.cls, w.text
        if c == "vs-i":
            return JWord(t[:-2] + "される", "v1")
        if c.startswith("v1") or c == "vk":
            return JWord(nai_stem(w) + "られる", "v1")
        if c.startswith("v5"):
            return JWord(nai_stem(w) + "れる", "v1")
        return w
    if op == "causative":
        c, t = w.cls, w.text
        if c == "vs-i":
            return JWord(t[:-2] + "させる", "v1")
        if c.startswith("v1") or c == "vk":
            return JWord(nai_stem(w) + "させる", "v1")
        if c.startswith("v5"):
            return JWord(nai_stem(w) + "せる", "v1")
        return w
    if op == "none":
        return w
    if op in ("excess", "easy", "hard", "begin", "continue", "finish", "redo"):
        aux, cls = {"excess": ("すぎる", "v1"), "easy": ("やすい", "adj-i"), "hard": ("にくい", "adj-i"),
                    "begin": ("始める", "v1"), "continue": ("続ける", "v1"), "finish": ("終わる", "v5r"),
                    "redo": ("直す", "v5s")}[op]
        if w.is_verb:
            stem = masu_stem(w)
        elif w.cls in ("adj-i", "adj-ix"):
            stem = _adj_stem(w) if w.cls == "adj-i" else w.text[:-2] + "よ"   # 高すぎる / よすぎる
        else:
            stem = w.text                                                     # 静かすぎる
        return JWord(stem + aux, cls)
    if op == "experience":            # 〜たことがある
        return JWord(realize(w, past=True) + "ことがある", "v5r-i")
    if op == "honorific":             # 시 — 직역에서는 표시만 하고 형태는 유지
        return w
    raise ValueError(op)


# ---------------------------------------------------------------- 실현
def realize(w: JWord, *, polite: bool = False, past: bool = False, neg: bool = False,
            form: str = "final") -> str:
    """form: final | attr | te | ba | stem | vol | imp | conc(〜けど 앞 종지형)"""
    c = w.cls
    if w.is_verb:
        return _verb(w, polite, past, neg, form)
    if c in ("adj-i", "adj-ix"):
        return _adj_i(w, polite, past, neg, form)
    return _copula(w, polite, past, neg, form, na=(c == "adj-na"))


def _verb(w, polite, past, neg, form):
    if form == "stem":
        return masu_stem(w)
    if form == "te":
        return nai_stem(w) + "なくて" if neg else te_form(w)
    if form == "ba":
        if neg:
            return nai_stem(w) + "なければ"
        if past:
            return _past(te_form(w)) + "ら"
        c, t = w.cls, w.text
        if c == "vs-i":
            return t[:-2] + "すれば"
        if c == "vk":
            return t[:-1] + "れば"
        if c.startswith("v1"):
            return t[:-1] + "れば"
        b, u = _godan_last(w)
        return b + _ROWS[u][2] + "ば"
    if form == "vol":
        if polite:
            return masu_stem(w) + "ましょう"
        c, t = w.cls, w.text
        if c.startswith("v1") or c in ("vk",):
            return nai_stem(w) + "よう"
        if c == "vs-i":
            return t[:-2] + "しよう"
        b, u = _godan_last(w)
        return b + _ROWS[u][3] + "う"
    if form == "imp":
        if polite:
            return (nai_stem(w) + "ないでください") if neg else te_form(w) + "ください"
        if neg:
            return w.text + "な"
        c, t = w.cls, w.text
        if c.startswith("v1"):
            return t[:-1] + "ろ"
        if c == "vk":
            return t[:-2] + ("来い" if t.endswith("来る") else "こい")
        if c == "vs-i":
            return t[:-2] + "しろ"
        b, u = _godan_last(w)
        return b + _ROWS[u][2]
    # final / attr / conc
    if polite and form == "final":
        s = masu_stem(w)
        return s + {(0, 0): "ます", (0, 1): "ません", (1, 0): "ました", (1, 1): "ませんでした"}[(past, neg)]
    if neg:
        base = w.text[:-2] if w.cls == "v5r-i" else nai_stem(w)  # ある → ない
        return base + ("なかった" if past else "ない")
    if past:
        return _past(te_form(w))
    return w.text


def _adj_i(w, polite, past, neg, form):
    s = _adj_stem(w)
    if form == "stem":
        return s + "く"
    if form == "te":
        return s + ("くなくて" if neg else "くて")
    if form == "ba":
        return s + ("くなければ" if neg else ("かったら" if past else "ければ"))
    if form in ("vol",):
        return realize(w, past=past, neg=neg) + ("でしょう" if polite else "だろう")
    if form == "imp":
        return s + "くあれ"
    plain = {(0, 0): w.text, (0, 1): s + "くない", (1, 0): s + "かった", (1, 1): s + "くなかった"}[(past, neg)]
    if polite and form == "final":
        return plain + "です"
    return plain


def _copula(w, polite, past, neg, form, na):
    t = w.text
    if form == "stem":
        return t + ("に" if na else "")
    if form == "te":
        return t + ("ではなくて" if neg else "で")
    if form == "ba":
        return t + ("でなければ" if neg else ("だったら" if past else "なら"))
    if form == "vol":
        return t + ("でしょう" if polite else "だろう")
    if form == "imp":
        return t + "であれ"
    if form == "attr" and not past and not neg:
        return t + ("な" if na else "である")
    if polite and form == "final":
        return t + {(0, 0): "です", (0, 1): "ではありません", (1, 0): "でした",
                    (1, 1): "ではありませんでした"}[(past, neg)]
    return t + {(0, 0): "だ", (0, 1): "ではない", (1, 0): "だった", (1, 1): "ではなかった"}[(past, neg)]
