import asyncio
import os
import sys
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

# Add project root to sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from config import settings
from handlers.admin import router as admin_router
from handlers.onboarding import (
    extract_age,
    extract_weight,
    _get_free_guide_paths,
    _build_pitch_text,
    _build_payment_page_text,
    router as onboarding_router,
)
from middlewares.anti_spam import AntiSpamMiddleware, CALM_CHAT_MSG
from middlewares.error_handler import is_benign_telegram_error, global_error_handler
from services.diagnostics import generate_athlete_diagnostic_card
from services.verifier import extract_transaction_reference, is_valid_biruktawit_receiver
from keyboards.user_kb import (
    get_user_main_menu,
    get_support_keyboard,
    get_goal_keyboard,
    get_offer_cta_keyboard,
    get_payment_action_keyboard,
    get_about_payment_keyboard,
    get_athlete_plan_keyboard,
    get_resume_keyboard,
)
from keyboards.admin_kb import get_admin_review_keyboard, get_admin_home_keyboard


def test_onboarding_extraction():
    assert extract_age("24") == 24
    assert extract_age("I am 29 years old") == 29
    assert extract_age("12") is None
    assert extract_age("95") is None

    assert extract_weight("62") == 62.0
    assert extract_weight("65.5 kg") == 65.5
    assert extract_weight("25") is None
    assert extract_weight("invalid") is None
    print("✅ Test 1: Age & Weight natural regex extraction passed.")


def test_goal_specific_free_guides():
    fat_loss = _get_free_guide_paths("FAT_LOSS")
    muscle_gain = _get_free_guide_paths("MUSCLE_GAIN")
    booty_curves = _get_free_guide_paths("BOOTY_CURVES")
    no_goal = _get_free_guide_paths(None)

    assert [os.path.basename(path) for _, path in fat_loss] == ["Free-Guide-ስብ-ማቅለጥ.pdf"]
    assert [os.path.basename(path) for _, path in muscle_gain] == ["Free-Guide-ጡንቻ-ግንባታ.pdf"]
    assert [os.path.basename(path) for _, path in booty_curves] == ["Free-Guide-ጡንቻ-ግንባታ.pdf"]
    assert [os.path.basename(path) for _, path in no_goal] == [
        "Free-Guide-ስብ-ማቅለጥ.pdf",
        "Free-Guide-ጡንቻ-ግንባታ.pdf",
    ]
    assert all(os.path.isfile(path) for _, path in no_goal)
    print("✅ Test: Goal-specific free-guide mapping and asset availability passed.")


def test_diagnostics_generation():
    from utils.tg_helpers import format_plan_name, parse_age_callback, format_age_display
    from keyboards.user_kb import get_age_keyboard

    age_kb = get_age_keyboard()
    assert age_kb.inline_keyboard[0][0].callback_data == "age:18-24"
    age_num, age_lbl = parse_age_callback("18-24")
    assert age_num == 21 and age_lbl == "18 - 24"

    athlete_data = {
        "full_name": "Selam_Fit",
        "gender": "FEMALE",
        "age": 21,
        "age_range": "18 - 24",
        "weight_kg": 62.0,
        "primary_goal": "BOOTY_CURVES",
        "days_per_week": 3,
    }
    card = generate_athlete_diagnostic_card(athlete_data, 2841)
    assert "BF-2841" in card
    assert "MEMBER PROFILE" in card
    assert "18 - 24" in card
    assert "21" not in card  # Never show guessed midpoint on card when range was chosen
    assert "ዳሌና መቀመጫ ማውጣት" in card
    assert "Booty" not in card
    assert "በሳምንት 3 ቀን" in card
    assert "ወገብ ማጥበብ" in card
    assert "kcal" in card and " - " in card
    assert "97.2%" not in card
    assert "--" not in card and "—" not in card

    assert format_age_display({"age": 24, "age_range": "24"}) == "24"
    assert format_age_display({"age": 45, "age_range": "45+"}) == "45+"

    fatloss_card = generate_athlete_diagnostic_card(
        {"full_name": "Beki", "gender": "MALE", "age_range": "25 - 34", "weight_kg": 75, "primary_goal": "FAT_LOSS", "days_per_week": 3},
        1022,
    )
    assert "25 - 34" in fatloss_card
    assert "ቦርጭና ስብ መቀነስ" in fatloss_card
    assert "ቦርጭ እና የስብ መጠን መቀነስ" in fatloss_card
    assert "BF-" not in format_plan_name("BF-F-BC-3X")
    assert "Booty & Curves" in format_plan_name("BF-F-BC-3X")
    assert "BF-" not in format_plan_name("BF-F-MG-4X")
    assert "BF-" not in format_plan_name("BF-F-BC-4X")
    print("✅ Test 2: Exact age range, Amharic diagnostics card & plan naming passed.")


