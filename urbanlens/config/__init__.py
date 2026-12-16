"""Central scoring configuration. Edit scoring.json, or point URBANLENS_SCORING_CONFIG at a copy."""
import json
import os
from pathlib import Path

PATH = Path(os.getenv("URBANLENS_SCORING_CONFIG", str(Path(__file__).with_name("scoring.json"))))


def load(path: Path = PATH) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate(data)
    return data


def validate(cfg: dict) -> None:
    res = sum(p["weight"] for p in cfg["residential"]["parameters"])
    if abs(res - 100) > 1e-6:
        raise ValueError(f"Residential weights sum to {res}, expected 100")
    keys = {p["key"] for p in cfg["commercial"]["parameters"]}
    for name, cat in {"default": {"weights": cfg["commercial"]["default_weights"]},
                      **cfg["commercial"]["categories"]}.items():
        w = cat["weights"]
        if set(w) != keys:
            raise ValueError(f"Commercial category {name} must weight exactly {sorted(keys)}")
        if abs(sum(w.values()) - 100) > 1e-6:
            raise ValueError(f"Commercial category {name} weights sum to {sum(w.values())}, expected 100")
    for p in cfg["residential"]["parameters"]:
        if abs(sum(i["weight"] for i in p["indicators"]) - 1) > 1e-6:
            raise ValueError(f"Indicator weights of {p['key']} must sum to 1")


CONFIG = load()
