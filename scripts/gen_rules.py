"""docs/RULES.md (직역 규칙 전체 목록) 생성기.

규칙 표는 kojalit/grammar.py · jconj.py 의 실제 대응표와 활용 결과에서 만들어지므로
코드를 바꾼 뒤 이 스크립트를 다시 돌리면 문서가 항상 실제 동작과 일치한다.

    python scripts/gen_rules.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kojalit import grammar as G  # noqa: E402
from kojalit.jconj import JWord, derive, realize  # noqa: E402

OUT = ROOT / "docs" / "RULES.md"

OP_JA = {
    "progressive": "〜ている", "resultative": "〜てある", "completive": "〜てしまう", "try": "〜てみる",
    "prepare": "〜ておく", "go": "〜ていく", "come": "〜てくる", "give": "〜てくれる", "give_out": "〜てあげる",
    "receive": "〜てもらう", "want": "〜たい", "become": "〜ようになる / 〜くなる / 〜になる",
    "obligation": "〜なければならない", "potential": "가능형 (〜える / 〜られる / できる)",
    "can": "〜ことができる", "passive": "〜れる / 〜られる / される", "causative": "〜せる / 〜させる / させる",
    "experience": "〜たことがある", "excess": "〜すぎる", "easy": "〜やすい", "hard": "〜にくい",
    "begin": "〜始める", "continue": "〜続ける", "finish": "〜終わる", "redo": "〜直す",
    "neg": "〜ない", "potneg": "가능형 + ない", "prohibit": "〜な / 〜ないでください",
}


def ko_op(op: str) -> str:
    if op in G.KO_OP_PREFIX:
        return f"{G.KO_OP_PREFIX[op]} 〜"
    ms = G.KO_OP_MORPHS.get(op)
    if not ms:
        return "—"
    s = "".join(" " if m == G.SP else m[0] for m in ms)
    return "〜" + s.replace("ᆯ", "ㄹ").replace("ᆫ", "ㄴ") + "다"


def jamo(s: str) -> str:
    return s.replace("ᆸ", "ㅂ").replace("ᆫ", "ㄴ").replace("ᆯ", "ㄹ").replace("ᆷ", "ㅁ").replace("ᆻ", "ㅆ")


def _ko_join(morphs) -> str:
    from kojalit.ja2ko import JaToKo
    from kojalit.translator import Translator

    global _JK
    if "_JK" not in globals():
        _JK = JaToKo(None, Translator().kiwi)
    return _JK.join(list(morphs))


def table(head: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows:
        out.append("| " + " | ".join(x.replace("|", "\\|") if x else "∅" for x in r) + " |")
    return "\n".join(out)


TAG_NAMES = {
    "JKS": "주격", "JKC": "보격", "JKO": "목적격", "JKG": "관형격", "JKB": "부사격", "JKV": "호격",
    "JKQ": "인용격", "JC": "접속", "JX": "보조사", "XSN": "명사 파생 접미사",
}

JFORM = {"te": "て형", "ba": "ば형 (과거면 〜たら)", "conc": "종지형(보통체) + 뒷말", "vol": "의지형",
         "stem": "연용형(ます형 어간)", "adv": "동사: 연체형+ように / い형용사: 〜く / な형용사·명사: 〜に",
         "tari": "た형 + り", "attr": "연체형 + 뒷말"}


def conj_table() -> str:
    words = [JWord("書く", "v5k"), JWord("食べる", "v1"), JWord("勉強する", "vs-i"), JWord("来る", "vk"),
             JWord("高い", "adj-i"), JWord("静か", "adj-na"), JWord("学生", "n")]
    cols = [
        ("보통·현재", {}), ("보통·과거", {"past": True}), ("보통·부정", {"neg": True}),
        ("정중·현재", {"polite": True}), ("정중·과거", {"polite": True, "past": True}),
        ("정중·부정", {"polite": True, "neg": True}), ("연체", {"form": "attr"}), ("て형", {"form": "te"}),
        ("ば형", {"form": "ba"}), ("의지", {"form": "vol"}), ("명령", {"form": "imp"}),
    ]
    rows = []
    for w in words:
        rows.append([f"{w.text} ({w.cls})"] + [realize(w, **kw) for _, kw in cols])
    return table(["단어 (활용류)"] + [c for c, _ in cols], rows)


def derive_table() -> str:
    base = [JWord("食べる", "v1"), JWord("書く", "v5k"), JWord("勉強する", "vs-i"), JWord("高い", "adj-i"),
            JWord("静か", "adj-na")]
    ops = ["progressive", "want", "potential", "passive", "causative", "experience", "excess", "easy",
           "hard", "begin", "continue", "finish"]
    rows = []
    for op in ops:
        r = [f"`{op}` {OP_JA[op]}"]
        for w in base:
            try:
                r.append(realize(derive(w, op)))
            except (ValueError, KeyError):
                r.append("—")
        rows.append(r)
    return table(["파생"] + [w.text for w in base], rows)


def examples() -> str:
    from kojalit import translate

    ko = ["저는 학교에서 공부했습니다.", "내일 친구와 같이 영화를 봅시다.", "학생이 아닙니다.", "밥을 먹고 있어요.",
          "저는 사과를 먹을 수 있습니다.", "너무 비싸네요.", "읽기 쉬운 책", "계속 걷는다.", "말이 빨리 달린다."]
    ja = ["私は日本語を勉強しています。", "静かな部屋で本を読んだ。", "これは本ではありません。", "食べすぎた。",
          "この本は高すぎます。", "読みやすい本", "雨が降り始めた。", "行ってください。", "昨日買った本は高かった。"]
    rows = []
    for s in ko + ja:
        r = translate(s)
        amb = "; ".join(f"{p.src} → {' / '.join(c.text or '∅' for c in p.cands)}" for p in r.phrases if p.ambiguous)
        rows.append([s, r.text, amb or "—"])
    return table(["입력", "기본 출력", "후보가 여러 개인 곳"], rows)


def main() -> None:
    ko_part = [[jamo(k.split("/")[0]), TAG_NAMES.get(k.split("/")[1], k.split("/")[1]), " / ".join(v)]
               for k, v in G.KO_PARTICLE.items()]
    ko_suf = [[k.split("/")[0], " / ".join(v)] for k, v in G.KO_SUFFIX.items()]
    ep = {"past": "과거 → 〜た / 〜ました", "presum": "추측 → 〜だろう / 〜でしょう",
          "honor": "높임 → 직역에서 형태 생략, 후보 메모에 표시", "honor_past": "높임+과거 → 과거로 처리"}
    ko_ep = [[jamo(k), ep[v]] for k, v in G.KO_EP.items()]
    mood = {"decl": "평서", "q": "의문 (+か)", "vol": "청유·의지", "imp": "명령·요청", "excl": "감탄"}
    ko_ef = [[jamo(k), "정중" if pol else "보통", mood[m], extra or "—"] for k, (pol, m, extra) in G.KO_EF.items()]
    ko_ec = [[jamo(k), JFORM.get(f, f), s or "—"] for k, (f, s) in G.KO_EC.items()]
    grp_name = {"a": "-어/아", "go": "-고", "ji": "-지", "ge": "-게", "aya": "-어야"}
    aux_rows = [[grp_name[g] + " " + v + "다", " / ".join(OP_JA.get(o, o) for o in ops)]
                for (g, v), ops in G.KO_AUX.items()]
    ko_etm = [[jamo(k), "동사: 과거 연체형 (〜た) / 형용사: 현재 연체형" if past else "현재(비과거) 연체형"]
              for k, past in G.KO_ETM.items()]
    ko_etn = [[jamo(k), v] for k, v in G.KO_ETN.items()]
    ja_part = [[k.split("/")[0], k.split("/")[1], " / ".join(jamo(f) for f, _ in v)] for k, v in G.JA_PARTICLE.items()]
    ja_conj = [[k, " / ".join("-" + e for e in v)] for k, v in G.JA_CONJ.items()]
    ja_te = {}
    for k, v in G.JA_TE_AUX.items():
        ja_te.setdefault(v, []).append(k)
    te_rows = [[" / ".join("〜て" + x for x in ks), ko_op(op)] for op, ks in ja_te.items()]
    stem = {}
    for k, v in G.JA_STEM_AUX.items():
        stem.setdefault(v, []).append(k)
    stem_rows = [[" / ".join("〜" + x for x in ks), ko_op(op), "부사형" if op in G.KO_OP_PREFIX else "어미형"]
                 for op, ks in stem.items()]
    adv_rows = [[f"{k} + 용언", f"용언 + {OP_JA[v]}", f"{k} → ∅ (보조 성분으로 흡수) / 일반 부사 뜻"]
                for k, v in G.KO_ADV_OP.items()]
    etn_rows = [[f"-기 {k}다" if k != "시작" else "-기 시작하다", OP_JA[v]] for k, v in G.KO_ETN_AUX.items()]
    punct_ko = [[k, v] for k, v in G.KO_PUNCT.items()]
    punct_ja = [[k, v.replace(" ", "(공백)")] for k, v in G.JA_PUNCT.items()]

    doc = f"""# 직역 규칙 (Literal Translation Rules)

