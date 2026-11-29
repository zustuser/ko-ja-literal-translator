"""한국어기초사전(국립국어원, CC BY-SA 2.0 KR) 조회.

data/krdict.sqlite (scripts/build_krdict.py 로 생성)가 없으면 모든 조회가 빈 결과를 돌려준다
— 선택 데이터이므로 없어도 번역기는 동작한다.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass
from functools import lru_cache

from .paths import KRDICT_DB

_local = threading.local()


@dataclass(frozen=True)
class KrSense:
    entry_id: int
    lemma: str          # 표제어 (용언은 -다)
    stem: str
    pos: str            # Kiwi 품사
    homonym: int
    level: int          # 1 초급 · 2 중급 · 3 고급 · 4 없음
    hanja: tuple[str, ...]
    ja: str             # JMdict 표제어 ('' 이면 이 뜻에는 일본어 대역어 없음)
    ja_pos: tuple[str, ...]
    sense: int
    definition: str

    @property
    def note(self) -> str:
        return self.definition[:24] + ("…" if len(self.definition) > 24 else "")


def available() -> bool:
    return KRDICT_DB.exists()


def _db():
    con = getattr(_local, "con", None)
    if con is None and KRDICT_DB.exists():
        con = sqlite3.connect(f"file:{KRDICT_DB}?mode=ro", uri=True, check_same_thread=False)
        _local.con = con
    return con


def _group(pos: str) -> tuple[str, ...]:
    pos = pos.split("-")[0]
    if pos in ("VV", "VA", "VX", "XSV", "XSA"):
        return ("VV", "VA", "VX")
    if pos in ("NNG", "NNP", "XR", "SN"):
        return ("NNG",)
    return (pos,)


_COLS = ("e.id, e.lemma, e.stem, e.pos, e.homonym, e.level, e.hanja, "
         "COALESCE(j.ja, ''), COALESCE(j.ja_pos, '[]'), COALESCE(j.sense, 0), COALESCE(j.definition, e.definition)")


def _rows(sql: str, args) -> tuple[KrSense, ...]:
    con = _db()
    if con is None:
        return ()
    out = []
    for r in con.execute(sql, args).fetchall():
        out.append(KrSense(r[0], r[1], r[2], r[3], r[4], r[5], tuple(h for h in r[6].split(",") if h),
                           r[7], tuple(json.loads(r[8])), r[9], r[10] or ""))
    return tuple(out)


@lru_cache(maxsize=50000)
def lookup(stem: str, pos: str) -> tuple[KrSense, ...]:
    """어간 + Kiwi 품사 → 뜻 목록 (등급 → 동형어 번호 → 뜻 번호 순)."""
    grp = _group(pos)
    q = ",".join("?" * len(grp))
    return _rows(f"SELECT {_COLS} FROM ko_entry e LEFT JOIN ko_ja j ON j.entry_id = e.id "
                 f"WHERE e.stem = ? AND e.pos IN ({q}) ORDER BY e.level, e.homonym, j.sense", (stem, *grp))


def hanja_of(stem: str, pos: str) -> list[str]:
    """한국어 단어의 원어 한자 (일본 신자체), 등급·동형어 순서."""
    out: list[str] = []
    for s in lookup(stem, pos):
        for h in s.hanja:
            if h not in out:
                out.append(h)
    return out


def ja_words(stem: str, pos: str) -> list[KrSense]:
    """일본어 대역어가 있는 뜻만, 같은 일본어는 한 번만."""
    seen, out = set(), []
    for s in lookup(stem, pos):
        if s.ja and s.ja not in seen:
            seen.add(s.ja)
            out.append(s)
    return out


@lru_cache(maxsize=50000)
def reverse(ja: str) -> tuple[KrSense, ...]:
    """일본어 표제어 → 이 말을 대역어로 갖는 한국어 뜻 (등급 순)."""
    return _rows(f"SELECT {_COLS} FROM ko_ja j JOIN ko_entry e ON e.id = j.entry_id "
                 "WHERE j.ja = ? ORDER BY e.level, e.homonym, j.sense", (ja,))


def meta() -> dict:
    con = _db()
    return dict(con.execute("SELECT key, value FROM meta").fetchall()) if con else {}
