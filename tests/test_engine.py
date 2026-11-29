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


# ── 기본어 보충 (basic.tsv) · 사전 도구 ───────────────────
@pytest.mark.parametrize("src,out", [
    ("배가 고프네", "お腹が空くなあ"),
    ("엄마가 밥을 차려 주셨다.", "ママがご飯を用意してくれた。"),   # vs 항목 → 用意する
    ("お腹が空いた。", "배가 고팠다."),
    ("足を怪我した。", "발을 다쳤다."),                             # 명사+する → AI 용언
    ("眠くて早く寝た。", "졸려서 빠르게 잤다."),                    # 형용사 연용형 → -게
])
def test_basic_vocab(tr, src, out):
    assert tr.translate(src).text == out


def test_missing_finds_gaps(tr):
    from kojalit import gaps

    ko = gaps.missing_ko("밥을 먹었다. 쀍쀍하다가 휑뎅그렁했다.", tr.kiwi)
    assert all(r["ko"] != "먹다" for r in ko)          # 사전에 있는 말은 보고하지 않음
    ja = gaps.missing_ja("学校に行く。", tr.tagger)
    assert ja == []                                      # 한자어·사전 단어만 있음


def test_aidict_reload(tmp_path, monkeypatch):
    from kojalit import aidict

    monkeypatch.setattr(aidict, "AI_DICT_DIR", tmp_path)
    (tmp_path / "a.tsv").write_text("ko\tko_pos\tja\tja_pos\thanja\tnote\tjmdict_id\n가나\tNNG\t仮名\tn\t\t\t\n",
                                    encoding="utf-8")
    assert [e.ja for e in aidict.lookup_ko("가나", "NNG")] == ["仮名"]
    import os, time
    time.sleep(0.01)
    p = tmp_path / "b.tsv"
    p.write_text("ko\tko_pos\tja\tja_pos\thanja\tnote\tjmdict_id\n가나\tNNG\t\tn\t\t미완성\t\n", encoding="utf-8")
    os.utime(p)
    assert len(aidict.lookup_ko("가나", "NNG")) == 1     # 새 파일 반영, 일본어 빈 줄은 무시


# ── 복합 조사 · 구어 어휘 (youtube.tsv) ─────────────────────
@pytest.mark.parametrize("src,out", [
    ("政治について話しましょう。", "정치에 대해서 말합시다."),
    ("人によって違う。", "사람에 의해 다르다."),
    ("教師として働いています。", "교사로서 일하고 있습니다."),
    ("政府に対して怒っている。", "정부에 대해 화내고 있다."),
])
def test_ja_compound_particles(tr, src, out):
    assert tr.translate(src, "ja2ko").text == out


def test_colloquial_vocab(tr):
    assert tr.translate("굉장히 재밌다.", "ko2ja").text == "すごく面白い。"
    assert tr.translate("やっぱりすごい。", "ja2ko").text == "역시 엄청나다."


# ── 한국어기초사전 (data/krdict.sqlite 가 있을 때만) ─────────────
from kojalit import krdict  # noqa: E402

needs_kr = pytest.mark.skipif(not krdict.available(), reason="scripts/build_krdict.py 를 먼저 실행")


@needs_kr
@pytest.mark.parametrize("src,word,first", [
    ("시위가 벌어졌습니다.", "시위", "示威"),        # 侍衛 아님 — 기초사전 원어 한자
    ("공교육 개선을 촉구했다.", "개선", "改善"),     # 改選 아님
    ("전에도 몇 번 했다.", "전", "前"),              # 銭 아님
    ("이번 주제", "이번", "今度"),                    # 二番 아님 — 한자 원어 없는 말은 뜻으로
])
def test_krdict_hanja_ranking(tr, src, word, first):
    assert cands(tr.translate(src, "ko2ja"), word)[0] == first


@needs_kr
def test_krdict_meaning_candidates(tr):
    r = tr.translate("저는 학교에서 공부했습니다.", "ko2ja")
    assert "学習しました" in cands(r, "공부했습니다")        # 기초사전 대역어
    r = tr.translate("部屋を掃除した。", "ja2ko")
    assert r.text == "방을 소제했다."
    assert "청소했다" in cands(r, "掃除した")
