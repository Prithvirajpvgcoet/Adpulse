import json
import os
from typing import Any

_TABLE_PATH = os.getenv("FLOOR_TABLE_PATH", "ml/floor_table.json")
_T: dict[str, Any] = {}
if os.path.exists(_TABLE_PATH):
    with open(_TABLE_PATH) as f:
        _T = json.load(f)


def reload_table(path: str = _TABLE_PATH) -> None:
    global _T
    with open(path) as f:
        _T = json.load(f)


def _unpack(entry: Any, source: str) -> dict[str, Any]:
    if isinstance(entry, dict):
        return {
            "floor": float(entry["floor"]),
            "source": source,
            "p_fill": entry.get("p_fill"),
            "expected_revenue": entry.get("expected_revenue"),
        }
    return {"floor": float(entry), "source": source, "p_fill": None, "expected_revenue": None}


def lookup_detail(pub: str, geo: str, device: str, hour: int) -> dict[str, Any]:
    k_seg = f"{pub}|{geo}|{device}|{hour}"
    if k_seg in _T:
        return _unpack(_T[k_seg], "segment")
    k_gd = f"{geo}|{device}"
    if k_gd in _T:
        return _unpack(_T[k_gd], "geo_device")
    if "*" in _T:
        return _unpack(_T["*"], "global")
    return {"floor": 1.0, "source": "default", "p_fill": None, "expected_revenue": None}


def lookup_with_source(pub: str, geo: str, device: str, hour: int) -> tuple[float, str]:
    d = lookup_detail(pub, geo, device, hour)
    return d["floor"], d["source"]


def lookup(pub: str, geo: str, device: str, hour: int) -> float:
    return lookup_detail(pub, geo, device, hour)["floor"]
