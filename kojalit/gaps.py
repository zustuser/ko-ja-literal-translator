"""사전 빈틈 찾기 — 번역할 때 〔원문〕 / 음역으로 남는 단어를 찾아 사전 양식으로 돌려준다."""
from __future__ import annotations

from collections import Counter

from . import aidict, grammar as G, hanja, jmdict, krdict

KO_TAGS = {"NNG", "NNP", "NNB", "NP", "NR", "VV", "VA", "MAG", "MAJ", "MM", "IC", "XR"}
JA_POS1 = {"名詞", "代名詞", "形状詞", "動詞", "形容詞", "副詞", "連体詞", "接続詞", "感動詞"}
_CTYPE = {"五段-カ行": "v5k", "五段-ガ行": "v5g", "五段-サ行": "v5s", "五段-タ行": "v5t", "五段-ナ行": "v5n",
          "五段-バ行": "v5b", "五段-マ行": "v5m", "五段-ラ行": "v5r", "五段-ワア行": "v5u", "サ行変格": "vs-i",
          "カ行変格": "vk"}


def _ja_pos(pos1: str, ctype: str) -> str:
    if pos1 == "動詞":
        if ctype.startswith(("上一段", "下一段")):
            return "v1"
        return next((v for k, v in _CTYPE.items() if ctype.startswith(k)), "v5r")
    return {"形容詞": "adj-i", "形状詞": "adj-na", "副詞": "adv", "連体詞": "adj-pn", "接続詞": "conj",
            "感動詞": "int", "代名詞": "pn"}.get(pos1, "n")


def missing_ko(text: str, kiwi) -> list[dict]:
    cnt: Counter = Counter()
    info: dict[tuple[str, str], str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        for t in kiwi.tokenize(line):
            tag = t.tag.split("-")[0]
            if tag not in KO_TAGS or aidict.lookup_ko(t.form, tag):
                continue
            if tag == "MAG" and (t.form in ("안", "못") or t.form in G.KO_ADV_OP):
                continue  # 문법 규칙으로 처리되는 부사 (부정, 너무·계속)
            if krdict.ja_words(t.form, tag):
                continue  # 한국어기초사전 일본어 대역어로 처리된다
            if tag in ("VV", "VA"):
                if t.form.endswith("하") and len(t.form) > 1:
                    continue  # 한자어 + 하다 는 한자음으로 처리된다
                key = (t.form + "다", tag)
                info[key] = "사전에 없는 용언"
            else:
                hits = jmdict.by_hangul(t.form)
                if hits and len(t.form) >= 2:
                    continue  # 한자어로 처리된다
                key = (t.form, tag)
                info[key] = "한자음 후보만 있음 (고유어면 추가)" if hits else "사전에 없음"
            cnt[key] += 1
    return [{"ko": k, "ko_pos": p, "ja": "", "ja_pos": "", "hanja": "", "note": "",
             "_why": info[(k, p)], "_count": n} for (k, p), n in cnt.most_common()]


def missing_ja(text: str, tagger) -> list[dict]:
    cnt: Counter = Counter()
    info: dict[tuple[str, str], str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        for w in tagger(line):
            f = w.feature
            if f.pos1 not in JA_POS1 or f.pos2 in ("数詞", "非自立可能", "固有名詞"):
                continue
            base = f.orthBase or w.surface
            if aidict.lookup_ja(base) or aidict.lookup_ja((f.lemma or "").split("-")[0]) or krdict.reverse(base):
                continue
            if hanja.is_all_kanji(w.surface) and f.goshu == "漢":
                continue  # 한자어는 한국 한자음으로 처리된다
            key = (base, _ja_pos(f.pos1, f.cType or ""))
            info[key] = "훈독 고유어 (한자음 읽기가 엉뚱함)" if hanja.is_all_kanji(w.surface) else "사전에 없음"
            cnt[key] += 1
    return [{"ko": "", "ko_pos": "", "ja": k, "ja_pos": p, "hanja": "", "note": "",
             "_why": info[(k, p)], "_count": n} for (k, p), n in cnt.most_common()]
