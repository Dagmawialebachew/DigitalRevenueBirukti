import html
import os
import logging
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import FSInputFile
from config import settings, BASE_DIR
from database.db import db
from utils.tg_helpers import format_plan_name

logger = logging.getLogger(__name__)

# Fallback filename candidates per SKU (canonical English + Amharic PDF filenames)
_SKU_PDF_CANDIDATES = {
    "BF-F-FL-3X": [
        "BF_8W_F_FatLoss_3x.pdf",
        "የ 8 ሳምንት የሴቶች ስብ ማቅለጫ እቅድ (3 ቀን በሳምንት).pdf",
    ],
    "BF-F-FL-4X": [
        "BF_8W_F_FatLoss_4x.pdf",
        "የ 8 ሳምንት የሴቶች ስብ ማቅለጫ እቅድ (4 ቀን በሳምንት).pdf",
    ],
    "BF-F-BC-3X": [
        "የ 8 ሳምንት የሴቶች Booty & Curves እቅድ (3 ቀን በሳምንት).pdf",
        "F3x-የ8_ሳምንት_የሴቶች_Booty_&_Curves_እቅድ.pdf",
        "BF_8W_F_Booty_3x.pdf",
    ],
    "BF-F-BC-4X": [
        "BF_8W_F_Booty_4x.pdf",
        "የ 8 ሳምንት የሴቶች ጡንቻ ማሳደጊያ እቅድ (4 ቀን በሳምንት).pdf",
    ],
    "BF-F-MG-3X": [
        "የ 8 ሳምንት የሴቶች ጡንቻ ማሳደጊያ እቅድ (3 ቀን በሳምንት).pdf",
        "BF_8W_F_Muscle_3x.pdf",
    ],
    "BF-F-MG-4X": [
        "የ 8 ሳምንት የሴቶች ጡንቻ ማሳደጊያ እቅድ (4 ቀን በሳምንት).pdf",
        "BF_8W_F_Muscle_4x.pdf",
    ],
    "BF-M-MG-3X": [
        "BF_8W_M_Hypertrophy_3x.pdf",
        "የ 8 ሳምንት የወንዶች ጡንቻ ማሳደጊያ እቅድ (3 ቀን በሳምንት).pdf",
        "የ8 ሳምንት የጀማሪዎች ጡንቻ ማሳደጊያ እቅድ (3 ቀን).pdf",
    ],
    "BF-M-MG-4X": [
        "BF_8W_M_Hypertrophy_4x.pdf",
        "የ 8 ሳምንት የወንዶች ጡንቻ ማሳደጊያ እቅድ (4 ቀን በሳምንት).pdf",
        "የ8 ሳምንት የጀማሪዎች ጡንቻ ማሳደጊያ እቅድ (4 ቀን).pdf",
    ],
    "BF-M-FL-3X": [
        "BF_8W_M_FatLoss_3x.pdf",
        "የ 8 ሳምንት የወንዶች ስብ ማቅለጫ እቅድ (3 ቀን በሳምንት).pdf",
    ],
    "BF-M-FL-4X": [
        "BF_8W_M_FatLoss_4x.pdf",
        "የ 8 ሳምንት የወንዶች ስብ ማቅለጫ እቅድ (4 ቀን በሳምንት).pdf",
    ],
}


def resolve_sku_pdf_path(sku: str, db_pdf_path: str = "") -> str:
    """Resolve existing PDF file path from DB path or known Amharic/English candidates."""
    if db_pdf_path:
        candidate = db_pdf_path if os.path.isabs(db_pdf_path) else os.path.join(BASE_DIR, db_pdf_path)
        if os.path.exists(candidate):
            return candidate
    for fname in _SKU_PDF_CANDIDATES.get(sku, []):
        p = os.path.join(settings.resolved_pdf_dir, fname)
        if os.path.exists(p):
            return p
    return ""