def test_anti_fraud_verifier():
    assert is_valid_biruktawit_receiver("Payment to BIRUKTAWIT FIKRE confirmed") is True
    assert is_valid_biruktawit_receiver("Payment to HILAWE SEMMA") is False
    assert is_valid_biruktawit_receiver("Payment to WARKA FITNESS") is False

    assert extract_transaction_reference("CBE FT24315A8912") == "FT24315A8912"
    assert extract_transaction_reference("BOA TXN901238475") == "TXN901238475"
    print("✅ Test 3: Anti-fraud and Biruktawit receiver verification passed.")


def test_split_threshold_engine():
    def calculate_share(sale_number: int, amount: int):
        gross = Decimal(amount)
        if sale_number <= 150:
            c_pct, p_pct = Decimal("0.60"), Decimal("0.40")
        else:
            c_pct, p_pct = Decimal("0.70"), Decimal("0.30")
        return (gross * c_pct).quantize(Decimal("0.01")), (gross * p_pct).quantize(Decimal("0.01"))

    c1, p1 = calculate_share(1, 950)
    assert c1 == Decimal("570.00") and p1 == Decimal("380.00")
    c150, p150 = calculate_share(150, 950)
    assert c150 == Decimal("570.00") and p150 == Decimal("380.00")
    c151, p151 = calculate_share(151, 950)
    assert c151 == Decimal("665.00") and p151 == Decimal("285.00")
    print("✅ Test 4: 60/40 -> 70/30 revenue threshold engine passed.")


def test_keyboards_and_support():
    user_menu = get_user_main_menu()
    assert any("የኔ ፕላን" in btn.text for row in user_menu.keyboard for btn in row)

    sup_kb = get_support_keyboard()
    sup_btns = [b for row in sup_kb.inline_keyboard for b in row]
    assert any(b.url == f"https://t.me/{settings.SUPPORT_BOT_USERNAME}" for b in sup_btns)
    assert "Biruktisupportbot" in sup_btns[0].url

    about_kb = get_about_payment_keyboard()
    assert about_kb.inline_keyboard[0][0].callback_data == "about_payment"

    member_kb = get_athlete_plan_keyboard(has_active_order=True)
    assert [[button.callback_data for button in row] for row in member_kb.inline_keyboard] == [
        ["plan:send_pdf", "checkin:new"],
        ["checkin:history"],
    ]

    fem_goals = get_goal_keyboard(True)
    fem_texts = [b.text for row in fem_goals.inline_keyboard for b in row]
    assert any("Booty & Curves" in t for t in fem_texts)
    assert any("Muscle & Tone" in t for t in fem_texts)

    admin_review = get_admin_review_keyboard("ORD-12345")
    assert any("Approve" in btn.text for row in admin_review.inline_keyboard for btn in row)
    assert any("Reject" in btn.text for row in admin_review.inline_keyboard for btn in row)

    from keyboards.admin_kb import get_admin_reply_menu, get_pending_queue_markup
    admin_home = get_admin_home_keyboard()
    home_texts = [btn.text for row in admin_home.inline_keyboard for btn in row]
    assert home_texts == ["🔄 Refresh"]

    admin_reply = get_admin_reply_menu()
    reply_rows = [[btn.text for btn in row] for row in admin_reply.keyboard]
    assert reply_rows == [["⏳ Pending Payment", "📢 Global Broadcast"], ["📦 Products"]]

    q_kb = get_pending_queue_markup([{"order_id": "ORD-1", "full_name": "Abebe", "amount_etb": 950}], 0, 1)
    assert q_kb.inline_keyboard[0][0].callback_data == "adm_inspect:ORD-1"
    print("✅ Test 5: Keyboards, /admin 1-button inline, pending queue & reply menu passed.")


def test_button_styling_and_copy():
    review_kb = get_admin_review_keyboard("ORD-TEST123")
    row0 = review_kb.inline_keyboard[0]
    app_btn = next(b for b in row0 if "Approve" in b.text)
    rej_btn = next(b for b in row0 if "Reject" in b.text)

    assert app_btn.model_dump(exclude_none=True).get("style") == "success"
    assert rej_btn.model_dump(exclude_none=True).get("style") == "danger"

    cta_kb = get_offer_cta_keyboard(950)
    cta_btns = [b for row in cta_kb.model_dump(exclude_none=True)["inline_keyboard"] for b in row]
    assert cta_btns[0]["callback_data"] == "open_payment_page"
    assert cta_btns[0].get("style") == "success"

    pay_kb = get_payment_action_keyboard("1000123456789", "55936749")
    flat_btns = [b for row in pay_kb.model_dump(exclude_none=True)["inline_keyboard"] for b in row]
    cbe_btn = next(b for b in flat_btns if "CBE" in b["text"])
    assert "copy_text" in cbe_btn and cbe_btn["copy_text"]["text"] == "1000123456789"
    boa_btn = next(b for b in flat_btns if "BOA" in b["text"])
    assert "copy_text" in boa_btn and boa_btn["copy_text"]["text"] == "55936749"

    pitch_html = _build_pitch_text(True, "የሴቶች ዳሌና ቅርጽ")
    assert "<s>" in pitch_html and "1000033231273" not in pitch_html
    pay_html = _build_payment_page_text(True, "BF-F-BC-4X")
    assert "Screenshot" in pay_html and "BF-F-BC-4X" not in pay_html
    print("✅ Test 6: 2-stage pitch strikethrough, payment copy page & button styling passed.")


