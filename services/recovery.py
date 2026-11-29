import asyncio
import html
import logging
from datetime import datetime, time, timedelta, timezone
from aiogram import Bot
from config import settings
from database.db import current_checkin_week_start, db
from keyboards.user_kb import get_payment_action_keyboard, get_sunday_checkin_keyboard

logger = logging.getLogger("RECOVERY")
ADDIS_ABABA = timezone(timedelta(hours=3), "Africa/Addis_Ababa")


async def run_abandoned_checkout_recovery(bot: Bot) -> int:
    """
    Finds pending orders created between 25 mins and 12 hours ago with no receipt uploaded,
    and sends a grounded follow-up from Birukti with one-tap bank copy buttons.
    """
    query = """
    SELECT o.order_id, o.athlete_id, o.sku, a.gender, a.full_name
    FROM orders o
    JOIN athletes a ON o.athlete_id = a.telegram_id
    WHERE o.status = 'PENDING'
      AND o.receipt_file_id IS NULL
      AND o.recovery_sent = FALSE
      AND o.created_at <= CURRENT_TIMESTAMP - INTERVAL '25 minutes'
      AND o.created_at >= CURRENT_TIMESTAMP - INTERVAL '12 hours';
    """
    async with db.pool.acquire() as conn:
        rows = await conn.fetch(query)

    sent_count = 0
    handle = html.escape(settings.CREATOR_HANDLE)
    recovery_kb = get_payment_action_keyboard(settings.CBE_ACCOUNT, settings.BOA_ACCOUNT)

    for row in rows:
        athlete_id = row["athlete_id"]
        is_fem = row["gender"] == "FEMALE"

        if is_fem:
            text = (
                "ሰላም ቆንጆዬ 👋\n\n"
                "የ 8-ሳምንቱን ፕላንሽን ጀምረሽ ክፍያ ላይ ቆመሻል፣ የተቸገርሽበት ነገር አለ ወይስ ጥያቄ አለሽ?\n\n"
                "ከታች ባሉት CBE ወይም BOA ቁጥሮች ከፍለሽ ደረሰኙን እዚህ ብትልኪ ወዲያው ፕላንሽ ይላክልሻል። "
                f"ጥያቄ ካለሽ በ {handle} ጻፊልኝ።"
            )
        else:
            text = (
                "ሰላም ወንድሜ 👋\n\n"
                "የ 8-ሳምንቱን ፕላንህን ጀምረህ ክፍያ ላይ ቆመሃል፣ የተቸገርክበት ነገር አለ ወይስ ጥያቄ አለህ?\n\n"
                "ከታች ባሉት CBE ወይም BOA ቁጥሮች ከፍለህ ደረሰኙን እዚህ ብትልክ ወዲያው ፕላንህ ይላክልሃል። "
                f"ጥያቄ ካለህ በ {handle} ጻፍልኝ።"
            )

        try:
            await bot.send_message(athlete_id, text, parse_mode="HTML", reply_markup=recovery_kb)
            async with db.pool.acquire() as conn:
                await conn.execute(
                    "UPDATE orders SET recovery_sent = TRUE WHERE order_id = $1;",
                    row["order_id"]
                )
            sent_count += 1
            await asyncio.sleep(0.08)
        except Exception as e:
            logger.warning(f"Failed recovery message to member {athlete_id}: {e}")

    return sent_count


async def recovery_scheduler_loop(bot: Bot):
    """
    Background worker that checks abandoned checkouts every 15 minutes.
    """
    logger.info("Starting Abandoned Checkout Recovery background loop...")
    while True:
        try:
            await asyncio.sleep(900)
            recovered = await run_abandoned_checkout_recovery(bot)
            if recovered > 0:
                logger.info(f"Abandoned Checkout Recovery sent reminders to {recovered} members.")
        except asyncio.CancelledError:
            logger.info("Checkout recovery worker cancelled.")
            break
        except Exception as e:
            logger.error(f"Unexpected error in checkout recovery loop: {e}", exc_info=True)
            await asyncio.sleep(60)


