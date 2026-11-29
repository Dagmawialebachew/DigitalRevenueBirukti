import html
from typing import Dict, Any
from database.catalog_data import CATALOG_BY_SKU
from utils.tg_helpers import format_age_display


def _round_50(value: float) -> int:
    return int(round(value / 50.0) * 50)


def _round_5(value: float) -> int:
    return int(round(value / 5.0) * 5)


def _resolve_plan_sku(gender: str, goal: str, days: int) -> str:
    safe_days = 3 if days == 3 else 4
    if gender == "FEMALE":
        return f"BF-F-FL-{safe_days}X" if goal == "FAT_LOSS" else f"BF-F-BC-{safe_days}X"
    return f"BF-M-FL-{safe_days}X" if goal == "FAT_LOSS" else f"BF-M-MG-{safe_days}X"


def generate_athlete_diagnostic_card(athlete: Dict[str, Any], user_id: int) -> str:
    """
    Generates a grounded Member Profile Card with Amharic goal/focus labels
    and nutrition targets aligned to the official PDF formulas.
    """
    full_name = html.escape(athlete.get("full_name") or "አባል")
    gender = athlete.get("gender", "FEMALE")
    weight = float(athlete.get("weight_kg") or 60.0)
    goal = athlete.get("primary_goal", "BOOTY_CURVES")
    days = int(athlete.get("days_per_week") or 4)

    client_code = f"BF-{user_id % 10000:04d}"
    gender_icon = "👩 ሴት" if gender == "FEMALE" else "👨 ወንድ"
    age_display = html.escape(format_age_display(athlete))

    sku = _resolve_plan_sku(gender, goal, days)
    formula = (CATALOG_BY_SKU.get(sku) or {}).get("nutrition_formula", {})

    maint_mult = float(formula.get("maint_mult", 30.0 if gender == "FEMALE" else 32.0))
    kcal_delta = float(formula.get("kcal_delta", -400.0 if goal == "FAT_LOSS" else 250.0))
    kcal_floor = float(formula.get("kcal_floor", 1200.0 if gender == "FEMALE" and goal == "FAT_LOSS" else 1450.0))
    p_min_mult = float(formula.get("protein_min_mult", 1.6 if gender == "FEMALE" else 1.8))
    p_max_mult = float(formula.get("protein_max_mult", 1.6 if gender == "FEMALE" else 2.0))

    maint = weight * maint_mult
    center_kcal = max(kcal_floor, maint + kcal_delta)
    kcal_min = max(int(kcal_floor), _round_50(center_kcal - 100.0))
    kcal_max = _round_50(center_kcal + 100.0)

    prot_min = max(60, _round_5(weight * p_min_mult))
    prot_max = max(prot_min + 10, _round_5(weight * p_max_mult + (10.0 if p_min_mult == p_max_mult else 0.0)))

    water_range = formula.get("water_liters") or ("2.5 - 3.0L" if gender == "FEMALE" else "3.0 - 4.0L")

    if gender == "FEMALE":
        if goal == "FAT_LOSS":
            goal_title = "🔥 ቦርጭና ስብ መቀነስ"
            focus_note = "ቦርጭ እና የስብ መጠን መቀነስ"
        elif goal == "MUSCLE_GAIN":
            goal_title = "✨ ሙሉ ሰውነት ማሳመር"
            focus_note = "ሙሉ ሰውነትን ማጠንከርና ቅርጽ ማሳመር"
        else:
            goal_title = "🍑 ዳሌና መቀመጫ ማውጣት"
            focus_note = "ዳሌና መቀመጫ ማሳደግ፣ ወገብ ማጥበብ"
    else:
        if goal == "FAT_LOSS":
            goal_title = "🔥 ቦርጭና ስብ መቀነስ"
            focus_note = "ቦርጭ እና የስብ መጠን መቀነስ"
        else:
            goal_title = "💪 ጡንቻ ግንባታ"
            focus_note = "ደረት፣ ጀርባና ትከሻን በትክክለኛ ፎርም መገንባት"

    card = (
        "🎫 <b>የአባልነት መታወቂያ // MEMBER PROFILE</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"👤 <b>ስም:</b> {full_name}\n"
        f"🆔 <b>መለያ ቁጥር:</b> {client_code}\n"
        "━━━━━━━━━━━━━━━━\n"
        f"🧬 <b>ፕላን:</b> {gender_icon} | በሳምንት {days} ቀን\n"
        f"🎂 <b>ዕድሜ:</b> {age_display}\n"
        f"🎯 <b>ዋና ግብ:</b> {html.escape(goal_title)}\n"
        f"🔥 <b>የቀን ካሎሪ:</b> {kcal_min:,} - {kcal_max:,} kcal\n"
        f"🥩 <b>የቀን ፕሮቲን:</b> {prot_min} - {prot_max}g\n"
        f"💧 <b>የቀን ውሃ:</b> {water_range}\n"
        f"📌 <b>ዋና ትኩረት:</b> {html.escape(focus_note)}\n"
        "🔒 <b>ሁኔታ:</b> ፕላኑ ገና አልተከፈተም (LOCKED)\n"
        "━━━━━━━━━━━━━━━━"
    )
    return card