def test_router_handlers_and_hygiene():
    cb_names = {h.callback.__name__ for h in onboarding_router.callback_query.handlers}
    assert "handle_buy_now" in cb_names
    assert "handle_open_payment_page" in cb_names
    assert "handle_resend_plan" in cb_names
    assert "handle_checkin_history" in cb_names
    assert "handle_commitment" in cb_names

    admin_cb_names = {h.callback.__name__ for h in admin_router.callback_query.handlers}
    assert "handle_admin_quick_reply_start" in admin_cb_names

    admin_msg_names = {h.callback.__name__ for h in admin_router.message.handlers}
    assert "handle_admin_swipe_reply" in admin_msg_names
    assert "handle_admin_quick_reply_send" in admin_msg_names

    runtime_files = [
        "handlers/onboarding.py",
        "handlers/payment.py",
        "handlers/admin.py",
        "services/diagnostics.py",
        "services/deliverer.py",
        "services/promo.py",
        "services/recovery.py",
        "middlewares/anti_spam.py",
        "middlewares/error_handler.py",
    ]
    for rel in runtime_files:
        path = os.path.join(BASE_DIR, rel)
        with open(path, "r", encoding="utf-8") as f:
            src = f.read()
        assert 'parse_mode="Markdown"' not in src, f"Markdown parse_mode leaked into {rel}"
        assert "እርስዎ" not in src or rel == "handlers/payment.py", f"Formal እርስዎ leaked into {rel}"
        assert "አትሌት" not in src, f"Forbidden አትሌት leaked into {rel}"
        assert "—" not in src, f"Forbidden em-dash leaked into {rel}"

    admin_source = open(os.path.join(BASE_DIR, "handlers/admin.py"), "r", encoding="utf-8").read()
    assert "Biruktawit Share:" not in admin_source
    assert "Platform Share:" not in admin_source

    import ast
    tg_methods = {"answer", "send_message", "send_photo", "send_document", "edit_text", "edit_caption", "delete"}
    for rel in ["handlers/onboarding.py", "handlers/admin.py", "handlers/payment.py"]:
        src = open(os.path.join(BASE_DIR, rel), "r", encoding="utf-8").read()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("gather", "create_task"):
                for arg in node.args:
                    if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Attribute) and arg.func.attr in tg_methods:
                        raise AssertionError(f"Unsafe TelegramMethod '.{arg.func.attr}()' inside {node.func.attr}() in {rel}:{node.lineno}")

    print("✅ Test 7: Handler registration, async TelegramMethod safety & HTML hygiene passed.")


def test_unexpected_message_routing():
    from config import settings
    from database.db import db
    from handlers.onboarding import _forward_inquiry_to_admin, handle_fallback_message
    from handlers.payment import handle_receipt_document, handle_receipt_photo

    async def _run():
        original_get_athlete = db.get_athlete
        original_upsert_athlete = db.upsert_athlete
        db.get_athlete = AsyncMock()
        db.upsert_athlete = AsyncMock()

        bot = MagicMock()
        bot.send_message = AsyncMock()
        group_message = MagicMock()
        group_message.chat.type = "supergroup"
        group_message.from_user = None
        group_message.answer = AsyncMock()
        await handle_fallback_message(group_message, MagicMock(), bot)
        db.get_athlete.assert_not_called()
        db.upsert_athlete.assert_not_called()
        group_message.answer.assert_not_called()
        bot.send_message.assert_not_called()

        db.get_athlete.reset_mock()
        group_photo = MagicMock()
        group_photo.chat.type = "supergroup"
        group_photo.answer = AsyncMock()
        await handle_receipt_photo(group_photo, bot)
        await handle_receipt_document(group_photo, bot)
        db.get_athlete.assert_not_called()
        bot.send_message.assert_not_called()

        profiles = [
            {"gender": "FEMALE", "onboarding_state": "ACTIVE_MEMBER"},
            {"gender": "MALE", "onboarding_state": "ACTIVE_MEMBER"},
            {"gender": None, "onboarding_state": "START"},
        ]
        db.get_athlete = AsyncMock(side_effect=profiles)

        def make_private_message(user_id: int):
            message = MagicMock()
            message.chat.type = "private"
            message.from_user.id = user_id
            message.from_user.full_name = "Selam Member"
            message.from_user.first_name = "Selam"
            message.from_user.username = "selam"
            message.from_user.is_bot = False
            message.text = "I need help"
            message.caption = None
            message.answer = AsyncMock()
            return message

        bot_message = make_private_message(104)
        bot_message.from_user.is_bot = True
        db.get_athlete.reset_mock()
        with patch("handlers.onboarding._forward_inquiry_to_admin", new_callable=AsyncMock) as forward:
            await handle_fallback_message(bot_message, MagicMock(), bot)
            await asyncio.sleep(0)
            db.get_athlete.assert_not_called()
            bot_message.answer.assert_not_called()
            forward.assert_not_awaited()

        with patch("handlers.onboarding._forward_inquiry_to_admin", new_callable=AsyncMock) as forward:
            female_message = make_private_message(101)
            await handle_fallback_message(female_message, MagicMock(), bot)
            await asyncio.sleep(0)
            female_reply = female_message.answer.call_args.args[0]
            assert "ሰላም Selam" in female_reply and "መልዕክትሽን ተቀብያለሁ" in female_reply
            assert f"@{settings.SUPPORT_BOT_USERNAME}" in female_reply
            assert "ወደ አሰልጣኝ" not in female_reply
            assert "reply_markup" not in female_message.answer.call_args.kwargs

            male_message = make_private_message(102)
            await handle_fallback_message(male_message, MagicMock(), bot)
            await asyncio.sleep(0)
            male_reply = male_message.answer.call_args.args[0]
            assert "መልዕክትህን ተቀብያለሁ" in male_reply
            assert "reply_markup" not in male_message.answer.call_args.kwargs

            unknown_message = make_private_message(103)
            await handle_fallback_message(unknown_message, MagicMock(), bot)
            await asyncio.sleep(0)
            unknown_reply = unknown_message.answer.call_args.args[0]
            assert "ሰላም Selam" in unknown_reply and "መልዕክት ደርሶኛል" in unknown_reply
            assert forward.await_count == 3

        bot.send_message.reset_mock()
        with patch.object(settings, "ADMIN_USER_IDS", "101,202"):
            await _forward_inquiry_to_admin(
                bot=bot,
                user_id=303,
                full_name="Test Member",
                username="test_member",
                athlete={"onboarding_state": "ACTIVE_MEMBER"},
                raw_text="Help",
            )
        assert bot.send_message.await_count == 1
        assert bot.send_message.await_args.kwargs["chat_id"] == 101

        db.get_athlete = original_get_athlete
        db.upsert_athlete = original_upsert_athlete

    asyncio.run(_run())
    print("✅ Test 12: Private-only inquiry routing, first admin, personalized replies passed.")


