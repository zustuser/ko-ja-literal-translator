"""엔진 회귀 테스트.  python -m pytest  (먼저 scripts/build_data.py 실행 필요)"""
import pytest

from kojalit import hanja
from kojalit.jconj import JWord, derive, realize
from kojalit.translator import Translator, detect_direction


@pytest.fixture(scope="module")
def tr():
    return Translator()


def cands(r, src):
    return [c.text for p in r.phrases if p.src == src for c in p.cands]


# ── 한자음 ──────────────────────────────────────────────
def test_hanja_readings():
    assert hanja.word_readings("学校")[0] == "학교"
    assert hanja.word_readings("料理")[0] == "요리"      # 두음법칙
    assert hanja.word_readings("比率")[0] == "비율"      # 렬/률
    assert "역" in hanja.word_readings("駅")             # 신자체 → 구자체 음
    assert hanja.to_shinjitai("醫學") == "医学"


# ── 일본어 활용 ─────────────────────────────────────────
@pytest.mark.parametrize("w,kw,out", [
    (JWord("書く", "v5k"), {"polite": True, "past": True}, "書きました"),
    (JWord("行く", "v5k-s"), {"form": "te"}, "行って"),
    (JWord("食べる", "v1"), {"neg": True, "past": True}, "食べなかった"),
    (JWord("高い", "adj-i"), {"polite": True}, "高いです"),
    (JWord("静か", "adj-na"), {"form": "attr"}, "静かな"),
    (JWord("学生", "n"), {"polite": True, "neg": True}, "学生ではありません"),
])
def test_realize(w, kw, out):
    assert realize(w, **kw) == out


def test_derive_sugiru():
    assert realize(derive(JWord("食べる", "v1"), "excess"), past=True) == "食べすぎた"
    assert realize(derive(JWord("高い", "adj-i"), "excess")) == "高すぎる"
    assert realize(derive(JWord("読む", "v5m"), "easy")) == "読みやすい"


# ── 한 → 일 ────────────────────────────────────────────
def test_ko2ja_basic(tr):
    r = tr.translate("저는 학교에서 공부했습니다.", "ko2ja")
    assert r.text == "私は学校で工夫しました。"
    assert "勉強しました" in cands(r, "공부했습니다")     # 의미 후보도 함께


def test_ko2ja_meaning_mode(tr):
    r = tr.translate("저는 학교에서 공부했습니다.", "ko2ja", mode="meaning")
    assert r.text == "私は学校で勉強しました。"


def test_ko2ja_homonyms(tr):
    r = tr.translate("사기를 당했어요.", "ko2ja")
    assert {"詐欺", "士気"} <= set(cands(r, "사기"))
    r = tr.translate("말이 빨리 달린다.", "ko2ja")
    assert {"言葉", "馬"} <= set(cands(r, "말"))


@pytest.mark.parametrize("src,out", [
    ("학생이 아닙니다.", "学生ではありません。"),
    ("밥을 먹고 있어요.", "ご飯を食べています。"),
    ("저는 사과를 먹을 수 있습니다", "私は林檎を食べることができます"),
    ("안 먹었어요", "食べませんでした"),
    ("너무 먹었다.", "食べすぎた。"),
    ("너무 비싸네요.", "高すぎますね。"),
    ("계속 걷는다.", "歩き続ける。"),
    ("비가 내리기 시작했다.", "雨が降り始めた。"),
])
def test_ko2ja_grammar(tr, src, out):
    assert tr.translate(src, "ko2ja").text == out


# ── 일 → 한 ────────────────────────────────────────────
@pytest.mark.parametrize("src,out", [
    ("私は日本語を勉強しています。", "나는 일본어를 공부하고 있습니다."),
    ("静かな部屋で本を読んだ。", "조용한 방에서 책을 읽었다."),
    ("これは本ではありません。", "이것은 책이 아닙니다."),
    ("行ってください。", "가 주세요."),
    ("食べすぎた。", "너무 먹었다."),
    ("部屋が静かすぎる。", "방이 너무 조용하다."),
    ("読みやすい本", "읽기 쉬운 책"),
    ("昨日買った本は高かった。", "어제 산 책은 높았다."),
])
def test_ja2ko(tr, src, out):
    assert tr.translate(src, "ja2ko").text == out


def test_ja2ko_literal_hanja(tr):
    r = tr.translate("私は日本語を勉強しています。", "ja2ko")
    assert "면강하고 있습니다" in cands(r, "勉強しています")   # 한자음 그대로 읽은 후보


def test_detect():
    assert detect_direction("안녕하세요") == "ko2ja"
    assert detect_direction("こんにちは") == "ja2ko"
