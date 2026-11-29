"""한국어기초사전(국립국어원, CC BY-SA 2.0 KR) → data/krdict.sqlite

    python scripts/build_krdict.py            # 받기(로그인 불필요) + 색인 만들기
    python scripts/build_krdict.py --force    # 다시 받고 다시 만들기

담는 것
- ko_entry : 표제어 · 어간 · Kiwi 품사 · 동형어 번호 · 등급 · **원어 한자**(신자체로 정규화)
- ko_ja    : 뜻마다 붙은 **일본어 대역어**(`읽기【한자】`)를 JMdict 표제어로 확인한 것

원본(data/raw/krdict)과 결과(data/krdict.sqlite)는 저장소에 넣지 않는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kojalit import hanja, jmdict  # noqa: E402
from kojalit.paths import DATA, KRDICT_DB, RAW  # noqa: E402

POPUP = "https://krdict.korean.go.kr/download/downloadPopup"
DOWNLOAD = "https://krdict.korean.go.kr/dicBatchDownload?seq={seq}"
UA = {"User-Agent": "Mozilla/5.0 (kojalit build script)"}

POS = {"명사": "NNG", "의존 명사": "NNB", "대명사": "NP", "수사": "NR", "동사": "VV", "형용사": "VA",
       "보조 동사": "VX", "보조 형용사": "VX", "부사": "MAG", "관형사": "MM", "감탄사": "IC"}
LEVEL = {"초급": 1, "중급": 2, "고급": 3}
CJK = re.compile(r"[㐀-鿿豈-﫿々]+")
EQUIV = re.compile(r"([^【】,;、/]+?)\s*【([^】]+)】|([぀-ヿー]+)")


def L(x):
    return x if isinstance(x, list) else ([] if x is None else [x])


def fm(feats) -> dict:
    out: dict = {}
    for f in L(feats):
        a, v = f["att"], f.get("val", "")
        out[a] = L(out[a]) + [v] if a in out else v
    return out


def nfc(s) -> str:
    return unicodedata.normalize("NFC", s or "").strip()


def origin_hanja(origin: str, n_syll: int) -> list[str]:
    """원어 → 신자체 한자 표기 목록. 한글이 섞인 원어(이番)는 버리고, 이표기(沙器/砂器)는 나눈다.
    용언은 '工夫하다' 처럼 접미 성분이 붙어 있으므로 떼어 낸다."""
    out = []
    for tok in re.split(r"[\s,/·・()（）]+", origin):
        tok = re.sub(r"(하다|되다|스럽다|롭다|히|적)$", "", tok)
        if not tok:
            continue
        if not CJK.fullmatch(tok):
            return []
        out.append(hanja.to_shinjitai(tok))
    if len(out) == 1 and n_syll and len(out[0]) == 2 * n_syll:   # '沙器砂器' 처럼 붙은 이표기
        h = len(out[0]) // 2
        out = [out[0][:h], out[0][h:]]
    return list(dict.fromkeys(out))


def json_seq() -> str:
    req = urllib.request.Request(POPUP, headers=UA)
    html = urllib.request.urlopen(req).read().decode("utf-8", "replace")
    m = re.search(r"batchDownload\('(\d+)'\)[^<]*>\s*(?:<[^>]+>\s*)*Json", html, re.I)
    if not m:
        raise RuntimeError("내려받기 창에서 JSON seq 를 찾지 못했습니다")
    return m.group(1)


def fetch(force: bool) -> Path:
    dest = RAW / "krdict" / "krdict_json.zip"
    if dest.exists() and not force:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = DOWNLOAD.format(seq=json_seq())
    print(f"  다운로드: {url}")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA)) as r, dest.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    return dest


def parse_equiv(text: str) -> list[tuple[str, str]]:
    """'かかくひょう【価格表】, ねだん【値段】' → [('かかくひょう', '価格表'), ('ねだん', '値段')]"""
    out = []
    text = nfc(text)
    for m in EQUIV.finditer(text):
        suru = text[m.end():m.end() + 2] == "する"
        if m.group(1):
            reading = m.group(1).strip(" ・･、,;")
            for k in re.split(r"[・･]", m.group(2)):
                k = k.strip()
                out.append((reading + "する", k + "する") if suru else (reading, k))
        elif m.group(3) and m.group(3) not in ("する", "ー"):
            if text[max(0, m.start() - 1):m.start()] == "】" and m.group(3).startswith("する"):
                continue  # 앞 단어에 붙은 する
            out.append((m.group(3), ""))
    return out


def resolve(reading: str, kanji: str):
    """JMdict 에 있는 표제어로 확인 → (표기, 읽기, 품사 목록, jmdict_id) 또는 None."""
    suru = False
    for r, k in ((reading, kanji),):
        if k.endswith("する") or r.endswith("する"):
            suru, r, k = True, r[:-2], k[:-2] if k.endswith("する") else k
        for form in ([k] if k else []) + [r]:
            for e in jmdict.by_form(form):
                if not k or k in e.kanji or form == r and r in e.kana:
                    text = form if (k and not e.uk) else (e.headword if e.uk else form)
                    if suru:
                        return text, r, ["vs"], e.id
                    return text, r, e.pos, e.id
    return None


def build(force: bool) -> None:
    if KRDICT_DB.exists() and not force:
        print(f"[skip] {KRDICT_DB.name}")
        return
    z = fetch(force)
    tmp = KRDICT_DB.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript("""
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE ko_entry(id INTEGER PRIMARY KEY, lemma TEXT, stem TEXT, pos TEXT, homonym INTEGER,
                              level INTEGER, hanja TEXT, origin TEXT, definition TEXT);
        CREATE TABLE ko_ja(entry_id INTEGER, sense INTEGER, ja TEXT, reading TEXT, ja_pos TEXT,
                           jmdict_id INTEGER, definition TEXT);
    """)
    n_ent = n_hanja = n_eq = n_ok = 0
    edition = ""
    with zipfile.ZipFile(z) as zf:
        names = sorted((n for n in zf.namelist() if n.endswith(".json")), key=lambda n: int(n.split("_")[0]))
        edition = names[0].rsplit("_", 1)[-1][:8] if names else ""
        for name in names:
            with zf.open(name) as f:
                d = json.load(f)
            for e in L(d["LexicalResource"]["Lexicon"]["LexicalEntry"]):
                feat = fm(e.get("feat"))
                if feat.get("lexicalUnit") != "단어":
                    continue
                pos = POS.get(feat.get("partOfSpeech", ""))
                if not pos:
                    continue
                lemma = ""
                for lm in L(e.get("Lemma")):
                    lemma = lemma or nfc(fm(lm["feat"]).get("writtenForm"))
                lemma = re.sub(r"\d+$", "", lemma).replace("-", "").replace("^", "").strip()
                if not lemma:
                    continue
                stem = lemma[:-1] if pos in ("VV", "VA", "VX") and lemma.endswith("다") else lemma
                origin = nfc(feat.get("origin") if isinstance(feat.get("origin"), str) else "")
                hj = ",".join(origin_hanja(origin, len(stem)))
                hom = int(feat["homonym_number"]) if str(feat.get("homonym_number", "")).isdigit() else 0
                senses = L(e.get("Sense"))
                first_def = nfc(fm(senses[0].get("feat")).get("definition")) if senses else ""
                eid = int(e["val"])
                db.execute("INSERT OR REPLACE INTO ko_entry VALUES(?,?,?,?,?,?,?,?,?)",
                           (eid, lemma, stem, pos, hom, LEVEL.get(feat.get("vocabularyLevel"), 4), hj, origin,
                            first_def[:80]))
                n_ent += 1
                n_hanja += bool(hj)
                for si, s in enumerate(senses, 1):
                    sdef = nfc(fm(s.get("feat")).get("definition"))[:60]
                    for q in L(s.get("Equivalent")):
                        qf = fm(q["feat"])
                        if qf.get("language") != "일본어":
                            continue
                        for reading, kanji in parse_equiv(qf.get("lemma", "")):
                            n_eq += 1
                            r = resolve(reading, kanji)
                            if r:
                                n_ok += 1
                                db.execute("INSERT INTO ko_ja VALUES(?,?,?,?,?,?,?)",
                                           (eid, si, r[0], r[1], json.dumps(r[2]), r[3], sdef))
            del d
            print(f"  {name}: 표제어 {n_ent}", flush=True)
    db.executescript("""
        CREATE INDEX ix_entry_stem ON ko_entry(stem);
        CREATE INDEX ix_entry_hanja ON ko_entry(hanja);
        CREATE INDEX ix_koja_entry ON ko_ja(entry_id);
        CREATE INDEX ix_koja_ja ON ko_ja(ja);
    """)
    db.executemany("INSERT INTO meta VALUES(?,?)", [("edition", edition), ("source", "한국어기초사전 (국립국어원)"),
                                                    ("license", "CC BY-SA 2.0 KR")])
    db.commit()
    db.close()
    tmp.replace(KRDICT_DB)
    print(f"[ok] {KRDICT_DB.name}: 단어 {n_ent} (원어 한자 {n_hanja}), 일본어 대역어 {n_eq} 중 JMdict 확인 {n_ok}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    build(a.force)


if __name__ == "__main__":
    main()
