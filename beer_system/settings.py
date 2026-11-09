import os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def db_path() -> Path:
    p = Path(os.getenv("BEER_DB_PATH", "data/beer.db"))
    return p if p.is_absolute() else ROOT / p

def current_mode() -> str:
    mode = os.getenv("BEER_MODE", "demo")
    if mode not in {"demo", "live"}:
        raise ValueError("BEER_MODE must be demo or live")
    return mode
