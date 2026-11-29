"""AI 비공식 한국어–일본어 사전 (JMdict 기반).

data/ai_dict/*.tsv 를 읽는다. 열:
    ko        한국어 표제어 (용언은 기본형 '-다')
    ko_pos    Kiwi 품사 (NNG, NNB, NP, VV, VA, MAG, MM, IC, MAJ, XR …)
    ja        일본어 표제어 (JMdict 표기)
    ja_pos    JMdict 품사 코드 (n, v1, v5k, vs, adj-i, adj-na, adv, pn …)
    hanja     한국어 단어가 한자어일 때의 한자 표기 (예: 공부 → 工夫). 고유어는 비움
    note      뜻 구분 메모 (동음이의어 구분용, 화면에 표시)

이 사전은 AI(Claude)가 생성한 비공식 데이터이며, 일본어 쪽 표제어는
scripts/build_ai_dict.py 가 JMdict 에 실제로 있는지 검증해 jmdict_id 를 붙인다.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache

from .paths import AI_DICT_DIR

FIELDS = ["ko", "ko_pos", "ja", "ja_pos", "hanja", "note", "jmdict_id"]


@dataclass(frozen=True)
class AIEntry:
    ko: str
    ko_pos: str
    ja: str
    ja_pos: str
    hanja: str = ""
    note: str = ""
    jmdict_id: str = ""

    @property
    def ko_stem(self) -> str:
        if self.ko_pos in ("VV", "VA", "VX") and self.ko.endswith("다"):
            return self.ko[:-1]
        return self.ko


def _signature() -> tuple:
    """사전 파일 목록과 수정 시각 — 바뀌면 다시 읽는다 (웹 서버 재시작 불필요)."""
    return tuple((p.name, p.stat().st_mtime_ns) for p in sorted(AI_DICT_DIR.glob("*.tsv")))


def entries() -> tuple[AIEntry, ...]:
    return _load(_signature())


@lru_cache(maxsize=2)
def _load(sig: tuple) -> tuple[AIEntry, ...]:
    out: list[AIEntry] = []
    for p in sorted(AI_DICT_DIR.glob("*.tsv")):
        with p.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                if not row.get("ko") or row["ko"].startswith("#") or not (row.get("ja") or "").strip():
                    continue  # 주석 줄, 아직 일본어를 채우지 않은 줄은 건너뜀
                out.append(AIEntry(**{k: (row.get(k) or "").strip() for k in FIELDS}))
    return tuple(out)


def _pos_group(pos: str) -> str:
    pos = pos.split("-")[0]
    if pos in ("VV", "VA", "VX", "XSV", "XSA"):
        return "V"
    if pos.startswith("N") or pos in ("XR", "SN"):
        return "N"
    return pos


def _ko_index() -> dict[tuple[str, str], list[AIEntry]]:
    return _ko_index_for(entries())


def _ja_index() -> dict[str, list[AIEntry]]:
    return _ja_index_for(entries())


@lru_cache(maxsize=2)
def _ko_index_for(ents: tuple[AIEntry, ...]) -> dict[tuple[str, str], list[AIEntry]]:
    idx: dict[tuple[str, str], list[AIEntry]] = {}
    for e in ents:
        idx.setdefault((e.ko_stem, _pos_group(e.ko_pos)), []).append(e)
    return idx


@lru_cache(maxsize=2)
def _ja_index_for(ents: tuple[AIEntry, ...]) -> dict[str, list[AIEntry]]:
    idx: dict[str, list[AIEntry]] = {}
    for e in ents:
        idx.setdefault(e.ja, []).append(e)
    return idx


def lookup_ko(stem: str, pos: str) -> list[AIEntry]:
    """Kiwi 형태소(어간 + 품사) → AI 사전 항목."""
    return list(_ko_index().get((stem, _pos_group(pos)), []))


def lookup_ja(lemma: str) -> list[AIEntry]:
    return list(_ja_index().get(lemma, []))


def hanja_of(ko: str) -> list[str]:
    """한국어 한자어의 한자 표기 (AI 사전에 기록된 것)."""
    return [e.hanja for e in entries() if e.ko == ko and e.hanja]