async def run_sunday_checkin_reminders(bot: Bot, now: datetime | None = None) -> int:
    local_now = datetime.now(ADDIS_ABABA) if now is None else now
    if local_now.tzinfo is None:
        local_now = local_now.replace(tzinfo=ADDIS_ABABA)
    else:
        local_now = local_now.astimezone(ADDIS_ABABA)
    if local_now.weekday() != 6 or local_now.time().replace(tzinfo=None) < time(9, 0):
        return 0

    week_start = current_checkin_week_start(local_now)
    async with db.pool.acquire() as conn:
        members = await conn.fetch(
            """
            SELECT DISTINCT a.telegram_id, a.gender, a.full_name
            FROM athletes a
            JOIN orders o ON o.athlete_id = a.telegram_id
            WHERE o.status IN ('VERIFIED', 'DELIVERED')
              AND NOT EXISTS (
                  SELECT 1 FROM athlete_checkin_weeks c
                  WHERE c.athlete_id = a.telegram_id AND c.week_start = $1
              );
            """,
            week_start,
        )

    sent_count = 0
    keyboard = get_sunday_checkin_keyboard()
    for member in members:
        athlete_id = member["telegram_id"]
        claim_token = await db.claim_checkin_reminder(athlete_id, week_start)
        if not claim_token:
            continue

        is_female = member["gender"] == "FEMALE"
        name = html.escape(member["full_name"] or ("ቆንጆዬ" if is_female else "ወንድሜ"))
        message = (
            f"ሰላም {name}! 🌿 ዛሬ የሳምንቱ እሁድ Check-in ነው።\n\n"
            "ጠዋት በባዶ ሆድ የተመዘንሽውን ክብደት አስገቢ፣ የዚህን ሳምንት ጂም ቀኖችሽንም አስመዝግቢ። እድገትሽን በጋራ እንከታተላለን 💪"
            if is_female else
            f"ሰላም {name}! 🌿 ዛሬ የሳምንቱ እሁድ Check-in ነው።\n\n"
            "ጠዋት በባዶ ሆድ የተመዘንከውን ክብደት አስገባ፣ የዚህን ሳምንት ጂም ቀኖችህንም አስመዝግብ። እድገትህን በጋራ እንከታተላለን 💪"
        )

        try:
            await bot.send_message(athlete_id, message, parse_mode="HTML", reply_markup=keyboard)
            await db.mark_checkin_reminder_sent(athlete_id, week_start, claim_token)
            sent_count += 1
        except Exception as e:
            await db.release_checkin_reminder(athlete_id, week_start, claim_token)
            logger.warning("Failed Sunday check-in reminder to %s: %s", athlete_id, e)

    return sent_count


async def sunday_checkin_scheduler_loop(bot: Bot):
    logger.info("Starting Sunday check-in scheduler for 09:00 Africa/Addis_Ababa...")
    while True:
        try:
            local_now = datetime.now(ADDIS_ABABA)
            sent = await run_sunday_checkin_reminders(bot, local_now)
            if sent:
                logger.info("Sunday check-in reminders sent to %s members.", sent)

            days_until_sunday = (6 - local_now.weekday()) % 7
            next_run = datetime.combine(
                local_now.date() + timedelta(days=days_until_sunday),
                time(9, 0),
                tzinfo=ADDIS_ABABA,
            )
            if next_run <= local_now:
                next_run += timedelta(days=7)
            await asyncio.sleep(max(60, (next_run - local_now).total_seconds()))
        except asyncio.CancelledError:
            logger.info("Sunday check-in scheduler cancelled.")
            break
        except Exception as e:
            logger.error("Unexpected error in Sunday check-in scheduler: %s", e, exc_info=True)
            await asyncio.sleep(60)
