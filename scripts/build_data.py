"""데이터 준비 스크립트.

1. Unicode Unihan.zip → data/hanja_hangul.tsv (한자 → 한국 한자음)
2. JMdict (scriptin/jmdict-simplified JSON) → data/jmdict.sqlite
   - entries : 표제어, 읽기, 품사, 영어 뜻
   - forms   : 표기/읽기 → 항목
   - hangul  : 한자 표기의 한국 한자음 → 항목  (한→일 한자어 직역의 핵심 색인)

사용법:  python scripts/build_data.py  [--force]
"""
from __future__ import annotations

import argparse
import io
import json
import sqlite3
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from kojalit.paths import DATA, HANJA_TSV, JMDICT_DB, KYUJI_TSV, RAW  # noqa: E402

UNIHAN_URL = "https://www.unicode.org/Public/UCD/latest/ucd/Unihan.zip"
JMDICT_RELEASE_API = "https://api.github.com/repos/scriptin/jmdict-simplified/releases/latest"
UA = {"User-Agent": "kojalit-build-script"}

# 신자체 → 구자체/번체 계열만 사용 (의미 변이체까지 넣으면 엉뚱한 음이 섞인다)
VARIANT_FIELDS = ("kJapaneseOldVariant", "kTraditionalVariant")


def download(url: str, dest: Path) -> None:
    print(f"  다운로드: {url}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req) as r, dest.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)


def jmdict_url() -> str:
    req = urllib.request.Request(JMDICT_RELEASE_API, headers=UA)
    with urllib.request.urlopen(req) as r:
        rel = json.load(r)
    for a in rel["assets"]:
        n = a["name"]
        if n.startswith("jmdict-eng-") and "common" not in n and n.endswith(".json.zip"):
            return a["browser_download_url"]
    raise RuntimeError("jmdict-eng JSON 릴리스 파일을 찾지 못했습니다")


def _cp(s: str) -> str:
    return chr(int(s.split("<")[0][2:], 16))


def build_hanja(force: bool) -> None:
    if HANJA_TSV.exists() and not force:
        print(f"[skip] {HANJA_TSV.name}")
        return
    z = RAW / "Unihan.zip"
    if not z.exists():
        download(UNIHAN_URL, z)
    readings: dict[str, list[str]] = {}
    variants: dict[str, list[str]] = {}
    old2new: dict[str, str] = {}
    with zipfile.ZipFile(z) as zf:
        for line in io.TextIOWrapper(zf.open("Unihan_Readings.txt"), encoding="utf-8"):
            if line.startswith("#") or "\tkHangul\t" not in line:
                continue
            cp, _, val = line.rstrip("\n").split("\t")
            readings[_cp(cp)] = [v.split(":")[0] for v in val.split()]
        for line in io.TextIOWrapper(zf.open("Unihan_Variants.txt"), encoding="utf-8"):
            if line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 3 and parts[1] == "kJapaneseOldVariant":
                for v in parts[2].split():
                    old2new.setdefault(_cp(v), _cp(parts[0]))
            if len(parts) == 3 and parts[1] in VARIANT_FIELDS:
                variants.setdefault(_cp(parts[0]), []).extend(_cp(v) for v in parts[2].split())
    rows = 0
    with HANJA_TSV.open("w", encoding="utf-8", newline="\n") as f:
        chars = set(readings) | set(variants)
        for ch in sorted(chars):
            rs: list[str] = list(readings.get(ch, []))
            for v in variants.get(ch, []):
                for r in readings.get(v, []):
                    if r not in rs:
                        rs.append(r)
            if rs:
                f.write(f"{ch}\t{','.join(rs)}\n")
                rows += 1
    with KYUJI_TSV.open("w", encoding="utf-8", newline="\n") as f:
        for old, new in sorted(old2new.items()):
            if old != new:
                f.write(f"{old}\t{new}\n")
    print(f"[ok] {HANJA_TSV.name}: {rows} 글자, {KYUJI_TSV.name}: {len(old2new)} 쌍")


def build_jmdict(force: bool) -> None:
    if JMDICT_DB.exists() and not force:
        print(f"[skip] {JMDICT_DB.name}")
        return
    z = RAW / "jmdict.zip"
    if not z.exists():
        download(jmdict_url(), z)
    with zipfile.ZipFile(z) as zf:
        name = next(n for n in zf.namelist() if n.endswith(".json"))
        print(f"  JSON 읽는 중: {name}")
        with zf.open(name) as f:
            data = json.load(f)

    from kojalit import hanja  # Unihan 표가 먼저 있어야 함

    tmp = JMDICT_DB.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(
        """
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE entries(id INTEGER PRIMARY KEY, headword TEXT, reading TEXT,
                             kanji TEXT, kana TEXT, pos TEXT, gloss TEXT, common INTEGER, uk INTEGER);
        CREATE TABLE forms(form TEXT, id INTEGER, is_kana INTEGER, common INTEGER);
        CREATE TABLE hangul(hangul TEXT, id INTEGER, form TEXT, common INTEGER, rank INTEGER);
        """
    )
    db.execute("INSERT INTO meta VALUES('jmdict_version', ?)", (data.get("version"),))
    db.execute("INSERT INTO meta VALUES('dict_date', ?)", (data.get("dictDate"),))
    e_rows, f_rows, h_rows = [], [], []
    for w in data["words"]:
        wid = int(w["id"])
        kanji = [k for k in w["kanji"] if not set(k["tags"]) & {"sK", "iK"}]
        kana = [k for k in w["kana"] if not set(k["tags"]) & {"sk", "ik"}]
        if not kana:
            kana = w["kana"]
        pos: list[str] = []
        for s in w["sense"]:
            for p in s["partOfSpeech"]:
                if p not in pos:
                    pos.append(p)
        glosses = []
        for s in w["sense"][:3]:
            glosses.append("; ".join(g["text"] for g in s["gloss"][:3]))
        common = int(any(k["common"] for k in kanji) or any(k["common"] for k in kana))
        head = kanji[0]["text"] if kanji else kana[0]["text"]
        uk = any("uk" in s["misc"] for s in w["sense"][:1])  # 보통 가나로 씀
        if uk:
            head = kana[0]["text"]
        e_rows.append((wid, head, kana[0]["text"], json.dumps([k["text"] for k in kanji], ensure_ascii=False),
                       json.dumps([k["text"] for k in kana], ensure_ascii=False),
                       json.dumps(pos), " / ".join(glosses), common, int(uk)))
        for k in kanji:
            f_rows.append((k["text"], wid, 0, int(k["common"])))
            if hanja.is_all_kanji(k["text"]) and len(k["text"]) <= 6:
                for rank, h in enumerate(hanja.word_readings(k["text"], limit=8)):
                    h_rows.append((h, wid, k["text"], int(k["common"]), rank))
        for k in kana:
            f_rows.append((k["text"], wid, 1, int(k["common"])))
    db.executemany("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?)", e_rows)
    db.executemany("INSERT INTO forms VALUES(?,?,?,?)", f_rows)
    db.executemany("INSERT INTO hangul VALUES(?,?,?,?,?)", h_rows)
    db.executescript(
        """
        CREATE INDEX ix_forms ON forms(form);
        CREATE INDEX ix_hangul ON hangul(hangul);
        """
    )
    db.commit()
    db.close()
    tmp.replace(JMDICT_DB)
    print(f"[ok] {JMDICT_DB.name}: 항목 {len(e_rows)}, 표기 {len(f_rows)}, 한글음 색인 {len(h_rows)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="이미 있어도 다시 빌드")
    ap.add_argument("--no-krdict", action="store_true", help="한국어기초사전 색인을 만들지 않음")
    args = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    RAW.mkdir(exist_ok=True)
    build_hanja(args.force)
    build_jmdict(args.force)
    if not args.no_krdict:  # JMdict 색인이 있어야 일본어 대역어를 확인할 수 있으므로 마지막에
        import build_krdict

        build_krdict.build(args.force)


if __name__ == "__main__":
    main()
