import time
import logging
from collections import OrderedDict, deque
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from config import settings
from utils.tg_helpers import safe_answer

logger = logging.getLogger("ANTI_SPAM")

CALM_TOAST = "🙏 እባክዎ ትንሽ ይረጋጉ: አንድ ጊዜ ብቻ ይንኩ 😊"
CALM_CHAT_MSG = (
    "🙏 <b>እባክዎ ትንሽ ይረጋጉ...</b>\n\n"
    "አንድ ጊዜ ብቻ መንካት ይበቃል። የመረጡትን እያዘጋጀሁ ነው፣ ትንሽ ይጠብቁኝ 😊"
)

# Inline callbacks whose host message is single-use / transitions forward
_ONE_SHOT_PREFIXES = (
    "gender:",
    "age:",
    "weight:",
    "goal:",
    "freq:",
    "level:",
    "commit_YES",
    "open_payment_page",
    "promo_599:",
    "restart_flow",
    "resume_onboarding",
    "chk_days:",
)

# Admin / moderation callbacks that must never be blocked
_ADMIN_EXEMPT_PREFIXES = (
    "approve:",
    "reject:",
    "adm_",
    "paypage:",
    "noop_page",
)

_MENU_BUTTON_TEXTS = {
    "🏋️‍♀️ የኔ ፕላን",
    "🏋️‍♀️ የእኔ ፕሮግራም",
    "💳 ክፍያ / ደረሰኝ",
    "💳 ክፍያ ፈጽም / ደረሰኝ ላክ",
    "🎁 ነፃ መመሪያ",
    "🎁 ነፃ የፎርም መመሪያ (PDF)",
    "ℹ️ ስለ ብሩክቲ",
    "ℹ️ ስለ ብሩክታዊት (@gebdaw)",
}


def _is_one_shot_callback(data: str) -> bool:
    return any(data.startswith(prefix) for prefix in _ONE_SHOT_PREFIXES)


def _is_admin_exempt_callback(data: str) -> bool:
    return any(data.startswith(prefix) for prefix in _ADMIN_EXEMPT_PREFIXES)


