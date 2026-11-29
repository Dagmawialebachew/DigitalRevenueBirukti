"""Reset test DB rows, remove phantom SKUs, seed all 8 PDFs, and cache bot-bound Telegram file_ids."""

import argparse
import asyncio
import os
import sys

from aiogram import Bot
from aiogram.types import FSInputFile

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from config import settings
from database.catalog_data import CATALOG_PROGRAMS
from database.db import db

PHANTOM_SKUS = ("BF-F-MS-3X", "BF-F-MS-4X", "BF-M-ST-3X", "BF-M-ST-4X")

ALTER_CATALOG_SQL = """
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS title_am TEXT NOT NULL DEFAULT '';
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS subtitle_am TEXT DEFAULT '';
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS description_am TEXT DEFAULT '';
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS supported_goals JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS page_count INT NOT NULL DEFAULT 20;
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS level TEXT NOT NULL DEFAULT 'ጀማሪ/መካከለኛ';
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS chapters JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS weekly_split JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS exercises JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS nutrition_formula JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE workout_catalog ADD COLUMN IF NOT EXISTS telegram_file_id TEXT;
"""


def _resolve_upload_chat_id() -> int:
    if settings.ADMIN_ERROR_GID:
        return settings.ADMIN_ERROR_GID
    if settings.ADMIN_NEWUSER_GID:
        return settings.ADMIN_NEWUSER_GID
    if settings.ADMIN_PAYMENT_GID:
        return settings.ADMIN_PAYMENT_GID
    if settings.admin_ids_list:
        return settings.admin_ids_list[0]
    return 0


async def run_sync(reset_test_data: bool = True, upload_file_ids: bool = True):
    await db.connect()
    try:
        async with db.pool.acquire() as conn:
            print("1. Ensuring Option A columns on workout_catalog...")
            await conn.execute(ALTER_CATALOG_SQL)

            if reset_test_data:
                print("2. Resetting test athletes/orders/checkins/payouts and deleting phantom SKUs...")
                await conn.execute(
                    "TRUNCATE TABLE payout_ledger, athlete_checkins, orders, athletes RESTART IDENTITY CASCADE;"
                )
            deleted = await conn.execute(
                "DELETE FROM workout_catalog WHERE sku = ANY($1::text[]);",
                list(PHANTOM_SKUS),
            )
            print(f"   Removed phantom SKUs: {deleted}")

        print("3. Upserting all 8 official Amharic PDF programs...")
        for item in CATALOG_PROGRAMS:
            abs_pdf = os.path.join(BASE_DIR, item["pdf_path"])
            if not os.path.exists(abs_pdf):
                raise FileNotFoundError(f"Missing PDF file on disk: {abs_pdf}")
            await db.upsert_full_catalog_product(item)
            print(f"   [DB OK] {item['sku']} -> {item['title_am']} ({item['page_count']}p)")

        if upload_file_ids and settings.BOT_TOKEN:
            target_chat = _resolve_upload_chat_id()
            if not target_chat:
                print("   [SKIP] No admin/group chat ID configured to cache Telegram file_ids.")
            else:
                print(f"4. Caching bot-specific Telegram file_ids via chat {target_chat}...")
                bot = Bot(token=settings.BOT_TOKEN)
                try:
                    for item in CATALOG_PROGRAMS:
                        sku = item["sku"]
                        abs_pdf = os.path.join(BASE_DIR, item["pdf_path"])
                        sent = await bot.send_document(
                            chat_id=target_chat,
                            document=FSInputFile(abs_pdf),
                            caption=f"Catalog sync: {sku}",
                            disable_notification=True,
                        )
                        fid = sent.document.file_id if sent.document else ""
                        if fid:
                            await db.update_product_file_id(sku, fid)
                            print(f"   [FILE_ID OK] {sku}: {fid[:22]}...")
                        try:
                            await bot.delete_message(chat_id=target_chat, message_id=sent.message_id)
                        except Exception:
                            pass
                finally:
                    await bot.session.close()

        rows = await db.list_active_products()
        print("\n5. Final workout_catalog verification:")
        for r in rows:
            has_fid = bool(r.get("telegram_file_id"))
            ex_days = len((r.get("exercises") or {}).get("days", []))
            ex_count = sum(len(d.get("items", [])) for d in (r.get("exercises") or {}).get("days", []))
            print(
                f"   - {r['sku']}: {r['page_count']}p | {ex_days} days / {ex_count} exercises | "
                f"goals={r['supported_goals']} | file_id={'YES' if has_fid else 'NO'}"
            )
    finally:
        await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync 8 Amharic PDFs to workout_catalog")
    parser.add_argument("--no-reset", action="store_true", help="Skip truncating athletes/orders/checkins/payouts")
    parser.add_argument("--skip-upload", action="store_true", help="Skip uploading PDFs to cache Telegram file_ids")
    args = parser.parse_args()
    asyncio.run(run_sync(reset_test_data=not args.no_reset, upload_file_ids=not args.skip_upload))