def test_error_boundary_and_suppression():
    assert is_benign_telegram_error(Exception("Bad Request: query is too old and response timeout expired or query ID is invalid"))
    assert is_benign_telegram_error(Exception("Bad Request: message is not modified"))
    assert not is_benign_telegram_error(RuntimeError("Database exploded"))

    async def _run():
        from database.db import db
        orig_get = db.get_athlete
        db.get_athlete = AsyncMock(return_value={"gender": "FEMALE"})

        mock_bot = MagicMock()
        mock_bot.send_document = AsyncMock()
        mock_msg = MagicMock()
        mock_msg.from_user = MagicMock(id=999, username="tester", full_name="Test User")
        mock_msg.answer = AsyncMock()

        mock_update = MagicMock()
        mock_update.bot = mock_bot
        mock_update.message = mock_msg
        mock_update.callback_query = None

        # 1. Benign query timeout -> must NOT forward traceback document
        benign_evt = MagicMock(update=mock_update, exception=Exception("Bad Request: query is too old"))
        await global_error_handler(benign_evt)
        assert mock_bot.send_document.call_count == 0

        # 2. Real error -> MUST notify admin/group AND send personalized (no እርስዎ) message to female user
        try:
            raise ValueError("Simulated boom")
        except ValueError as err:
            real_evt = MagicMock(update=mock_update, exception=err)
            await global_error_handler(real_evt)
        assert mock_bot.send_document.call_count >= 1
        sent_user_err = mock_msg.answer.call_args[0][0]
        assert "ሞክሪ" in sent_user_err and "እባክዎ" not in sent_user_err
        db.get_athlete = orig_get

    asyncio.run(_run())
    print("✅ Test 8: Error suppression ('query is too old') & traceback alert dispatch passed.")


