"""Shop settings live in a JSON file so a tailor can change them without code."""
import json
import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@lru_cache
def get_config() -> dict:
    path = Path(os.getenv("SHOP_CONFIG") or ROOT / "config" / "shop.json")
    config = json.loads(path.read_text(encoding="utf-8"))
    # Each file in config/languages adds one spoken language; no code change needed.
    config["languages"] = {f.stem: json.loads(f.read_text(encoding="utf-8"))
                           for f in sorted((ROOT / "config" / "languages").glob("*.json"))}
    return config
