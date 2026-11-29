"""AI 비공식 한국어–일본어 사전 관리 도구 (JMdict 기반).

  python scripts/build_ai_dict.py validate
      data/ai_dict/*.tsv 의 일본어 표제어를 JMdict 에서 찾아 jmdict_id 를 채우고,
      JMdict 에 없는 항목을 보고한다.

  python scripts/build_ai_dict.py generate --text corpus.txt [--limit 200]
  python scripts/build_ai_dict.py generate --words words.txt
      한국어 문장/단어 목록에서 사전에 없는 말을 골라 Claude 에게 일본어 대응어를 묻고,
      JMdict 로 검증된 항목만 data/ai_dict/generated.tsv 에 추가한다.
      (ANTHROPIC_API_KEY 또는 `ant auth login` 자격 증명 필요)

생성된 항목은 AI 가 만든 비공식 데이터다. 사람이 검토한 뒤 core.tsv / sino.tsv 로 옮기는 것을 권장한다.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kojalit import aidict, jmdict  # noqa: E402
from kojalit.aidict import FIELDS  # noqa: E402
from kojalit.paths import AI_DICT_DIR  # noqa: E402

MODEL = "claude-opus-5-5"
GENERATED = AI_DICT_DIR / "generated.tsv"
USER = AI_DICT_DIR / "user.tsv"
CONTENT_TAGS = {"NNG", "NNP", "NNB", "NP", "VV", "VA", "MAG", "MAJ", "MM", "IC", "XR"}

SYSTEM = """You build an unofficial Korean→Japanese lexicon that is keyed to JMdict.
For each Korean word, list its common senses and the Japanese word that best matches each sense.
Rules:
- `ko` is the Korean dictionary form (verbs/adjectives end in 다). `ko_pos` is the Kiwi tag given to you.
- `ja` must be a headword that exists in JMdict, written the way JMdict writes it (kanji form if one is common).
- `ja_pos` is the JMdict part-of-speech code of that word (n, v1, v5k, v5k-s, v5r, vs-i, vk, adj-i, adj-ix, adj-na, adv, pn, conj, int, exp …).
- `hanja`: if the Korean word is Sino-Korean, its hanja in Korean (traditional) form; otherwise an empty string.
- `note`: a short Korean gloss (≤ 12 characters) that tells the senses apart, e.g. 동물, 신체.
- Homonyms and polysemous words get one row per sense. At most 4 rows per Korean word.
- If no sensible Japanese counterpart exists, return no rows for that word."""


def _rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def _write(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) or "" for k in FIELDS})


def match_jmdict(ja: str, ja_pos: str) -> jmdict.Entry | None:
    ents = jmdict.by_form(ja)
    if not ents:
        return None
    for e in ents:
        if ja_pos and (ja_pos in e.pos or ja_pos.split("-")[0] in {p.split("-")[0] for p in e.pos}):
            return e
    return ents[0]


def cmd_validate(_args) -> int:
    missing = 0
    for p in sorted(AI_DICT_DIR.glob("*.tsv")):
        rows = _rows(p)
        for r in rows:
            if not r.get("ko") and not r.get("ja") or (r.get("ko") or "").startswith("#"):
                continue
            if not r.get("ja") or not r.get("ko"):
                print(f"  [미완성] {p.name}: {r.get('ko') or '?'} → {r.get('ja') or '?'}")
                continue
            e = match_jmdict(r["ja"], r["ja_pos"])
            if e is None:
                missing += 1
                r["jmdict_id"] = ""
                print(f"  [JMdict 없음] {p.name}: {r['ko']} → {r['ja']} ({r['ja_pos']})")
            else:
                r["jmdict_id"] = str(e.id)
        _write(p, rows)
        print(f"[ok] {p.name}: {sum(1 for r in rows if r.get('ko') and not r['ko'].startswith('#'))} 항목")
    print(f"JMdict 에 없는 항목: {missing}")
    return 0


def _candidate_words(args) -> list[tuple[str, str]]:
    from kiwipiepy import Kiwi

    known = {(e.ko_stem, e.ko_pos) for e in aidict.entries()}
    words: dict[tuple[str, str], int] = {}
    if args.words:
        kiwi = Kiwi()
        for line in Path(args.words).read_text(encoding="utf-8").splitlines():
            w = line.strip()
            if not w:
                continue
            toks = kiwi.tokenize(w)
            tag = toks[0].tag.split("-")[0] if toks else "NNG"
            stem = w[:-1] if tag in ("VV", "VA") and w.endswith("다") else w
            words.setdefault((stem, tag), 0)
            words[(stem, tag)] += 1
    if args.text:
        kiwi = Kiwi()
        for t in kiwi.tokenize(Path(args.text).read_text(encoding="utf-8")):
            tag = t.tag.split("-")[0]
            if tag in CONTENT_TAGS and len(t.form) > 0:
                words[(t.form, tag)] = words.get((t.form, tag), 0) + 1
    todo = [(w, t) for (w, t), _ in sorted(words.items(), key=lambda kv: -kv[1]) if (w, t) not in known]
    return todo[: args.limit]


def cmd_missing(args) -> int:
    from kojalit import gaps
    from kojalit.translator import Translator, detect_direction

    text = Path(args.text).read_text(encoding="utf-8") if args.text else "\n".join(args.sentence)
    tr = Translator()
    ko = "\n".join(l for l in text.splitlines() if detect_direction(l) == "ko2ja")
    ja = "\n".join(l for l in text.splitlines() if detect_direction(l) == "ja2ko")
    rows = gaps.missing_ko(ko, tr.kiwi) + gaps.missing_ja(ja, tr.tagger)
    if not rows:
        print("빈틈 없음: 모든 단어가 AI 사전 또는 한자음으로 처리됩니다.")
        return 0
    print(f"사전에 없는 단어 {len(rows)}개 (빈도순):")
    for r in rows:
        word = r["ko"] or r["ja"]
        pos = r["ko_pos"] or r["ja_pos"]
        print(f"  {r['_count']:>3}×  {word} ({pos}) — {r['_why']}")
    if args.append:
        existing = _rows(USER) if USER.exists() else []
        have = {(r.get("ko"), r.get("ja")) for r in existing}
        new = [r for r in rows if (r["ko"], r["ja"]) not in have]
        _write(USER, existing + new)
        print(f"\n{USER.relative_to(ROOT)} 에 {len(new)}줄 추가했습니다. 빈 칸(ja 또는 ko, 품사)을 채우면 바로 반영됩니다.")
    else:
        print("\n--append 를 붙이면 data/ai_dict/user.tsv 에 채워 넣을 양식으로 추가합니다.")
    return 0


def cmd_generate(args) -> int:
    import anthropic
    from pydantic import BaseModel

    class Row(BaseModel):
        ko: str
        ko_pos: str
        ja: str
        ja_pos: str
        hanja: str
        note: str

    class Batch(BaseModel):
        rows: list[Row]

    todo = _candidate_words(args)
    if not todo:
        print("새로 물어볼 단어가 없습니다.")
        return 0
    client = anthropic.Anthropic()
    existing = _rows(GENERATED) if GENERATED.exists() else []
    added = rejected = 0
    for i in range(0, len(todo), args.batch):
        chunk = todo[i:i + args.batch]
        listing = "\n".join(f"- {w + ('다' if t in ('VV', 'VA') else '')} ({t})" for w, t in chunk)
        resp = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium"},
            system=SYSTEM,
            messages=[{"role": "user", "content": f"Korean words:\n{listing}"}],
            output_format=Batch,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            print(f"  [건너뜀] 응답 없음 (stop_reason={resp.stop_reason})")
            continue
        for r in resp.parsed_output.rows:
            e = match_jmdict(r.ja, r.ja_pos)
            if e is None:
                rejected += 1
                print(f"  [거부: JMdict 없음] {r.ko} → {r.ja}")
                continue
            existing.append({**r.model_dump(), "jmdict_id": str(e.id)})
            added += 1
        _write(GENERATED, existing)
        print(f"  {i + len(chunk)}/{len(todo)} 단어 처리 — 추가 {added}, 거부 {rejected}")
    print(f"[ok] {GENERATED.name} 에 {added} 항목 추가 (JMdict 미검증으로 거부 {rejected})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate", help="JMdict 대조 + jmdict_id 채우기")
    m = sub.add_parser("missing", help="문장/파일에서 사전에 없는 단어 찾기 (API 불필요)")
    m.add_argument("sentence", nargs="*", help="문장 (여러 개 가능)")
    m.add_argument("--text", help="한국어·일본어 텍스트 파일 (UTF-8)")
    m.add_argument("--append", action="store_true", help="data/ai_dict/user.tsv 에 빈 양식으로 추가")
    g = sub.add_parser("generate", help="Claude 로 새 항목 생성")
    g.add_argument("--text", help="한국어 말뭉치 파일 (UTF-8)")
    g.add_argument("--words", help="한 줄에 한 단어씩 적은 파일")
    g.add_argument("--limit", type=int, default=200)
    g.add_argument("--batch", type=int, default=40)
    args = ap.parse_args()
    if args.cmd == "generate" and not (args.text or args.words):
        ap.error("--text 또는 --words 가 필요합니다")
    if args.cmd == "missing" and not (args.text or args.sentence):
        ap.error("문장 또는 --text 가 필요합니다")
    return {"validate": cmd_validate, "generate": cmd_generate, "missing": cmd_missing}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