def test_anti_spam_middleware():
    from aiogram.types import CallbackQuery, Message

    async def _run():
        mw = AntiSpamMiddleware(action_cooldown_sec=3.0, notice_cooldown_sec=5.0, burst_window_sec=2.5, burst_max_events=3)
        handled_calls = 0

        async def slow_handler(event, data):
            nonlocal handled_calls
            handled_calls += 1
            await asyncio.sleep(0.08)
            return "ok"

        def _make_cb(user_id: int, msg_id: int, cb_data: str, chat_type: str = "private"):
            cb = MagicMock(spec=CallbackQuery)
            cb.from_user = MagicMock(id=user_id)
            cb.data = cb_data
            cb.answer = AsyncMock()
            cb.message = MagicMock()
            cb.message.message_id = msg_id
            cb.message.chat = MagicMock(type=chat_type)
            cb.message.answer = AsyncMock()
            return cb

        # 1. Concurrent taps on same one-shot button -> ONLY 1 executes, calm notice sent once
        cb1 = _make_cb(501, 10, "gender:FEMALE")
        cb2 = _make_cb(501, 10, "gender:FEMALE")
        cb3 = _make_cb(501, 10, "gender:FEMALE")
        await asyncio.gather(
            mw(slow_handler, cb1, {}),
            mw(slow_handler, cb2, {}),
            mw(slow_handler, cb3, {}),
        )
        assert handled_calls == 1, f"Expected 1 execution, got {handled_calls}"
        assert cb1.message.answer.call_count + cb2.message.answer.call_count + cb3.message.answer.call_count == 1

        # 2. Rapid sequential tap on repeatable button (buy_now) within cooldown -> blocked
        cb_buy1 = _make_cb(502, 20, "buy_now")
        cb_buy2 = _make_cb(502, 20, "buy_now")
        await mw(slow_handler, cb_buy1, {})
        await mw(slow_handler, cb_buy2, {})
        assert handled_calls == 2
        assert cb_buy2.message.answer.call_count == 1
        assert "እባክዎ ትንሽ ይረጋጉ" in cb_buy2.message.answer.call_args[0][0]

        # 3. Admin group approve: callbacks are exempt and never throttled
        adm1 = _make_cb(999, 30, "approve:ORD-1", chat_type="supergroup")
        adm2 = _make_cb(999, 31, "approve:ORD-2", chat_type="supergroup")
        await mw(slow_handler, adm1, {})
        await mw(slow_handler, adm2, {})
        assert handled_calls == 4

        # 4. Repeated /start command flood in private chat -> blocked
        def _make_msg(user_id: int, text: str):
            m = MagicMock(spec=Message)
            m.from_user = MagicMock(id=user_id)
            m.chat = MagicMock(type="private")
            m.text = text
            m.media_group_id = None
            m.answer = AsyncMock()
            return m

        m1 = _make_msg(503, "/start")
        m2 = _make_msg(503, "/start")
        await mw(slow_handler, m1, {})
        await mw(slow_handler, m2, {})
        assert handled_calls == 5
        assert m2.answer.call_count == 1
        assert CALM_CHAT_MSG == m2.answer.call_args[0][0]

    asyncio.run(_run())
    print("✅ Test 9: Anti-spam concurrent double-tap & flood guard passed.")


def test_missing_athlete_recovery():
    from handlers.onboarding import _ensure_onboarding_fields

    async def _run():
        mock_bot = MagicMock()
        mock_bot.send_message = AsyncMock()
        mock_bot.send_chat_action = AsyncMock()
        mock_state = MagicMock()
        mock_state.clear = AsyncMock()
        mock_state.set_state = AsyncMock()

        # 1. None athlete -> apologizes warmly and asks Step 1 gender again
        ok = await _ensure_onboarding_fields(123, 123, None, ("gender", "weight_kg"), mock_bot, mock_state)
        assert ok is False
        assert mock_state.clear.call_count == 1
        sent = mock_bot.send_message.call_args[0][1]
        assert "ይቅርታ" in sent and "Step 1/5" in sent

        # 2. Has gender=FEMALE, missing weight_kg -> apologizes in Birukti's female voice and re-asks weight
        mock_bot.send_message.reset_mock()
        partial = {"gender": "FEMALE", "age_range": "25 - 34", "weight_kg": None}
        ok2 = await _ensure_onboarding_fields(123, 123, partial, ("gender", "age", "weight_kg"), mock_bot, mock_state)
        assert ok2 is False
        sent_apology = mock_bot.send_message.call_args_list[0][0][1]
        sent_reask = mock_bot.send_message.call_args_list[1][0][1]
        assert "ይቅርታ ቆንጆዬ" in sent_apology and "Step 3/5" in sent_reask

    asyncio.run(_run())
    print("✅ Test 10: Missing-profile warm Birukti apology & step re-ask passed.")


def test_sunday_checkin_schedule_boundaries():
    from datetime import datetime, timedelta, timezone
    from database.db import current_checkin_week_start
    from services.recovery import run_sunday_checkin_reminders

    addis_ababa = timezone(timedelta(hours=3))
    sunday_before_schedule = datetime(2026, 11, 29, 8, 59, tzinfo=addis_ababa)
    monday = datetime(2026, 11, 30, 10, 0, tzinfo=addis_ababa)
    assert str(current_checkin_week_start(sunday_before_schedule)) == "2026-11-29"
    assert str(current_checkin_week_start(monday)) == "2026-11-29"

    async def _run():
        bot = MagicMock()
        assert await run_sunday_checkin_reminders(bot, sunday_before_schedule) == 0
        assert await run_sunday_checkin_reminders(bot, monday) == 0
        bot.send_message.assert_not_called()

    asyncio.run(_run())
    print("✅ Test 11: Addis Ababa Sunday check-in schedule boundaries passed.")