class AntiSpamMiddleware(BaseMiddleware):
    """
    Prevents concurrent button spamming, duplicate one-shot inline clicks,
    rapid menu/command flooding, and responds with one calm respectful message.
    """

    def __init__(
        self,
        action_cooldown_sec: float = 3.0,
        notice_cooldown_sec: float = 5.0,
        burst_window_sec: float = 2.5,
        burst_max_events: int = 3,
        consumed_ttl_sec: float = 120.0,
    ):
        self.action_cooldown_sec = action_cooldown_sec
        self.notice_cooldown_sec = notice_cooldown_sec
        self.burst_window_sec = burst_window_sec
        self.burst_max_events = burst_max_events
        self.consumed_ttl_sec = consumed_ttl_sec

        self._active_users: set[int] = set()
        self._consumed_msg_buttons: OrderedDict[tuple[int, int], float] = OrderedDict()
        self._last_action_at: OrderedDict[tuple[int, str], float] = OrderedDict()
        self._last_notice_at: Dict[int, float] = {}
        self._msg_timestamps: Dict[int, deque[float]] = {}
        self._seen_media_groups: OrderedDict[tuple[int, str], float] = OrderedDict()

    def _prune_ordered(self, store: OrderedDict, max_len: int, ttl: float, now: float):
        while store:
            _, ts = next(iter(store.items()))
            if (now - ts) > ttl or len(store) > max_len:
                store.popitem(last=False)
            else:
                break

    async def _send_calm_notice(self, event: TelegramObject, user_id: int, now: float):
        if isinstance(event, CallbackQuery):
            await safe_answer(event, CALM_TOAST)

        last_notice = self._last_notice_at.get(user_id, 0.0)
        if (now - last_notice) < self.notice_cooldown_sec:
            return

        self._last_notice_at[user_id] = now
        if len(self._last_notice_at) > 5000:
            self._last_notice_at.clear()

        try:
            if isinstance(event, CallbackQuery) and event.message:
                await event.message.answer(CALM_CHAT_MSG, parse_mode="HTML")
            elif isinstance(event, Message):
                await event.answer(CALM_CHAT_MSG, parse_mode="HTML")
        except Exception as e:
            logger.debug("Calm notice send skipped for %s: %s", user_id, e)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        now = time.monotonic()

        if isinstance(event, CallbackQuery):
            return await self._handle_callback(handler, event, data, now)

        if isinstance(event, Message):
            return await self._handle_message(handler, event, data, now)

        return await handler(event, data)

    async def _handle_callback(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        callback: CallbackQuery,
        data: Dict[str, Any],
        now: float,
    ) -> Any:
        if not callback.from_user:
            return await handler(callback, data)

        user_id = callback.from_user.id
        cb_data = callback.data or ""

        # Allow admins to approve/reject/paginate rapidly in groups or /admin
        if _is_admin_exempt_callback(cb_data):
            return await handler(callback, data)

        # Allow non-private group moderation callbacks unimpeded
        if callback.message and callback.message.chat.type != "private":
            return await handler(callback, data)

        # 1. Prevent concurrent execution for the same user (drops stacked taps immediately)
        if user_id in self._active_users:
            await self._send_calm_notice(callback, user_id, now)
            return None

        # 2. Prevent double-taps on single-use inline keyboards before safe_delete completes
        self._prune_ordered(self._consumed_msg_buttons, 5000, self.consumed_ttl_sec, now)
        msg_id = callback.message.message_id if callback.message else 0
        one_shot = _is_one_shot_callback(cb_data) and msg_id > 0
        if one_shot and (user_id, msg_id) in self._consumed_msg_buttons:
            await self._send_calm_notice(callback, user_id, now)
            return None

        # 3. Cooldown for repeatable inline buttons (buy_now, checkin:new, etc.)
        self._prune_ordered(self._last_action_at, 5000, self.action_cooldown_sec * 4, now)
        action_key = (user_id, f"cb:{cb_data}")
        if not one_shot:
            prev_ts = self._last_action_at.get(action_key)
            if prev_ts is not None and (now - prev_ts) < self.action_cooldown_sec:
                await self._send_calm_notice(callback, user_id, now)
                return None

        if one_shot:
            self._consumed_msg_buttons[(user_id, msg_id)] = now
        self._last_action_at[action_key] = now

        self._active_users.add(user_id)
        try:
            return await handler(callback, data)
        finally:
            self._active_users.discard(user_id)

    async def _handle_message(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        message: Message,
        data: Dict[str, Any],
        now: float,
    ) -> Any:
        if not message.from_user:
            return await handler(message, data)

        # Group messages are handled separately by admin/reply routers
        if message.chat.type != "private":
            return await handler(message, data)

        user_id = message.from_user.id
        text = (message.text or "").strip()

        # Always keep /admin and admin cancel responsive for admins
        if user_id in settings.admin_ids_list and (
            text.startswith("/admin") or text.startswith("/cancel") or text in ("⏳ Pending Payment", "📦 Products", "📢 Global Broadcast")
        ):
            return await handler(message, data)

        # Deduplicate multi-image Telegram albums so 1 album forwards cleanly without flooding
        if message.media_group_id:
            self._prune_ordered(self._seen_media_groups, 2000, 15.0, now)
            mg_key = (user_id, str(message.media_group_id))
            if mg_key in self._seen_media_groups:
                return None
            self._seen_media_groups[mg_key] = now

        # 1. Block concurrent messages while bot is busy processing an onboarding/upload step
        if user_id in self._active_users:
            await self._send_calm_notice(message, user_id, now)
            return None

        # 2. Cooldown on repeated commands (/start, /reset) and persistent bottom menu buttons
        if text.startswith("/") or text in _MENU_BUTTON_TEXTS:
            cmd_tag = text.split()[0].lower() if text.startswith("/") else text
            action_key = (user_id, f"msg:{cmd_tag}")
            self._prune_ordered(self._last_action_at, 5000, self.action_cooldown_sec * 4, now)
            prev_ts = self._last_action_at.get(action_key)
            if prev_ts is not None and (now - prev_ts) < self.action_cooldown_sec:
                await self._send_calm_notice(message, user_id, now)
                return None
            self._last_action_at[action_key] = now

        # 3. Sliding-window burst flood guard for arbitrary rapid messages
        window = self._msg_timestamps.get(user_id)
        if window is None:
            if len(self._msg_timestamps) > 5000:
                self._msg_timestamps.clear()
            window = deque()
            self._msg_timestamps[user_id] = window

        while window and (now - window[0]) > self.burst_window_sec:
            window.popleft()

        if len(window) >= self.burst_max_events:
            await self._send_calm_notice(message, user_id, now)
            return None

        window.append(now)

        self._active_users.add(user_id)
        try:
            return await handler(message, data)
        finally:
            self._active_users.discard(user_id)
