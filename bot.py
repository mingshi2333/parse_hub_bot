import asyncio
import os
import shutil
from functools import partial
from typing import Any

import pillow_heif
from pyrogram import Client
from pyrogram.errors import RPCError
from pyrogram.types import BotCommand, BotCommandScopeChat

from core import bs
from db.engine import close_db
from db.init import init_db
from i18n import ISO639_MAP
from log import logger, setup_logging
from plugins.admin.alert import send_cookie_alert
from plugins.helpers import ADMIN_COMMANDS, COMMANDS
from services import cookie_health, parse_cache
from utils.cleanup import stale_download_sweeper

pillow_heif.register_heif_opener()

setup_logging(debug=bs.debug)
if bs.debug:
    logger.enable("parsehub")


class Bot(Client):
    def __init__(self) -> None:
        self.cfg = bs
        self._download_sweeper_task: asyncio.Task[None] | None = None

        super().__init__(
            self.cfg.bot_session_name,
            api_id=self.cfg.api_id,
            api_hash=self.cfg.api_hash,
            bot_token=self.cfg.bot_token,
            plugins={"root": "plugins"},
            proxy=self.cfg.bot_proxy,
            workdir=self.cfg.sessions_path,
        )

    async def start(self, *args: Any, **kwargs: Any) -> "Bot":
        os.umask(0o077)
        for d in (
            self.cfg.data_path,
            self.cfg.sessions_path,
            self.cfg.config_path,
            self.cfg.data_path / "db",
            self.cfg.data_path.parent / "logs",
        ):
            if d.exists():
                try:
                    os.chmod(d, 0o700)
                except OSError:
                    pass
        # 启动时清理上次异常退出遗留的下载临时目录
        if self.cfg.download_dir.exists() and not self.cfg.debug_skip_cleanup:
            shutil.rmtree(self.cfg.download_dir, ignore_errors=True)
        logger.info("初始化数据库...")
        await init_db()
        logger.success("数据库初始化完成")

        parse_cache.start_cleanup()
        if not self.cfg.debug_skip_cleanup:
            self._download_sweeper_task = asyncio.create_task(stale_download_sweeper(self.cfg.download_dir))
        cookie_health.set_notifier(partial(send_cookie_alert, self))
        await super().start(*args, **kwargs)
        await self.set_menu()
        await self.set_admin_menu()
        return self

    async def stop(self, *args: Any, **kwargs: Any) -> Client:
        if self._download_sweeper_task is not None:
            self._download_sweeper_task.cancel()
            try:
                await self._download_sweeper_task
            except asyncio.CancelledError:
                pass
            self._download_sweeper_task = None
        await super().stop(*args, **kwargs)
        await close_db()
        # 结束时清理下载残留
        if self.cfg.download_dir.exists() and not self.cfg.debug_skip_cleanup:
            shutil.rmtree(self.cfg.download_dir)
        return self

    async def set_menu(self) -> None:
        commands = await self.get_bot_commands()
        if len(commands) == len(COMMANDS) and all(c.description in str(COMMANDS.values()) for c in commands):
            logger.debug("菜单无变化, 跳过设置")
            return

        for iso639, bcp47 in ISO639_MAP.items():
            tc = {k: v[bcp47] for k, v in COMMANDS.items()}
            await self.set_bot_commands(
                [BotCommand(command=k, description=v) for k, v in tc.items()],
                language_code=iso639,
            )
            logger.debug(f"{iso639 or '默认'} 菜单已设置: {tc}")
            await asyncio.sleep(0.5)

    async def set_admin_menu(self) -> None:
        """管理员的命令菜单额外带上管理命令"""
        lang = self.cfg.language
        commands = [BotCommand(command=k, description=v[lang]) for k, v in {**COMMANDS, **ADMIN_COMMANDS}.items()]
        expected = [(c.command, c.description) for c in commands]
        for uid in self.cfg.admin_ids:
            scope = BotCommandScopeChat(chat_id=uid)
            try:
                current = await self.get_bot_commands(scope=scope)
                if [(c.command, c.description) for c in current] == expected:
                    continue
                await self.set_bot_commands(commands, scope=scope)
                logger.debug(f"管理员 {uid} 菜单已设置")
            except RPCError as e:
                logger.warning(f"设置管理员 {uid} 菜单失败: {e}")


if __name__ == "__main__":
    bot = Bot()
    bot.run()