> 이 문서는 `python scripts/gen_rules.py` 로 **코드의 대응표에서 자동 생성**된다.
> 규칙을 바꾸려면 `kojalit/grammar.py`(문법 대응표) · `kojalit/jconj.py`(일본어 활용) ·
> `data/ai_dict/*.tsv`(어휘)를 고친 뒤 이 스크립트를 다시 실행한다.

## 0. 원칙

1. **형태소 1:1 대응** — 한국어 형태소 하나(체언·조사·어미·보조 용언)에 일본어 요소 하나를 대응시킨다.
   어순은 바꾸지 않는다 (한·일 어순이 같으므로 형태소 순서 그대로 옮긴다).
2. **같은 한자어원 우선** — 한자어는 의미가 달라도 같은 한자를 쓰는 말로 바꾼다
   (공부 → 工夫, 내일 → 来日). 의미 기반 대응어(勉強, 明日)는 다음 후보로 함께 낸다.
   `mode=meaning` 이면 순서가 반대가 된다.
3. **동음이의어는 모두 출력** — 한 형태에 대응어가 여러 개면 전부 후보로 낸다 (사기 → 詐欺 / 士気 / 死期 …).
   기본 문장은 각 구의 첫 번째 후보로 만들고, 웹 UI 에서 구를 눌러 바꿀 수 있다.
