"""Compile D:\\GitHub\\DiceGame_Dataset (config + mapping + MultiText) into fatedice_rules.json."""
import argparse
import json
import re
from pathlib import Path

TAG_RE = re.compile(r"<[^>]+>")


def clean_text(text: str, proper_vals=None) -> str:
    s = TAG_RE.sub("", str(text or "")).strip()
    if proper_vals:
        for idx, val in enumerate(proper_vals):
            s = s.replace(f"{{{idx}}}", str(val))
    return s


def load_textmap(multitext_path: Path) -> dict:
    if not multitext_path or not multitext_path.exists():
        return {}
    raw = json.loads(multitext_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        return {k: v for k, v in raw.items() if "FateDice" in str(k) or "DiceGame" in str(k)}
    tmap = {}
    for item in raw:
        key = item.get("Id") or item.get("Key") or ""
        if "FateDice" in str(key) or "DiceGame" in str(key):
            tmap[key] = item.get("Content") or item.get("Text") or ""
    return tmap


def _parse_num(val, default=0):
    m = re.search(r"-?\d+(?:\.\d+)?", str(val or ""))
    return float(m.group(0)) if m else float(default)


def parse_badge_effect_spec(badge_id: int, name: str, desc: str, proper_vals: list) -> dict:
    """Extract structured combat modifiers for a Collectible (收藏品) from its exact config text & ProperVal."""
    d = (desc or "").replace(" ", "")
    spec = {
        "badge_id": badge_id,
        "name": name,
        "single_1_bonus": 0,
        "single_5_bonus": 0,
        "per_die_bonus": 0,
        "straight_mult": 0.0,
        "pair_mult": 0.0,
        "triple_bonus": 0,
        "all_score_mult": 0.0,
        "settle_low_threshold": 0,
        "settle_low_bonus": 0,
        "settle_high_threshold": 0,
        "settle_high_mult": 0.0,
        "hot_dice_bonus": 0,
        "bust_keep_ratio": 0.0,
    }
    vals = [str(v) for v in (proper_vals or [])]

    if "点数为1" in d and "单方块" in d and "增加" in d:
        spec["single_1_bonus"] = int(_parse_num(vals[0] if vals else 25, 25))
    elif "点数为5" in d and "单方块" in d and "增加" in d:
        spec["single_5_bonus"] = int(_parse_num(vals[0] if vals else 25, 25))

    if "每选取1枚方块" in d and "额外获得" in d:
        m = re.search(r"额外获得(\d+)", d)
        if m:
            spec["per_die_bonus"] = int(m.group(1))

    if "顺子" in d and "%" in d and ("增加" in d or "提高" in d):
        pct = _parse_num(next((v for v in vals if "%" in v), vals[0] if vals else 10), 10)
        spec["straight_mult"] = round(pct / 100.0, 3)

    if ("对子" in d or "同点" in d) and "%" in d and ("增加" in d or "提高" in d):
        pct = _parse_num(next((v for v in vals if "%" in v), vals[0] if vals else 10), 10)
        spec["pair_mult"] = round(pct / 100.0, 3)

    if "首次选取「同点」" in d and "获得" in d:
        m = re.search(r"获得(\d+)", d)
        if m:
            spec["triple_bonus"] = int(m.group(1))

    if "获得的所有「分数」提高" in d and "%" in d:
        pct = _parse_num(next((v for v in vals if "%" in v), vals[0] if vals else 5), 5)
        spec["all_score_mult"] = round(pct / 100.0, 3)

    # Low-score settle bonus (e.g. 自律机兵: 低于900分 -> +150)
    m_low = re.search(r"(?:低于|小于)(\d+).*?(?:额外获得|增加)(\d+)", d)
    if m_low and "结算" in d:
        spec["settle_low_threshold"] = int(m_low.group(1))
        spec["settle_low_bonus"] = int(m_low.group(2))

    # High-score settle multiplier (e.g. 烹饪声骸: 高于1200分 -> +10%)
    m_high = re.search(r"(?:高于|大于)(\d+).*?(\d+)%", d)
    if m_high and "结算" in d:
        spec["settle_high_threshold"] = int(m_high.group(1))
        spec["settle_high_mult"] = round(int(m_high.group(2)) / 100.0, 3)

    if "连击" in d and ("额外获得" in d or "增加" in d) and "%" not in d:
        m_hd = re.search(r"(?:额外获得|增加)(\d+)", d)
        if m_hd:
            spec["hot_dice_bonus"] = int(m_hd.group(1))

    if "空掷" in d and "保留" in d and "%" in d:
        m_b = re.search(r"保留(\d+)%", d)
        if m_b:
            spec["bust_keep_ratio"] = round(int(m_b.group(1)) / 100.0, 3)

    return spec


CORE_BADGE_ARCHETYPE = {
    80894001: "fate",
    80894002: "deep_rock",
    80894003: "elixir",
    80894004: "resonance",
    80894005: "dance",
    80894006: "flame",
    80894007: "sleepless",
}


def compile_rules(dataset_dir: Path, multitext_path: Path, output_path: Path) -> dict:
    config_dir = dataset_dir / "config"
    mapping_dir = dataset_dir / "mapping"
    tmap = load_textmap(multitext_path)

    def read_cfg(name: str):
        return json.loads((config_dir / name).read_text(encoding="utf-8"))

    def read_map(name: str) -> dict:
        p = mapping_dir / name
        if not p.exists():
            return {}
        return {int(x["Id"]): x for x in json.loads(p.read_text(encoding="utf-8"))}

    cb_map = read_map("corebadge_mapping.json")
    dice_map = read_map("dice_mapping.json")
    badge_map = read_map("collectible_mapping.json")

    activity_list = read_cfg("dicegameactivity.json")
    activity = activity_list[0] if activity_list else {}

    # Core badges + L1..Lmax exact ProperVal & true ItemIcon (note: 80894004/80894005 swap 4/5 in level table!)
    core_badge_levels = {}
    core_badge_true_icon = {}
    for lvl in read_cfg("dicegamecorebadgelevel.json"):
        cb_id = int(lvl["CoreBadgeId"])
        pv = lvl.get("ProperVal", [])
        if int(lvl["Level"]) == 1 and lvl.get("ItemIcon"):
            core_badge_true_icon[cb_id] = lvl["ItemIcon"].split("/")[-1].split(".")[0]
        core_badge_levels.setdefault(cb_id, []).append({
            "level": int(lvl["Level"]),
            "proper_vals": [str(v) for v in pv],
            "effect_desc": clean_text(tmap.get(lvl["EffectDesc"], lvl["EffectDesc"]), pv),
        })

    core_badges = []
    for cb in read_cfg("dicegamecorebadge.json"):
        cb_id = int(cb["Id"])
        m = cb_map.get(cb_id, {})
        levels = sorted(core_badge_levels.get(cb_id, []), key=lambda x: x["level"])
        core_badges.append({
            "id": cb_id,
            "name": m.get("Name") or clean_text(tmap.get(cb["Name"], cb["Name"])),
            "rarity": int(cb.get("Rarity", 1)),
            "category_id": int(cb.get("CategoryId", 0)),
            "archetype": CORE_BADGE_ARCHETYPE.get(cb_id, "enemy_only"),
            "obtainable": bool(cb.get("Obtainable", False)),
            "icon_file": core_badge_true_icon.get(cb_id) or m.get("IconItemFile", ""),
            "levels": levels,
        })

    # Dice (40)
    dice_list = []
    for d in read_cfg("dicegamedice.json"):
        d_id = int(d["Id"])
        m = dice_map.get(d_id, {})
        pv = d.get("ProperVal", [])
        name = m.get("Name") or clean_text(tmap.get(d["Name"], d["Name"]))
        desc = clean_text(tmap.get(d["Desc"], d["Desc"]), pv) if d["Desc"] in tmap else m.get("EffectDesc", "")
        dice_list.append({
            "id": d_id,
            "name": name,
            "rarity": int(d.get("Rarity", 1)),
            "max_count": int(d.get("MaxCount", 1)),
            "is_red": bool(d.get("IsRed", False)),
            "is_default": bool(d.get("IsDefault", False)),
            "category_id": int(d.get("CategoryId", 0)),
            "suit_id": int(d.get("SuitId", 0)),
            "face_points": d.get("FacePoint", [1, 2, 3, 4, 5, 6]),
            "face_probs": d.get("FaceProb", [1000] * 6),
            "special_face": d.get("SpecialDiceFace", [0]),
            "proper_vals": [str(v) for v in pv],
            "icon_file": m.get("IconItemFile", ""),
            "desc": desc,
        })

    # Collectibles / Badges (47)
    badges = []
    for b in read_cfg("dicegamebadge.json"):
        b_id = int(b["Id"])
        m = badge_map.get(b_id, {})
        pv = b.get("ProperVal", [])
        name = m.get("Name") or clean_text(tmap.get(b["Name"], b["Name"]))
        desc = clean_text(tmap.get(b["Desc"], b["Desc"]), pv) if b["Desc"] in tmap else m.get("EffectDesc", "")
        effect_spec = parse_badge_effect_spec(b_id, name, desc, pv)
        badges.append({
            "id": b_id,
            "name": name,
            "rarity": int(b.get("Rarity", 1)),
            "category_id": int(b.get("CategoryId", 0)),
            "proper_vals": [str(v) for v in pv],
            "icon_file": m.get("IconItemFile", ""),
            "desc": desc,
            "effect_spec": effect_spec,
        })

    score_list = [
        {"id": int(s["Id"]), "points": s["PointList"], "score": int(s["Score"])}
        for s in read_cfg("dicegamescorelist.json")
    ]
    point_group_types = [
        {
            "id": int(p["Id"]),
            "points": p["Points"],
            "points_type": int(p["PointsType"]),
            "core_badges": p.get("SpecificCoreBadgeEquipped", []),
            "category_name": clean_text(tmap.get(p.get("PointsName", ""), p.get("PointsName", ""))),
        }
        for p in read_cfg("dicegamepointgrouptype.json")
    ]
    suits = [
        {
            "id": int(s["Id"]),
            "need_num": int(s["NeedNum"]),
            "name": clean_text(tmap.get(s["Name"], s["Name"])),
            "proper_vals": [str(v) for v in s.get("ProperVal", [])],
        }
        for s in read_cfg("dicegamesuit.json")
    ]

    compiled = {
        "meta": {
            "activity_id": int(activity.get("Id", 112100001)),
            "dice_equip_max": int(activity.get("DiceEquipMaxCount", 6)),
            "red_dice_equip_max": int(activity.get("RedDiceEquipMaxCount", 1)),
            "core_badge_equip_max": int(activity.get("CoreBadgeEquipMaxCount", 1)),
            "badge_equip_max": int(activity.get("BadgeEquipMaxCount", 3)),
        },
        "core_badges": core_badges,
        "dice": dice_list,
        "badges": badges,
        "suits": suits,
        "score_list": score_list,
        "point_group_types": point_group_types,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(compiled, ensure_ascii=False, indent=2), encoding="utf-8")
    return compiled


def main():
    parser = argparse.ArgumentParser(description="Compile DiceGame_Dataset into fatedice_rules.json")
    parser.add_argument("--dataset", type=Path, default=Path(r"D:\GitHub\DiceGame_Dataset"))
    parser.add_argument("--multitext", type=Path, default=None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = compile_rules(args.dataset, args.multitext, args.out)
    active_specs = sum(
        1 for b in data["badges"]
        if any(
            b["effect_spec"][k]
            for k in (
                "single_1_bonus", "single_5_bonus", "per_die_bonus", "straight_mult",
                "pair_mult", "triple_bonus", "all_score_mult", "settle_low_bonus",
                "settle_high_mult", "hot_dice_bonus", "bust_keep_ratio",
            )
        )
    )
    print(
        f"Compiled {args.out}: {len(data['core_badges'])} core badges, "
        f"{len(data['dice'])} dice, {len(data['badges'])} badges ({active_specs} with structured combat specs)"
    )


if __name__ == "__main__":
    main()
