"""명령줄 사용:

    python -m kojalit "저는 학교에서 공부했습니다."
    python -m kojalit --dir ja2ko --mode meaning "私は日本語を勉強しています。"
    python -m kojalit --json "사기를 당했어요."
    echo "말이 빨리 달린다." | python -m kojalit
"""
from __future__ import annotations

import argparse
import json
import sys

from .translator import Translator


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="kojalit", description="한일 직역 번역기")
    ap.add_argument("text", nargs="*", help="번역할 문장 (없으면 표준 입력)")
    ap.add_argument("--dir", default="auto", choices=["auto", "ko2ja", "ja2ko"])
    ap.add_argument("--mode", default="literal", choices=["literal", "meaning"])
    ap.add_argument("-n", "--max", type=int, default=5, help="구마다 최대 후보 수")
    ap.add_argument("--json", action="store_true", help="JSON 으로 출력")
    a = ap.parse_args()
    lines = a.text if a.text else sys.stdin.read().splitlines()  # 인자 하나 = 문장 하나
    tr = Translator()
    for line in [x for x in lines if x.strip()]:
        r = tr.translate(line, a.dir, a.mode, a.max)
        if a.json:
            print(json.dumps(r.to_dict(), ensure_ascii=False))
            continue
        print(r.text)
        for p in r.phrases:
            if p.ambiguous:
                alts = " / ".join(f"{c.text or '∅'}" + (f"({c.note})" if c.note else "") for c in p.cands)
                print(f"  · {p.src} → {alts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
