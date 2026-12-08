"""Safely sync PDF catalog entries, ensure check-in tables exist, and cache bot-bound file_ids without wiping live users."""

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

CREATE TABLE IF NOT EXISTS athlete_checkin_weeks (
    athlete_id BIGINT NOT NULL REFERENCES athletes(telegram_id),
    week_start DATE NOT NULL,
    PRIMARY KEY (athlete_id, week_start)
);

CREATE TABLE IF NOT EXISTS weekly_checkin_reminders (
    athlete_id BIGINT NOT NULL REFERENCES athletes(telegram_id),
    week_start DATE NOT NULL,
    claim_token UUID NOT NULL,
    claimed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (athlete_id, week_start)
);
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


async def run_sync(upload_file_ids: bool = True, only_skus: set[str] | None = None):
    await db.connect()
    try:
        async with db.pool.acquire() as conn:
            print("1. Ensuring Option A columns on workout_catalog and weekly check-in tables...")
            await conn.execute(ALTER_CATALOG_SQL)

            deleted = await conn.execute(
                "DELETE FROM workout_catalog WHERE sku = ANY($1::text[]) "
                "AND NOT EXISTS (SELECT 1 FROM orders WHERE orders.sku = workout_catalog.sku);",
                list(PHANTOM_SKUS),
            )
            print(f"   Removed unreferenced phantom SKUs: {deleted}")

        items_to_sync = [item for item in CATALOG_PROGRAMS if not only_skus or item["sku"] in only_skus]
        print(f"2. Upserting {len(items_to_sync)} official Amharic PDF programs (preserving all live users & orders)...")
        for item in items_to_sync:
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
                print(f"3. Caching bot-specific Telegram file_ids via chat {target_chat}...")
                bot = Bot(token=settings.BOT_TOKEN)
                try:
                    for item in items_to_sync:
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
        print("\n4. Final workout_catalog verification:")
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
    parser = argparse.ArgumentParser(description="Safely sync Amharic PDFs to workout_catalog without wiping data")
    parser.add_argument("--skip-upload", action="store_true", help="Skip uploading PDFs to cache Telegram file_ids")
    parser.add_argument("--sku", action="append", help="Limit sync/upload to specific SKU(s)")
    args = parser.parse_args()
    asyncio.run(run_sync(upload_file_ids=not args.skip_upload, only_skus=set(args.sku) if args.sku else None))
