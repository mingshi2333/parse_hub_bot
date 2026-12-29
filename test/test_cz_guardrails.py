import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault("BOT_TOKEN", "123456:TESTTOKEN")
os.environ.setdefault("API_ID", "12345")
os.environ.setdefault("API_HASH", "testhash")

from pyrogram.enums import ChatMemberStatus, ChatType

from core import bs
from db.models.settings import SettingsScope
from plugins.filters import _channel_access_cache, is_update_allowed
from services.settings import ChannelSettingsTarget, SettingsService


class TestWhitelistAndChannelDefaults(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        _channel_access_cache.clear()

    async def test_public_mode_allows_everyone(self) -> None:
        with (
            patch.object(bs, "allowed_users", []),
            patch.object(bs, "allowed_chats", []),
        ):
            msg = SimpleNamespace(
                from_user=SimpleNamespace(id=999), chat=SimpleNamespace(id=999, type=ChatType.PRIVATE)
            )
            self.assertTrue(await is_update_allowed(AsyncMock(), msg))  # type: ignore[arg-type]

    async def test_whitelist_blocks_stranger_and_allows_admin_and_chat(self) -> None:
        with (
            patch.object(bs, "admin_ids", [100]),
            patch.object(bs, "allowed_users", [200]),
            patch.object(bs, "allowed_chats", [-100111]),
        ):
            cli = AsyncMock()
            stranger = SimpleNamespace(
                from_user=SimpleNamespace(id=999), chat=SimpleNamespace(id=999, type=ChatType.PRIVATE)
            )
            admin = SimpleNamespace(
                from_user=SimpleNamespace(id=100), chat=SimpleNamespace(id=100, type=ChatType.PRIVATE)
            )
            allowed_user = SimpleNamespace(
                from_user=SimpleNamespace(id=200), chat=SimpleNamespace(id=200, type=ChatType.PRIVATE)
            )
            allowed_group = SimpleNamespace(
                from_user=SimpleNamespace(id=999), chat=SimpleNamespace(id=-100111, type=ChatType.SUPERGROUP)
            )
            self.assertFalse(await is_update_allowed(cli, stranger))  # type: ignore[arg-type]
            self.assertTrue(await is_update_allowed(cli, admin))  # type: ignore[arg-type]
            self.assertTrue(await is_update_allowed(cli, allowed_user))  # type: ignore[arg-type]
            self.assertTrue(await is_update_allowed(cli, allowed_group))  # type: ignore[arg-type]

    async def test_private_channel_owned_by_allowed_user_is_auto_allowed(self) -> None:
        with (
            patch.object(bs, "admin_ids", [100]),
            patch.object(bs, "allowed_users", [100]),
            patch.object(bs, "allowed_chats", []),
        ):
            cli = AsyncMock()
            cli.get_chat_member.return_value = SimpleNamespace(status=ChatMemberStatus.OWNER)
            ch_msg = SimpleNamespace(from_user=None, chat=SimpleNamespace(id=-100999, type=ChatType.CHANNEL))
            self.assertTrue(await is_update_allowed(cli, ch_msg))  # type: ignore[arg-type]
            # Second call should hit cache
            self.assertTrue(await is_update_allowed(cli, ch_msg))  # type: ignore[arg-type]
            cli.get_chat_member.assert_awaited_once()

    async def test_channel_clean_defaults_apply_and_respect_explicit_override(self) -> None:
        svc = SettingsService.__new__(SettingsService)
        svc.settings = AsyncMock()
        svc._resolve_config_chain = AsyncMock(return_value=[SimpleNamespace(scope=SettingsScope.CHANNEL)])  # type: ignore[method-assign]
        svc.settings.get_raw_config = AsyncMock(return_value={})

        with patch.object(bs, "channel_clean_defaults", True):
            cfg = await svc.get_config(ChannelSettingsTarget(telegram_chat_id=-100123))
            self.assertFalse(cfg.reply_msg)
            self.assertTrue(cfg.auto_delete_url)
            self.assertTrue(cfg.noprogress)

            # Explicit override in DB must win over channel_clean_defaults
            svc.settings.get_raw_config = AsyncMock(return_value={"reply_msg": True})
            cfg2 = await svc.get_config(ChannelSettingsTarget(telegram_chat_id=-100123))
            self.assertTrue(cfg2.reply_msg)
            self.assertTrue(cfg2.auto_delete_url)