4. **대응이 없는 문법은 가장 가까운 구문으로** — 한쪽에만 있는 문법은 상대 언어의 대표 구문으로 옮긴다
   (〜すぎる ↔ 너무 〜, 〜やすい ↔ 〜기 쉽다). 이때 흡수된 부사는 `∅` 후보로 표시된다.
5. **활용형은 문법 자질로 재생성** — 정중/과거/부정/추측, 연결·관형·명사형은 자질로 모은 뒤
   일본어는 `jconj`, 한국어는 Kiwi `join` 으로 형태를 다시 만든다 (습니다/ㅂ니다, 을/를 같은 이형태 자동 선택).
6. **사전에 없는 말은 표시하고 남긴다** — 한국어 `〔원문〕`, 일본어는 가나 음역 또는 한자 음독.

## 1. 어휘 후보 생성과 순위

### 1-1. 한국어 → 일본어 (체언)

| 순위 | 후보 | 출처 |
|---|---|---|
| 1 | **이 단어의 원어 한자**와 같은 JMdict 표기 — AI 사전 → 한국어기초사전 원어(등급·동형어 순) (공부 → 工夫, 시위 → 示威) | `hanja` |
| 2 | AI 사전의 **의미 대응어** (공부 → 勉強) | `ai` |
| 3 | 한국어기초사전의 뜻별 **일본어 대역어** (공부 → 勉学 / 学習) | `krdict` |
| 4 | 원어 한자가 JMdict 에 없을 때 그 한자 그대로 (친구 → 親旧) | `hanja-raw` |
| 5 | 같은 한글 음을 갖는 **다른 동음 한자어** — 흔한 말 → 가나 표기가 아닌 말 → 대표음 순 | `hanja` |

- AI 사전에 항목이 없는 한자어는 4번 규칙만으로 후보를 만든다 (흔한 말 우선).
- 한국어기초사전 원어 한자는 사전이 고른 한자라서 흔하지 않은 말이어도 항상 후보에 넣는다 (示威·改善).
- **고유어**(AI 사전·기초사전에 원어 한자가 없는 말, 이번 → 今度)는 의미 대응어가 먼저이고, 한 글자 단어에만 흔한 동음 한자어를 최대 2개 덧붙인다 (배 → 腹 / 船 / 梨 / 倍).
- 대명사·수사·의존명사·관형사는 AI 사전에 있으면 한자음 후보를 만들지 않는다.
- 한 글자 한자어와 고유명사는 흔한 말만 최대 3개.
- `하다` 동사는 AI 사전에 통째 항목(생각하다 → 思う)이 있고 고유어면 그것을 먼저, 한자어면 `한자어+する` 를 먼저 낸다.

