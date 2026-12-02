"""Pure validation rules for the Stage 2 design workspace."""
import math

CATEGORIES = {"vest", "short_sleeve_tee", "long_sleeve_tee", "sweatshirt", "sweater", "coat", "shirt", "skirt", "pants", "dress", "other"}
REGION_CATEGORIES = {"garment", "collar", "cuff", "hem", "pattern", "fabric", "trim", "pocket", "other"}
GENDERS = {"girl", "boy", "unisex"}
AGE_BANDS = {"small", "medium", "large"}
SEASONS = {"spring_autumn", "summer", "winter"}
VIEWS = {"front", "front_back"}


def validate_rect(rect):
    if set(rect) != {"x", "y", "w", "h"}:
        raise ValueError("invalid_rect")
    values = [rect[key] for key in ("x", "y", "w", "h")]
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
           for value in values):
        raise ValueError("invalid_rect")
    x, y, w, h = values
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 1.000001 or y + h > 1.000001:
        raise ValueError("invalid_rect")
    return {key: float(rect[key]) for key in ("x", "y", "w", "h")}


def validate_text(value, maximum, required=False):
    if not isinstance(value, str) or len(value) > maximum or (required and not value.strip()):
        raise ValueError("invalid_text")
    return value.strip()


def validate_region(category, label, rect):
    if category not in REGION_CATEGORIES:
        raise ValueError("invalid_region_category")
    return validate_text(label, 120), validate_rect(rect)


def validate_task(payload):
    for key, allowed in (("category", CATEGORIES), ("gender", GENDERS), ("age_band", AGE_BANDS),
                         ("launch_season", SEASONS), ("view_mode", VIEWS)):
        if payload[key] not in allowed:
            raise ValueError("invalid_" + key)
    validate_text(payload["name"], 120, required=True)
    validate_text(payload.get("garment_instruction", ""), 4000)


def validate_placement(payload, region_category, task_view):
    validate_rect(payload["rect"])
    if payload["target_view"] not in ("front", "back") or (task_view == "front" and payload["target_view"] == "back"):
        raise ValueError("invalid_target_view")
    if region_category == "garment":
        raise ValueError("garment_is_base_only")
    expected_mode = "fabric" if region_category == "fabric" else "detail"
    if payload["mode"] != expected_mode:
        raise ValueError("invalid_placement_mode")
    if payload["scope"] not in ("region", "whole") or (payload["scope"] == "whole" and expected_mode != "fabric"):
        raise ValueError("invalid_placement_scope")
    validate_text(payload.get("instruction", ""), 2000)
    angle=payload.get("rotation_deg",0)
    if isinstance(angle,bool) or not isinstance(angle,(int,float)) or not math.isfinite(angle) or not -180<=angle<=180:
        raise ValueError("invalid_rotation")
    if payload.get("body_side") not in (None,"left","right","center"):
        raise ValueError("invalid_body_side")
    if not isinstance(payload.get("z_index", 0), int) or isinstance(payload.get("z_index", 0), bool):
        raise ValueError("invalid_z_index")


def mirror_rect(rect):
    """Return the corresponding bounding box across the garment canvas center line."""
    source = validate_rect(rect)
    mirrored = {**source, "x": round(1 - source["x"] - source["w"], 9)}
    if source["x"] < mirrored["x"] + mirrored["w"] and mirrored["x"] < source["x"] + source["w"]:
        raise ValueError("symmetric_placement_overlap")
    return validate_rect(mirrored)