async def deliver_workout_program(bot: Bot, athlete_id: int, order_id: str, resend: bool = False) -> bool:
    """
    Sends the 8-week workout program PDF directly to the member.
    Uses HTML formatting and strictly personalized Birukti copy.
    """
    try:
        order = await db.get_order(order_id)
        if not order:
            logger.error(f"Order not found: {order_id}")
            return False

        sku = order["sku"]
        athlete = await db.get_athlete(athlete_id)
        is_female = athlete and athlete.get("gender") == "FEMALE"

        product = await db.get_product(sku)
        db_pdf_path = product["pdf_path"] if product else ""
        cached_file_id = (product or {}).get("telegram_file_id") or ""
        page_count = int((product or {}).get("page_count") or 20)
        prog_title = html.escape(format_plan_name(sku, (product or {}).get("title_am")))
        handle = html.escape(settings.CREATOR_HANDLE)
        athlete_name = html.escape((athlete or {}).get("full_name") or ("ቆንጆዬ" if is_female else "ወንድሜ"))

        pdf_file = resolve_sku_pdf_path(sku, db_pdf_path)

        if not cached_file_id and not pdf_file:
            if resend and is_female:
                fallback_text = (
                    f"ሰላም {athlete_name}! ፕላንሽን እንደገና ልልክልሽ ነው።\n\n"
                    f"የ8 ሳምንት እቅድሽ፣ <b>{prog_title}</b> የPDF ፋይሉ አሁን አልተገኘም። እባክሽ በኋላ እንደገና ሞክሪ።"
                )
            elif resend:
                fallback_text = (
                    f"ሰላም {athlete_name}! ፕላንህን እንደገና ልልክልህ ነው።\n\n"
                    f"የ8 ሳምንት እቅድህ፣ <b>{prog_title}</b> የPDF ፋይሉ አሁን አልተገኘም። እባክህ በኋላ እንደገና ሞክር።"
                )
            elif is_female:
                fallback_text = (
                    "🎉 <b>እንኳን ደስ አለሽ ቆንጆዬ! ክፍያሽ ተረጋግጧል።</b>\n\n"
                    f"የመረጥሽው ፕላን: <b>{prog_title}</b>\n\n"
                    "የ 8-ሳምንት ሙሉ PDF ፕላንሽ አሁን እየተዘጋጀልሽ ነው፣ በቅርቡ ይደርስሻል ⏳"
                )
            else:
                fallback_text = (
                    "🎉 <b>እንኳን ደስ አለህ ወንድሜ! ክፍያህ ተረጋግጧል።</b>\n\n"
                    f"የመረጥከው ፕላን: <b>{prog_title}</b>\n\n"
                    "የ 8-ሳምንት ሙሉ PDF ፕላንህ አሁን እየተዘጋጀልህ ነው፣ በቅርቡ ይደርስሃል ⏳"
                )
            await bot.send_message(athlete_id, fallback_text, parse_mode="HTML")
            return True

        if resend and is_female:
            caption = (
                f"👋 <b>{athlete_name} ፕላንሽን እንደገና ልኬልሻለሁ!</b>\n\n"
                f"የ8 ሳምንት እቅድሽ፣ <b>{prog_title}</b> ከታች አለ። በስልክሽ ላይ አስቀምጠሽ የዛሬውን ልምምድ ተከተዪ 💪"
            )
        elif resend:
            caption = (
                f"👋 <b>{athlete_name} ፕላንህን እንደገና ልኬልሃለሁ!</b>\n\n"
                f"የ8 ሳምንት እቅድህ፣ <b>{prog_title}</b> ከታች አለ። በስልክህ ላይ አስቀምጠህ የዛሬውን ልምምድ ተከተል 💪"
            )
        elif is_female:
            caption = (
                "🎉 <b>እንኳን ደስ አለሽ ቆንጆዬ! ክፍያሽ ተረጋግጧል።</b>\n\n"
                f"ባለ {page_count} ገጹ የ 8-ሳምንት ፕላንሽ፣ <b>{prog_title}</b> ይሄው ደርሶሻል ✨\n\n"
                "📌 ስልክሽ ላይ Save አድርገሽ ከመጀመሪያው ገጽ ጀምረሽ በደንብ ተመልከቺው። "
                "ነገ ጂም ስትገቢ ምን እንደምትሰሪ ግራ መጋባት የለም!\n\n"
                f"ጥያቄ ካለሽ በ {handle} አናግሪኝ። መልካም ስልጠና 💪✨"
            )
        else:
            caption = (
                "🎉 <b>እንኳን ደስ አለህ ወንድሜ! ክፍያህ ተረጋግጧል።</b>\n\n"
                f"ባለ {page_count} ገጹ የ 8-ሳምንት ፕላንህ፣ <b>{prog_title}</b> ይሄው ደርሶሃል 🔥\n\n"
                "📌 ስልክህ ላይ Save አድርገህ ከመጀመሪያው ገጽ ጀምረህ በደንብ ተመልከተው። "
                "ነገ ጂም ስትገባ ምን እንደምትሰራ ግራ መጋባት የለም!\n\n"
                f"ጥያቄ ካለህ በ {handle} አናግረኝ። መልካም ስልጠና 💪🔥"
            )

        sent_msg = None
        if cached_file_id:
            try:
                sent_msg = await bot.send_document(
                    athlete_id,
                    document=cached_file_id,
                    caption=caption,
                    parse_mode="HTML",
                )
            except TelegramBadRequest as fid_err:
                logger.warning(f"Cached file_id rejected for {sku} ({fid_err}), falling back to disk upload.")
                sent_msg = None

        if sent_msg is None:
            if not pdf_file:
                raise FileNotFoundError(f"PDF missing for {sku} and cached file_id failed.")
            sent_msg = await bot.send_document(
                athlete_id,
                document=FSInputFile(pdf_file),
                caption=caption,
                parse_mode="HTML",
            )
            new_fid = sent_msg.document.file_id if sent_msg and sent_msg.document else ""
            if new_fid:
                try:
                    await db.update_product_file_id(sku, new_fid)
                except Exception as cache_err:
                    logger.warning(f"Failed caching new file_id for {sku}: {cache_err}")

        async with db.pool.acquire() as conn:
            await conn.execute(
                "UPDATE orders SET status = 'DELIVERED', delivered_at = CURRENT_TIMESTAMP WHERE order_id = $1;",
                order_id,
            )
        return True

    except Exception as e:
        logger.error(f"Failed to deliver program for order {order_id}: {e}", exc_info=True)
        return False
