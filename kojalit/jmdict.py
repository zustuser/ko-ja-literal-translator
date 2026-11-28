"""JMdict SQLite 색인 조회."""
from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from functools import lru_cache

from .paths import JMDICT_DB


@dataclass
class Entry:
    id: int
    headword: str
    reading: str
    kanji: list[str]
    kana: list[str]
    pos: list[str]
    gloss: str
    common: bool
    uk: bool
    form: str = ""          # 조회에 쓰인 표기
    rank: int = 0           # 한글음 대표음 조합 순위 (0 = 모든 글자 대표음)
    extra: dict = field(default_factory=dict)

    @property
    def is_suru(self) -> bool:
        return "vs" in self.pos or "vs-s" in self.pos

    @property
    def is_na(self) -> bool:
        return "adj-na" in self.pos

    def verb_class(self) -> str | None:
        for p in self.pos:
            if p.startswith(("v1", "v5", "vk", "vs-i", "vz")) or p == "adj-i" or p == "adj-ix":
                return p
        return None


_local = threading.local()


def _db() -> sqlite3.Connection:
    con = getattr(_local, "con", None)
    if con is None:
        if not JMDICT_DB.exists():
            raise FileNotFoundError(
                f"{JMDICT_DB} 가 없습니다. 먼저 `python scripts/build_data.py` 를 실행하세요."
            )
        con = sqlite3.connect(f"file:{JMDICT_DB}?mode=ro", uri=True, check_same_thread=False)
        _local.con = con
    return con


def _row_to_entry(r, form="", rank=0) -> Entry:
    return Entry(r[0], r[1], r[2], json.loads(r[3]), json.loads(r[4]), json.loads(r[5]),
                 r[6], bool(r[7]), bool(r[8]), form=form, rank=rank)


_COLS = "e.id, e.headword, e.reading, e.kanji, e.kana, e.pos, e.gloss, e.common, e.uk"


@lru_cache(maxsize=20000)
def by_hangul(hangul: str) -> tuple[Entry, ...]:
    """한국 한자음(한글) → 같은 한자를 쓰는 JMdict 항목들 (가나 표기만 쓰는 말은 뒤로)."""
    rows = _db().execute(
        f"SELECT {_COLS}, h.form, h.rank FROM hangul h JOIN entries e ON e.id = h.id "
        "WHERE h.hangul = ? ORDER BY h.common DESC, e.uk, h.rank, e.common DESC, e.id",
        (hangul,),
    ).fetchall()
    seen, out = set(), []
    for r in rows:
        key = (r[9], r[0])
        if key in seen:
            continue
        seen.add(key)
        out.append(_row_to_entry(r, form=r[9], rank=r[10]))
    return tuple(out)


@lru_cache(maxsize=20000)
def by_form(form: str) -> tuple[Entry, ...]:
    """일본어 표기(한자 또는 가나) → JMdict 항목들."""
    rows = _db().execute(
        f"SELECT {_COLS} FROM forms f JOIN entries e ON e.id = f.id "
        "WHERE f.form = ? ORDER BY f.common DESC, e.common DESC, e.id",
        (form,),
    ).fetchall()
    seen, out = set(), []
    for r in rows:
        if r[0] in seen:
            continue
        seen.add(r[0])
        out.append(_row_to_entry(r, form=form))
    return tuple(out)


def meta() -> dict[str, str]:
    try:
        return dict(_db().execute("SELECT key, value FROM meta").fetchall())
    except FileNotFoundError:
        return {}
