"""CLI utility to dry-run, test-preview to admin, or launch the 599 ETB 24-hour promo."""

import argparse
import asyncio
import os
import sys
import time

from aiogram import Bot

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from config import settings
from database.db import db
from services.promo import (
    PROMO_DURATION_SECONDS,
    broadcast_promo_599_to_unpaid,
    build_promo_599_message,
    send_promo_preview_to_admin,
)


async def _run(mode: str, admin_id: int):
    await db.connect()
    try:
        if mode == "dry-run":
            targets = await db.get_unpaid_athletes(excluded_ids=set(settings.admin_ids_list))
            fem = sum(1 for t in targets if t.get("gender") == "FEMALE")
            mal = sum(1 for t in targets if t.get("gender") == "MALE")
            print(f"Target unpaid real users: {len(targets)} (Female={fem}, Male={mal})")
            if targets:
                sample_text, sample_kb = build_promo_599_message(targets[0], int(time.time()) + PROMO_DURATION_SECONDS)
                print("\n--- SAMPLE MESSAGE ---")
                print(sample_text)
                print("Button:", sample_kb.inline_keyboard[0][0].text, "->", sample_kb.inline_keyboard[0][0].callback_data)
            return

        bot = Bot(token=settings.BOT_TOKEN)
        try:
            if mode == "preview-admin":
                ok, exp = await send_promo_preview_to_admin(bot, admin_id)
                print(f"Admin preview sent={ok} to {admin_id} (expires_ts={exp})")
            elif mode == "launch":
                result = await broadcast_promo_599_to_unpaid(bot)
                print("Promo 599 broadcast finished:", result)
        finally:
            await bot.session.close()
    finally:
        await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="599 ETB 24-hour flash promo runner")
    parser.add_argument("mode", choices=["dry-run", "preview-admin", "launch"])
    parser.add_argument("--admin-id", type=int, default=1131741322)
    args = parser.parse_args()
    asyncio.run(_run(args.mode, args.admin_id))