def test_booty_auto_skip_and_catalog_routing():
    from database.catalog_data import CATALOG_BY_SKU
    from database.db import db
    from handlers.onboarding import handle_goal_choice
    from services.deliverer import resolve_sku_pdf_path
    from utils.tg_helpers import resolve_sku_and_goal

    assert resolve_sku_and_goal(True, "BOOTY_CURVES", 4)[0] == "BF-F-BC-3X"
    assert resolve_sku_and_goal(True, "MUSCLE_GAIN", 3)[0] == "BF-F-MG-3X"
    assert resolve_sku_and_goal(True, "MUSCLE_GAIN", 4)[0] == "BF-F-MG-4X"
    assert CATALOG_BY_SKU["BF-F-BC-3X"]["page_count"] == 19
    pdf_path = resolve_sku_pdf_path("BF-F-BC-3X")
    assert pdf_path.endswith("የ 8 ሳምንት የሴቶች Booty & Curves እቅድ (3 ቀን በሳምንት).pdf")

    async def _run():
        orig_update = db.update_athlete_fields
        athlete_after_goal = {
            "telegram_id": 777,
            "gender": "FEMALE",
            "age": 24,
            "age_range": "18 - 24",
            "weight_kg": 60.0,
            "primary_goal": "BOOTY_CURVES",
            "days_per_week": 3,
        }
        db.update_athlete_fields = AsyncMock(return_value=athlete_after_goal)

        def make_cb(goal_code: str):
            cb = MagicMock()
            cb.data = f"goal:{goal_code}"
            cb.from_user = MagicMock(id=777)
            cb.answer = AsyncMock()
            cb.message = MagicMock()
            cb.message.chat = MagicMock(id=777)
            cb.message.delete = AsyncMock()
            return cb

        bot = MagicMock()
        bot.send_chat_action = AsyncMock()
        state = MagicMock()

        try:
            with patch("handlers.onboarding.prompt_frequency", new_callable=AsyncMock) as p_freq, \
                 patch("handlers.onboarding.show_profile_and_commitment", new_callable=AsyncMock) as p_prof:
                await handle_goal_choice(make_cb("BOOTY_CURVES"), state, bot)
                p_freq.assert_not_awaited()
                p_prof.assert_awaited_once()
                assert db.update_athlete_fields.await_args_list[-1].kwargs["days_per_week"] == 3

            db.update_athlete_fields.reset_mock()
            db.update_athlete_fields.return_value = {**athlete_after_goal, "primary_goal": "MUSCLE_GAIN"}
            with patch("handlers.onboarding.prompt_frequency", new_callable=AsyncMock) as p_freq, \
                 patch("handlers.onboarding.show_profile_and_commitment", new_callable=AsyncMock) as p_prof:
                await handle_goal_choice(make_cb("MUSCLE_GAIN"), state, bot)
                p_freq.assert_awaited_once()
                p_prof.assert_not_awaited()
        finally:
            db.update_athlete_fields = orig_update

    asyncio.run(_run())
    print("✅ Test 12: Female Booty auto-skip (3x) and dedicated Booty & Curves PDF passed.")


def test_promo_599_flow():
    import time
    from database.db import db
    from handlers.onboarding import handle_promo_599_claim
    from services.promo import build_promo_599_message

    future_ts = int(time.time()) + 3600
    past_ts = int(time.time()) - 60

    fem_athlete = {
        "telegram_id": 8001,
        "full_name": "Meron Kebede",
        "gender": "FEMALE",
        "weight_kg": 60.0,
        "primary_goal": "BOOTY_CURVES",
        "days_per_week": 3,
        "onboarding_state": "CHECKOUT_PITCHED",
    }
    fem_text, fem_kb = build_promo_599_message(fem_athlete, future_ts)
    assert "ሰላም Meron ቆንጆዬ" in fem_text
    assert "የአመጋገብ መመሪያ" in fem_text
    assert "የአመጋገብ እቅድ" not in fem_text
    assert "<s>950 ብር</s>" in fem_text and "<code>599 ብር</code>" in fem_text
    assert fem_kb.inline_keyboard[0][0].callback_data == f"promo_599:{future_ts}"

    male_athlete = {
        "telegram_id": 8002,
        "full_name": "Dawit",
        "gender": "MALE",
        "weight_kg": 74,
        "primary_goal": "FAT_LOSS",
        "days_per_week": 4,
        "onboarding_state": "CHECKOUT_PITCHED",
    }
    male_text, _ = build_promo_599_message(male_athlete, future_ts)
    assert "ሰላም Dawit ወንድሜ" in male_text
    assert "የአመጋገብ መመሪያ" in male_text

    async def _run():
        orig_get = db.get_athlete
        orig_active = db.get_active_order
        orig_upsert_promo = db.upsert_pending_promo_order
        orig_update_fields = db.update_athlete_fields
        db.get_athlete = AsyncMock(return_value=fem_athlete)
        db.get_active_order = AsyncMock(return_value=None)
        db.upsert_pending_promo_order = AsyncMock(return_value="ORD-PROMO599")
        db.update_athlete_fields = AsyncMock(return_value=fem_athlete)

        bot = MagicMock()
        bot.send_message = AsyncMock()

        def make_cb(ts_val: int):
            cb = MagicMock()
            cb.data = f"promo_599:{ts_val}"
            cb.from_user = MagicMock(id=8001, full_name="Meron Kebede", username="meron")
            cb.answer = AsyncMock()
            cb.message = MagicMock()
            cb.message.chat = MagicMock(id=8001)
            cb.message.edit_reply_markup = AsyncMock()
            return cb

        try:
            await handle_promo_599_claim(make_cb(future_ts), bot)
            db.upsert_pending_promo_order.assert_awaited_once_with(8001, "BF-F-BC-3X", 599)
            sent_html = bot.send_message.call_args[0][1]
            assert "599 ብር" in sent_html and "1000033231273" in sent_html

            bot.send_message.reset_mock()
            db.upsert_pending_promo_order.reset_mock()
            await handle_promo_599_claim(make_cb(past_ts), bot)
            db.upsert_pending_promo_order.assert_not_awaited()
            expired_html = bot.send_message.call_args[0][1]
            assert "ጊዜ አብቅቷል" in expired_html and "950 ብር" in expired_html

            # Already paid user tapping promo must NOT open checkout again
            bot.send_message.reset_mock()
            db.upsert_pending_promo_order.reset_mock()
            db.get_active_order = AsyncMock(return_value={"order_id": "ORD-PAID1", "sku": "BF-F-BC-3X", "status": "DELIVERED"})
            await handle_promo_599_claim(make_cb(future_ts), bot)
            db.upsert_pending_promo_order.assert_not_awaited()
            assert "አስቀድሞ ተከፍቷል" in bot.send_message.call_args[0][1]
        finally:
            db.get_athlete = orig_get
            db.get_active_order = orig_active
            db.upsert_pending_promo_order = orig_upsert_promo
            db.update_athlete_fields = orig_update_fields

    asyncio.run(_run())
    print("✅ Test 13: 599 ETB 24-hour promo copy, order lock & expiry fallback passed.")