### 1-2. 일본어 → 한국어 (체언)

| 순위 | 후보 | 조건 |
|---|---|---|
| 1 | 한국 한자음 읽기 중 **한국어기초사전 원어로 확인되거나 Kiwi 사전에 있는 말** (日本語 → 일본어, 掃除 → 소제) | 어종 漢 |
| 2 | AI 사전 → 한국어기초사전의 의미 대응어 (友達 → 친구, 掃除 → 청소) | |
| 3 | Kiwi 사전에 없는 한자음 읽기 (勉強 → 면강) | |

- UniDic 어종이 和(훈독 고유어)·外·混 이거나 한 글자 한자이면 **AI 의미 대응어가 먼저** (私 → 나, 部屋 → 방).
- 한자가 없는 말은 가나 → 한글 음역 (ン → ㄴ 받침, ッ → ㅅ 받침, 장음 생략).

### 1-3. 한자음 규칙

- 한자 → 한글 음: Unicode **Unihan `kHangul`**.
- 일본 신자체(学·駅·国)는 Unihan `kJapaneseOldVariant` / `kTraditionalVariant` 로 구자체(學·驛·國) 음을 합친다.
  의미 변이체(`kSemanticVariant` 등)는 엉뚱한 음이 섞여 쓰지 않는다.
- 여러 음이 있으면 대표음 조합이 먼저 (樂 → 낙 / 악 / 요).
- **두음법칙**: 단어 첫 음절 ㄹ → ㄴ/ㅇ, ㄴ → ㅇ (料理 → 요리, 女子 → 여자, 老人 → 노인).
- **렬/률**: 모음이나 ㄴ 받침 뒤에서 열/율 (比率 → 비율, 羅列 → 나열).
- 한국 구자체 ↔ 일본 신자체 대조: `data/kyuji_shinji.tsv` (Unihan) + 보충표.

## 2. 한국어 → 일본어 문법

### 2-1. 조사

{table(["조사", "종류", "일본어"], ko_part)}

- `이/가 + 아니다` 의 보격 조사는 ∅ (학생이 아니다 → 学生ではない).
- 조사의 격 지배는 바꾸지 않는다: `를 만나다 → を会う` (직역).

### 2-2. 명사 파생 접미사

{table(["접미사", "일본어"], ko_suf)}

### 2-3. 선어말 어미

{table(["어미", "처리"], ko_ep)}

### 2-4. 종결 어미

{table(["어미", "높임", "서법", "뒤에 붙는 말"], ko_ef)}

- 평서형인데 바로 뒤에 `?` 가 오면 정중체는 의문(〜ますか), 보통체는 그대로 `？`.
- 문장 끝의 연결 어미(먹었니?, 먹어?)는 종결 어미로 본다.

### 2-5. 연결 어미

{table(["어미", "일본어 활용형", "뒤에 붙는 말"], ko_ec)}

### 2-6. 보조 용언 (연결 어미 + 보조 용언)

{table(["한국어", "일본어"], aux_rows)}

- 후보가 둘 이상이면 모두 출력 (-어 주다 → てくれる / てあげる).
- 부정 부사 `안` → 뒤 술어의 `〜ない`, `못` → 가능형 + `ない` (부사 자리는 ∅).

### 2-7. 연용형 + 보조 성분 구문 (〜すぎる ↔ 너무 〜)

한국어에서 **부사**로 나타나는 문법:

{table(["한국어", "일본어", "부사 자리"], adv_rows)}

한국어에서 **-기 + 용언**으로 나타나는 문법:

{table(["한국어", "일본어"], etn_rows)}

그 밖의 구문:

| 한국어 | 일본어 |
|---|---|
| -ㄹ 수 있다 / 없다 | 〜ことができる / できない |
| -ㄹ 것이다 | 〜だろう / 〜でしょう |
| -ㄴ 적이 있다 / 없다 | 〜たことがある / ない |

