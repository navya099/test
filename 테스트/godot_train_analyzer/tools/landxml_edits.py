"""Validate reusable LandXML editing recipes for bake_world.py."""

import math
from pathlib import Path


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _source(value, directory, label, *, anchor=False):
    required = {"path", "station_m"} if anchor else {"path"}
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - (required | {"alignment", "elevation_offset_m"}):
        raise ValueError(f"{label}: expected {', '.join(sorted(required))} and optional alignment and elevation_offset_m")
    filename = value["path"]
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError(f"{label}: path must be a filename")
    selector = value.get("alignment")
    if selector is not None and not ((isinstance(selector, str) and selector.strip()) or (type(selector) is int and selector > 0)):
        raise ValueError(f"{label}: alignment must be a LandXML name or a 1-based index")
    if not _number(value.get("elevation_offset_m", 0)) or (anchor and not _number(value["station_m"])):
        raise ValueError(f"{label}: station and elevation offset must be finite metres")
    return {**value, "path": directory / Path(filename)}


def _anchor(value, directory, label):
    if isinstance(value, dict) and "path" in value:
        return _source(value, directory, label, anchor=True)
    if _number(value):
        return {"height_m": value}
    if (not isinstance(value, dict) or value.keys() - {"height_m", "grade_per_mille"}
            or not _number(value.get("height_m")) or not _number(value.get("grade_per_mille", 0))):
        raise ValueError(f"{label}: expected a height or a reference LandXML station")
    return value


def read_edit(value, directory, label):
    if not isinstance(value, dict) or not value or value.keys() - {"trim", "profile"}:
        raise ValueError(f"{label}: edit accepts trim and profile")
    result = {}
    if "trim" in value:
        bounds = value["trim"]
        if not isinstance(bounds, list) or len(bounds) != 2 or not all(map(_number, bounds)) or bounds[0] >= bounds[1]:
            raise ValueError(f"{label}: edit.trim requires two increasing LandXML stations in metres")
        result["trim"] = tuple(bounds)
    if "profile" in value:
        profile = value["profile"]
        if not isinstance(profile, dict) or not profile or profile.keys() - {"reference", "start", "end"}:
            raise ValueError(f"{label}: edit.profile accepts reference, start and end")
        anchors = {side: _anchor(profile[side], directory, f"{label}: profile.{side}")
                   for side in ("start", "end") if side in profile}
        if "reference" in profile:
            if any(anchor.keys() != {"height_m"} for anchor in anchors.values()):
                raise ValueError(f"{label}: a projected profile accepts optional endpoint heights")
            anchors["reference"] = _source(profile["reference"], directory, f"{label}: profile.reference")
        elif anchors.keys() != {"start", "end"}:
            raise ValueError(f"{label}: profile requires both endpoints or a reference")
        result["profile"] = anchors
    return result