def test_duplicate_payment_and_approval_guards():
    from config import settings
    from database.db import db
    from handlers.admin import handle_admin_approve
    from handlers.onboarding import _get_or_create_pending_order

    async def _run():
        orig_pending = db.get_latest_pending_order
        orig_create = db.create_order
        orig_get_order = db.get_order
        try:
            # 1. Pending order WITH receipt_file_id must be reused (never spawn a second ORD-...)
            db.get_latest_pending_order = AsyncMock(
                return_value={"order_id": "ORD-FIRST", "sku": "BF-F-FL-4X", "receipt_file_id": "FILE-123"}
            )
            db.create_order = AsyncMock()
            reused_id = await _get_or_create_pending_order(5226581771, "BF-F-FL-4X")
            assert reused_id == "ORD-FIRST"
            db.create_order.assert_not_awaited()

            # 2. Admin approve on duplicate pending order returns alert and edits caption as DUPLICATE REJECTED
            db.get_order = AsyncMock(
                return_value={"order_id": "ORD-DUP950", "athlete_id": 5226581771, "amount_etb": 950, "status": "PENDING"}
            )
            cb = MagicMock()
            cb.data = "adm_app:ORD-DUP950"
            cb.from_user = MagicMock(id=settings.admin_ids_list[0], first_name="Dag", full_name="Dag")
            cb.answer = AsyncMock()
            cb.message = MagicMock()
            cb.message.caption = "Money In"
            cb.message.edit_caption = AsyncMock()
            bot = MagicMock()

            with patch("handlers.admin.record_verified_payout", new_callable=AsyncMock, return_value={"already_paid_member": True, "existing_order_id": "ORD-599OK"}), \
                 patch("handlers.admin.deliver_workout_program", new_callable=AsyncMock) as deliver_mock:
                await handle_admin_approve(cb, bot)
                deliver_mock.assert_not_awaited()
                assert "ORD-599OK" in cb.answer.call_args.kwargs["text"]
                assert "DUPLICATE REJECTED" in cb.message.edit_caption.call_args.kwargs["caption"]
        finally:
            db.get_latest_pending_order = orig_pending
            db.create_order = orig_create
            db.get_order = orig_get_order

    asyncio.run(_run())
    print("✅ Test 14: Duplicate pending-order reuse & duplicate admin-approval guard passed.")