### 2-8. 전성 어미

{table(["어미", "일본어"], ko_etm)}

{table(["명사형 어미", "일본어"], ko_etn)}

### 2-9. 체언 + 하다 / 되다 / 시키다 / 이다

| 한국어 | 일본어 |
|---|---|
| 명사 + 하다 (동사) | 명사 + する (공부하다 → 工夫する / 勉強する) |
| 명사 + 하다 (형용사) | な형용사 (친절하다 → 親切だ) |
| 명사 + 되다 | 명사 + される |
| 명사 + 시키다 | 명사 + させる |
| 명사 + 이다 | 명사 + だ / です, 관형형은 〜である |
| 아니다 | 〜ではない |

## 3. 일본어 → 한국어 문법

### 3-1. 조사

{table(["조사", "종류", "한국어"], ja_part)}

- `の`(준체 조사) → `-는 것`.

### 3-1-1. 복합 조사

여러 형태소로 분석되는 조사(に + 付く + て 등)는 한 덩어리로 묶어 옮긴다.

{table(["일본어", "형태소 열", "한국어"], [[name, " + ".join(pat), " / ".join(_ko_join(alt) for alt in alts)] for pat, (name, alts) in G.JA_COMPOUND.items()])}
- 이형태(이/가, 을/를, 은/는, 와/과, 으로/로)는 Kiwi 가 앞말 받침에 맞춰 고른다.

### 3-2. 접속 조사 → 연결 어미

{table(["일본어", "한국어"], ja_conj)}

- `〜ても` → `-어도`.

### 3-3. 조동사

| 일본어 | 한국어 |
|---|---|
| ます | 정중 (-ㅂ니다 / -ㅂ니까 / -ㅂ시다) |
| です | 정중 · 명사 뒤에서는 -이다 |
| だ | -이다 · な → -ㄴ(관형) · に → -게 · で → -고/-어서 · なら → -면 |
| た | -었- · たら → -었으면 · 연체 → -ㄴ |
| ない / ぬ / ん | -지 않다 · 명사 뒤 では(じゃ)ない → -이/가 아니다 |
| たい | -고 싶다 |
| れる / られる | -어지다 · 명사+される → 명사+되다 |
| せる / させる | -게 하다 · 명사+させる → 명사+시키다 |
| う / よう / ましょう | -자 / -ㅂ시다 |
| だろう / でしょう / らしい / ようだ / みたいだ | -겠- |
| 종조사 か | 의문 (-ㅂ니까 / -니) |
| 종조사 ね | -네요 / -네 |
| 종조사 よ · な · わ · ぞ · ぜ · さ | ∅ |

### 3-4. 〜て + 보조 동사

{table(["일본어", "한국어"], te_rows)}

- `〜てください` → `-어 주세요`.

### 3-5. 연용형 + 보조 성분 (〜すぎる → 너무 〜)

{table(["일본어", "한국어", "유형"], stem_rows)}

- 부사형은 술어 **앞에** 부사를 둔다: 食べすぎた → 너무 먹었다, 静かすぎる → 너무 조용하다.
- 어미형은 술어 **뒤에** 붙인다: 読みやすい本 → 읽기 쉬운 책.

### 3-6. 한국어 어미 생성

| 자질 | 동사 | 형용사·이다 |
|---|---|---|
| 보통 평서 | -ㄴ다 / -는다 | -다 |
| 정중 평서 | -ㅂ니다 / -습니다 | -ㅂ니다 / -습니다 |
| 의문 | -ㅂ니까 / -니 | -ㅂ니까 / -니 |
| 청유 | -ㅂ시다 / -자 | |
| 명령 | -세요 / -어라 | |
| 관형 (현재) | -는 | -ㄴ (있다·없다는 -는) |
| 관형 (과거) | -ㄴ | -었던 |
| 과거 | -었- | -었- |

## 4. 일본어 활용 (`jconj`)

{conj_table()}

### 4-1. 파생 (보조 성분이 붙은 새 단어)

{derive_table()}

## 5. 문장 부호

{table(["한국어", "일본어"], punct_ko)}

{table(["일본어", "한국어"], punct_ja)}

## 6. 예시 (현재 엔진 출력)

{examples()}
"""
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(doc, encoding="utf-8", newline="\n")
    print(f"[ok] {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
