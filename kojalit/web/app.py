"""로컬 웹 UI.

    python -m kojalit.web            # http://127.0.0.1:8765
    python -m kojalit.web --port 9000 --open
"""
from __future__ import annotations

import argparse
import webbrowser
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import __version__, aidict, jmdict, krdict
from ..translator import Translator

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="kojalit — 한일 직역 번역기", version=__version__)
_tr = Translator()


class Req(BaseModel):
    text: str = Field(..., max_length=5000)
    direction: str = "auto"
    mode: str = "literal"
    max_cands: int = Field(5, ge=1, le=12)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/info")
def info():
    m = jmdict.meta()
    return {"version": __version__, "jmdict": m.get("jmdict_version"), "jmdict_date": m.get("dict_date"),
            "ai_dict_entries": len(aidict.entries()), "krdict": krdict.meta().get("edition")}


@app.post("/api/translate")
def api_translate(req: Req):
    if not req.text.strip():
        return {"direction": req.direction, "source": req.text, "text": "", "phrases": [], "notes": [],
                "ambiguous": 0}
    try:
        return _tr.translate(req.text, req.direction, req.mode, req.max_cands).to_dict()
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


def main():
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="브라우저 열기")
    a = ap.parse_args()
    print("형태소 분석기 로딩 중…")
    _tr.translate("준비", "ko2ja")
    _tr.translate("準備", "ja2ko")
    url = f"http://{a.host}:{a.port}"
    print(f"kojalit 웹: {url}")
    if a.open:
        webbrowser.open(url)
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
