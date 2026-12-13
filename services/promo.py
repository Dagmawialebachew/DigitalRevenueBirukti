"""Targeted 599 ETB 24-hour flash promo builder and paced broadcaster."""

import asyncio
import html
import logging
import time
from typing import Any, Dict, Optional, Set, Tuple

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import settings
from database.db import db

logger = logging.getLogger("PROMO_599")

PROMO_PRICE_ETB = 599
PROMO_DURATION_SECONDS = 24 * 3600

_GOAL_LABEL_AM = {
    ("FEMALE", "BOOTY_CURVES"): "ዳሌና መቀመጫ ማውጣት",
    ("FEMALE", "FAT_LOSS"): "ቦርጭና ስብ መቀነስ",
    ("FEMALE", "MUSCLE_GAIN"): "ሙሉ ሰውነት ማሳመር",
    ("MALE", "FAT_LOSS"): "ቦርጭና ስብ መቀነስ",
    ("MALE", "MUSCLE_GAIN"): "ጡንቻ ግንባታ",
}


def _format_weight_label(raw_weight: Any) -> str:
    if raw_weight is None:
        return ""
    try:
        val = float(raw_weight)
        if val.is_integer():
            return f"{int(val)} kg"
        return f"{val:.1f} kg"
    except (TypeError, ValueError):
        return ""


def _extract_first_name(full_name: Optional[str]) -> str:
    clean = (full_name or "").strip()
    if not clean or clean == "አባል":
        return ""
    token = clean.split()[0].strip()
    if not token or token == "አባል":
        return ""
    return html.escape(token)


def build_promo_599_keyboard(expires_ts: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="⚡️ ፕላኔን በ 599 ብር ልክፈት",
        callback_data=f"promo_599:{int(expires_ts)}",
        style="success",
    )
    builder.adjust(1)
    return builder.as_markup()


def build_promo_599_message(
    athlete: Dict[str, Any],
    expires_ts: int,
) -> Tuple[str, InlineKeyboardMarkup]:
    """Build Coach Biruktawit's approved Option 1+3 hybrid 599 ETB message."""
    gender = (athlete.get("gender") or "FEMALE").upper()
    is_female = gender == "FEMALE"
    raw_goal = (athlete.get("primary_goal") or ("BOOTY_CURVES" if is_female else "MUSCLE_GAIN")).upper()
    goal_label = html.escape(_GOAL_LABEL_AM.get((gender, raw_goal), "8-ሳምንት ስልጠና"))
    weight_str = _format_weight_label(athlete.get("weight_kg"))
    first_name = _extract_first_name(athlete.get("full_name"))
    state_code = (athlete.get("onboarding_state") or "CHECKOUT_PITCHED").upper()
    regular_price = settings.DEFAULT_PRICE_ETB
    savings = regular_price - PROMO_PRICE_ETB

    if is_female:
        greeting = f"ሰላም {first_name} ቆንጆዬ 👋 ብሩክቲ ነኝ።" if first_name else "ሰላም ቆንጆዬ 👋 ብሩክቲ ነኝ።"
        if weight_str:
            context_line = (
                f"ባለፈው <code>{weight_str}</code> ክብደትሽን እና የ<b>{goal_label}</b> "
                "ግብሽን አስገብተሽ የ 8-ሳምንት ፕላንሽ ተዘጋጅቶ ነበር።"
            )
        else:
            context_line = f"ባለፈው የ<b>{goal_label}</b> የ 8-ሳምንት ፕላንሽ ተዘጋጅቶ ነበር።"

        if state_code == "CHECKOUT_PITCHED":
            pause_line = (
                "የመክፈያው ገጽ ጋር ደርሰሽ ግን ሳትከፍቺው ቀረሽ። ፍላጎት ስለሌለሽ እንዳልሆነ አውቃለሁ፣ "
                "ብዙ ጊዜ የሚያቆመን መጀመሪያ ላይ ያለው ዋጋ ነው 😉"
            )
        else:
            pause_line = (
                "እስካሁን ግን ሳትጀምሪው ቀረሽ። ፍላጎት ስለሌለሽ እንዳልሆነ አውቃለሁ፣ "
                "ብዙ ጊዜ የሚያቆመን መጀመሪያ ላይ ያለው ዋጋ ነው 😉"
            )

        body = (
            f"{greeting}\n\n"
            f"{context_line}\n\n"
            f"{pause_line}\n\n"
            f"ነገ ሰኞ ስለሆነ የከበደሽ ዋጋው ከሆነ ብዬ <b>ዛሬ ብቻ ከ <s>{regular_price} ብር</s> "
            f"ወደ <code>{PROMO_PRICE_ETB} ብር</code> አውርጄልሻለሁ</b> ({savings} ብር ቅናሽ, በቀን ~10 ብር ብቻ) 🔥\n\n"
            f"በዚሁ {PROMO_PRICE_ETB} ብር ሙሉ የ 8 ሳምንት PDF ፕላንሽን፣ ለእያንዳንዱ እንቅስቃሴ ቪዲዮ እና "
            "በሽሮና እንጀራ የተሰላ የአመጋገብ መመሪያ በአንድ ጊዜ ታገኚያለሽ ✨\n\n"
            f"⚠️ <i>ይህ ቅናሽ ከ 24 ሰዓት በኋላ ሲዘጋ ወዲያውኑ ወደ {regular_price} ብር ይመለሳል። "
            "ነገ ሰኞ በአዲስ እቅድ ለመጀመር ከታች ያለውን ቁልፍ ተጫኚ</i> 👇"
        )
    else:
        greeting = f"ሰላም {first_name} ወንድሜ 👋 ብሩክቲ ነኝ።" if first_name else "ሰላም ወንድሜ 👋 ብሩክቲ ነኝ።"
        if weight_str:
            context_line = (
                f"ባለፈው <code>{weight_str}</code> ክብደትህን እና የ<b>{goal_label}</b> "
                "ግብህን አስገብተህ የ 8-ሳምንት ፕላንህ ተዘጋጅቶ ነበር።"
            )
        else:
            context_line = f"ባለፈው የ<b>{goal_label}</b> የ 8-ሳምንት ፕላንህ ተዘጋጅቶ ነበር።"

        if state_code == "CHECKOUT_PITCHED":
            pause_line = (
                "የመክፈያው ገጽ ጋር ደርሰህ ግን ሳትከፍተው ቀረህ። ፍላጎት ስለሌለህ እንዳልሆነ አውቃለሁ፣ "
                "ብዙ ጊዜ የሚያቆመን መጀመሪያ ላይ ያለው ዋጋ ነው 😉"
            )
        else:
            pause_line = (
                "እስካሁን ግን ሳትጀምረው ቀረህ። ፍላጎት ስለሌለህ እንዳልሆነ አውቃለሁ፣ "
                "ብዙ ጊዜ የሚያቆመን መጀመሪያ ላይ ያለው ዋጋ ነው 😉"
            )

        body = (
            f"{greeting}\n\n"
            f"{context_line}\n\n"
            f"{pause_line}\n\n"
            f"ነገ ሰኞ ስለሆነ የከበደህ ዋጋው ከሆነ ብዬ <b>ዛሬ ብቻ ከ <s>{regular_price} ብር</s> "
            f"ወደ <code>{PROMO_PRICE_ETB} ብር</code> አውርጄልሃለሁ</b> ({savings} ብር ቅናሽ, በቀን ~10 ብር ብቻ) 🔥\n\n"
            f"በዚሁ {PROMO_PRICE_ETB} ብር ሙሉ የ 8 ሳምንት PDF ፕላንህን፣ ለእያንዳንዱ እንቅስቃሴ ቪዲዮ እና "
            "በሽሮና እንጀራ የተሰላ የአመጋገብ መመሪያ በአንድ ጊዜ ታገኛለህ ✨\n\n"
            f"⚠️ <i>ይህ ቅናሽ ከ 24 ሰዓት በኋላ ሲዘጋ ወዲያውኑ ወደ {regular_price} ብር ይመለሳል። "
            "ነገ ሰኞ በአዲስ እቅድ ለመጀመር ከታች ያለውን ቁልፍ ተጫን</i> 👇"
        )

    return body, build_promo_599_keyboard(expires_ts)


