import time
from typing import Any

from pyrogram import Client, filters
from pyrogram.enums import ChatMemberStatus, ChatType
from pyrogram.types import CallbackQuery, ChosenInlineResult, InlineQuery, Message, MessageOriginChannel, User

from core import bs
from db.session import get_session
from log import logger
from plugins.context import get_config_target
from services import ChannelSettingsTarget, ParseService, SettingsService

_channel_access_cache: dict[int, tuple[float, bool]] = {}
_CHANNEL_ACCESS_TTL = 300.0


async def is_update_allowed(cli: Client, update: Message | InlineQuery | ChosenInlineResult | CallbackQuery) -> bool:
    if not bs.whitelist_enabled:
        return True

    allowed_users = bs.effective_allowed_users
    from_user = getattr(update, "from_user", None)
    if from_user and from_user.id in allowed_users:
        return True

    chat = getattr(update, "chat", None)
    if chat is None and isinstance(update, CallbackQuery) and update.message:
        chat = update.message.chat

    if chat and chat.id is not None:
        if chat.id in bs.allowed_chats:
            return True

        if chat.type == ChatType.CHANNEL and allowed_users:
            now = time.monotonic()
            cached = _channel_access_cache.get(chat.id)
            if cached and cached[0] > now:
                return cached[1]
            allowed = False
            for uid in allowed_users:
                try:
                    member = await cli.get_chat_member(chat.id, uid)
                    if member.status in {ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR}:
                        allowed = True
                        break
                except Exception:
                    continue
            _channel_access_cache[chat.id] = (now + _CHANNEL_ACCESS_TTL, allowed)
            if allowed:
                return True

    logger.debug(
        f"白名单拦截: type={type(update).__name__}, "
        f"user_id={from_user.id if from_user else None}, "
        f"chat_id={chat.id if chat else None}"
    )
    return False


async def _access_allowed(
    _: Any, cli: Client, update: Message | InlineQuery | ChosenInlineResult | CallbackQuery
) -> bool:
    return await is_update_allowed(cli, update)


access_allowed_filter = filters.create(_access_allowed)
"""白名单权限过滤（未配置 ALLOWED_USERS / ALLOWED_CHATS 时放行全部）"""


def platform_filter(use_config: bool = False) -> filters.Filter:
    """
    平台过滤器
    Args:
        use_config: 使用用户配置

    Returns:

    """

    async def func(flt: Any, __: Any, update: Message | InlineQuery) -> bool:
        t: str | None = None
        match update:
            case Message():
                t = update.caption or update.text
            case InlineQuery():
                t = update.query

        if not (platform := ParseService().parser.get_platform(t)):
            return False

        if flt.use_config is False:
            return True

        async with get_session() as session:
            target = get_config_target(update)
            config = await SettingsService(session).get_config(target)
            if platform.id in config.disabled_platforms:
                return False
            return True

    return filters.create(func, use_config=use_config)


async def _via_me(_: Any, __: Any, update: Message) -> bool:
    return bool(update.via_bot and update.via_bot.is_self)


via_me_filter = filters.create(_via_me)


async def _forwarded_from_bot(_: Any, __: Any, update: Message) -> bool:
    sender_user: User | None = getattr(update.forward_origin, "sender_user", None)
    if sender_user and sender_user.is_bot:
        return True
    return False


forwarded_from_bot_filter = filters.create(_forwarded_from_bot)
"""转发的 bot 消息"""


async def _allow_channel_auto_forward_parse_filter(_: Any, cli: Client, update: Message) -> bool:
    if not update.forward_origin:
        return True

    if not update.automatic_forward:
        return True

    if not isinstance(update.forward_origin, MessageOriginChannel):
        return True

    if not update.forward_origin.chat or not (cid := update.forward_origin.chat.id):
        return True

    try:
        await cli.get_chat_member(cid, "me")
    except Exception:
        return True

    if not (platform := ParseService().parser.get_platform(update.text)):
        return False

    async with get_session() as session:
        config = await SettingsService(session).get_config(ChannelSettingsTarget(telegram_chat_id=cid))
        if platform.id in config.disabled_platforms:
            return True
        return False


allow_channel_auto_forward_parse_filter = filters.create(_allow_channel_auto_forward_parse_filter)
"""判断群组中关联频道自动转发的消息是否允许解析, 避免与频道解析重复"""