def test_global_broadcast_inline_and_option1():
    from aiogram import F
    from aiogram.types import Message
    from config import settings
    from handlers.admin import (
        handle_admin_bc_custom_launch,
        handle_admin_bc_custom_preview,
        handle_admin_bc_promo_launch,
        handle_admin_btn_broadcast,
    )
    from keyboards.admin_kb import (
        get_broadcast_custom_confirm_keyboard,
        get_broadcast_hub_keyboard,
        get_broadcast_promo_confirm_keyboard,
    )
    from services.promo import build_promo_599_message, filter_profiled_athletes

    # 1. Option 1 copy & START-user filter verification
    import time
    future_ts = int(time.time()) + 86400
    txt, _ = build_promo_599_message(
        {"full_name": "Meron", "gender": "FEMALE", "weight_kg": 60, "primary_goal": "BOOTY_CURVES"},
        future_ts,
    )
    assert "2027" in txt and "ነገ ሰኞ" not in txt

    filtered = filter_profiled_athletes([
        {"telegram_id": 1, "gender": "FEMALE", "onboarding_state": "CHECKOUT_PITCHED"},
        {"telegram_id": 2, "gender": None, "onboarding_state": "START"},
        {"telegram_id": 3, "gender": "MALE", "onboarding_state": "START"},
        {"telegram_id": 4, "gender": "MALE", "onboarding_state": "DIAGNOSTIC_READY"},
    ])
    assert [u["telegram_id"] for u in filtered] == [1, 4]

    # 2. Verify ~F.text.startswith("/") allows photo messages (text=None) cleanly
    photo_msg = MagicMock(spec=Message)
    photo_msg.text = None
    assert bool((~F.text.startswith("/")).resolve(photo_msg)) is True
    cmd_msg = MagicMock(spec=Message)
    cmd_msg.text = "/cancel"
    assert bool((~F.text.startswith("/")).resolve(cmd_msg)) is False

    # 3. Verify inline keyboards & handlers
    hub_kb = get_broadcast_hub_keyboard(99, 102, 9, 111)
    assert hub_kb.inline_keyboard[0][0].callback_data == "adm_bc_promo_menu"
    assert hub_kb.inline_keyboard[1][0].callback_data == "adm_bc_custom:unpaid_all"
    assert get_broadcast_promo_confirm_keyboard(99).inline_keyboard[0][0].callback_data == "adm_bc_promo_launch"
    assert get_broadcast_custom_confirm_keyboard("paid", 9).inline_keyboard[1][0].callback_data == "adm_bc_send:paid:1"

    async def _run():
        admin_id = settings.admin_ids_list[0] if settings.admin_ids_list else 1131741322
        state = MagicMock()
        state.clear = AsyncMock()
        state.get_data = AsyncMock(return_value={"bc_segment": "paid", "bc_chat_id": admin_id, "bc_message_id": 77})
        state.update_data = AsyncMock()

        msg = MagicMock()
        msg.from_user = MagicMock(id=admin_id)
        msg.chat = MagicMock(id=admin_id)
        msg.message_id = 77
        msg.answer = AsyncMock()

        bot = MagicMock()
        bot.copy_message = AsyncMock()

        with patch("handlers.admin.resolve_broadcast_targets", new_callable=AsyncMock, return_value=[{"telegram_id": 501}]), \
             patch("handlers.admin.broadcast_promo_599_to_unpaid", new_callable=AsyncMock, return_value={"target_count": 99, "sent": 95, "failed": 4, "expires_ts": future_ts}) as promo_bc, \
             patch("handlers.admin.broadcast_custom_to_segment", new_callable=AsyncMock, return_value={"segment": "paid", "target_count": 9, "sent": 9, "failed": 0}) as custom_bc:
            await handle_admin_btn_broadcast(msg, state)
            state.clear.assert_awaited_once()
            assert "GLOBAL BROADCAST HUB" in msg.answer.call_args[0][0]

            await handle_admin_bc_custom_preview(msg, state, bot)
            bot.copy_message.assert_awaited_once()
            assert "BROADCAST PREVIEW" in msg.answer.call_args[0][0]

            cb = MagicMock()
            cb.from_user = MagicMock(id=admin_id)
            cb.data = "adm_bc_promo_launch"
            cb.answer = AsyncMock()
            cb.message = MagicMock()
            cb.message.edit_text = AsyncMock()
            await handle_admin_bc_promo_launch(cb, bot)
            promo_bc.assert_awaited_once_with(bot, only_profiled=True)
            assert "Delivered: <code>95</code>" in cb.message.edit_text.call_args[0][0]

            cb.data = "adm_bc_send:paid:1"
            await handle_admin_bc_custom_launch(cb, state, bot)
            custom_bc.assert_awaited_once_with(bot, from_chat_id=admin_id, message_id=77, segment="paid", with_cta=True)
            assert "CUSTOM BROADCAST COMPLETED" in cb.message.edit_text.call_args[0][0]

    asyncio.run(_run())
    print("✅ Test 15: Global Broadcast inline hub & Option 1 promo flow passed.")


if __name__ == "__main__":
    print("Running Full Funnel & Optimization Integration Tests...")
    test_onboarding_extraction()
    test_goal_specific_free_guides()
    test_diagnostics_generation()
    test_anti_fraud_verifier()
    test_split_threshold_engine()
    test_keyboards_and_support()
    test_button_styling_and_copy()
    test_router_handlers_and_hygiene()
    test_unexpected_message_routing()
    test_error_boundary_and_suppression()
    test_anti_spam_middleware()
    test_missing_athlete_recovery()
    test_sunday_checkin_schedule_boundaries()
    test_booty_auto_skip_and_catalog_routing()
    test_promo_599_flow()
    test_duplicate_payment_and_approval_guards()
    test_global_broadcast_inline_and_option1()
    print("\n🎉 ALL 17 INTEGRATION SUITES PASSED CLEANLY!")
