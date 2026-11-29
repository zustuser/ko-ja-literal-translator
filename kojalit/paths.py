from pathlib import Path
import os

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("KOJALIT_DATA", ROOT / "data"))
RAW = DATA / "raw"
HANJA_TSV = DATA / "hanja_hangul.tsv"
KYUJI_TSV = DATA / "kyuji_shinji.tsv"
JMDICT_DB = DATA / "jmdict.sqlite"
KRDICT_DB = DATA / "krdict.sqlite"
AI_DICT_DIR = DATA / "ai_dict"