async def send_promo_preview_to_admin(
    bot: Bot,
    admin_id: int,
    expires_ts: Optional[int] = None,
) -> Tuple[bool, int]:
    expiry = expires_ts or (int(time.time()) + PROMO_DURATION_SECONDS)
    athlete = await db.get_athlete(admin_id)
    if not athlete:
        athlete = {
            "telegram_id": admin_id,
            "full_name": "Dagmaros",
            "gender": "MALE",
            "weight_kg": 72,
            "primary_goal": "MUSCLE_GAIN",
            "onboarding_state": "CHECKOUT_PITCHED",
        }
    else:
        athlete = dict(athlete)
        athlete.setdefault("gender", "MALE")
        if not athlete.get("gender"):
            athlete["gender"] = "MALE"
        if not athlete.get("weight_kg"):
            athlete["weight_kg"] = 72
        if not athlete.get("primary_goal"):
            athlete["primary_goal"] = "MUSCLE_GAIN"
        athlete["onboarding_state"] = "CHECKOUT_PITCHED"

    text, kb = build_promo_599_message(athlete, expiry)
    await bot.send_message(admin_id, text, parse_mode="HTML", reply_markup=kb)
    return True, expiry


async def broadcast_promo_599_to_unpaid(
    bot: Bot,
    expires_ts: Optional[int] = None,
    excluded_ids: Optional[Set[int]] = None,
) -> Dict[str, Any]:
    expiry = expires_ts or (int(time.time()) + PROMO_DURATION_SECONDS)
    excluded = set(settings.admin_ids_list)
    if excluded_ids:
        excluded.update(excluded_ids)

    targets = await db.get_unpaid_athletes(excluded_ids=excluded)
    sent = 0
    failed = 0

    for athlete in targets:
        uid = athlete["telegram_id"]
        text, kb = build_promo_599_message(athlete, expiry)
        try:
            await bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb)
            sent += 1
        except TelegramRetryAfter as retry_err:
            await asyncio.sleep(float(retry_err.retry_after) + 0.5)
            try:
                await bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb)
                sent += 1
            except Exception as err:
                failed += 1
                logger.warning("Promo retry failed for %s: %s", uid, err)
        except TelegramForbiddenError:
            failed += 1
            logger.info("User %s blocked the bot before 599 promo.", uid)
        except Exception as err:
            failed += 1
            logger.warning("Failed sending 599 promo to %s: %s", uid, err)
        await asyncio.sleep(0.05)

    return {
        "target_count": len(targets),
        "sent": sent,
        "failed": failed,
        "expires_ts": expiry,
    }
