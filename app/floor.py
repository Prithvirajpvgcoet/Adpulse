import json
import os

_TABLE_PATH = os.getenv("FLOOR_TABLE_PATH", "ml/floor_table.json")
_T: dict[str, float] = {}
if os.path.exists(_TABLE_PATH):
    with open(_TABLE_PATH) as f:
        _T = json.load(f)


def reload_table(path: str = _TABLE_PATH) -> None:
    global _T
    with open(path) as f:
        _T = json.load(f)


def lookup_with_source(pub: str, geo: str, device: str, hour: int) -> tuple[float, str]:
    k_seg = f"{pub}|{geo}|{device}|{hour}"
    if k_seg in _T:
        return _T[k_seg], "segment"
    k_gd = f"{geo}|{device}"
    if k_gd in _T:
        return _T[k_gd], "geo_device"
    if "*" in _T:
        return _T["*"], "global"
    return 1.0, "default"


def lookup(pub: str, geo: str, device: str, hour: int) -> float:
    val, _ = lookup_with_source(pub, geo, device, hour)
    return val
