import os
from pathlib import Path
from typing import Annotated, Any

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import make_url

load_dotenv()


class BotSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str = Field(...)
    api_id: str = Field(...)
    api_hash: str = Field(...)
    bot_proxy: str | None = Field(default=None)
    data_path: Path = Field(default=Path("data"))
    language: str = Field(default="zh-hans")
    admin_ids: Annotated[list[int], NoDecode] = Field(default=[], description="Bot 管理员 ID, 逗号分隔")
    allowed_users: Annotated[list[int], NoDecode] = Field(
        default=[], description="允许使用的用户 ID 白名单, 逗号分隔; 与 allowed_chats 均为空时为公开模式"
    )
    allowed_chats: Annotated[list[int], NoDecode] = Field(
        default=[], description="允许使用的群组/频道 ID 白名单, 逗号分隔 (如 -1001234567890)"
    )
    max_concurrent_downloads: int = Field(default=1, ge=1, description="最大并发下载/处理任务数")
    ffmpeg_threads: int = Field(default=1, ge=1, description="ffmpeg 最大线程数, 防止打满低核容器 CPU")
    max_download_size_mb: int = Field(default=500, ge=0, description="单文件最大下载体积 (MB), 0 表示不限制")
    channel_clean_defaults: bool = Field(
        default=True,
        description="频道默认启用干净模式: 不回复原消息、关闭进度条、解析成功后自动删除原链接",
    )
    cache_max_entries: int = Field(default=30000, ge=0, description="缓存最大条数, 0 为不限制")
    cache_disabled: bool = Field(default=False, description="禁用缓存")

    rate_limit_enabled: bool = Field(default=False, description="启用解析速率限制")
    rate_limit_burst: int = Field(default=5, ge=0, description="突发请求阈值, 0 为不限制")
    rate_limit_burst_window: float = Field(default=60, gt=0, description="突发请求统计窗口, 单位秒")
    rate_limit_cooldown: float = Field(default=180, gt=0, description="触发限速后的冷却时间, 单位秒")
    rate_limit_throttle: int = Field(default=1, ge=0, description="冷却期内允许解析次数, 0 为禁止解析")
    rate_limit_throttle_window: float = Field(default=5, gt=0, description="冷却期内允许解析次数对应的统计窗口, 单位秒")
    # chat_id 在 RATE_LIMIT_BURST_WINDOW 秒内达到 RATE_LIMIT_BURST 次解析后，进入 RATE_LIMIT_COOLDOWN 秒冷却期;
    # 冷却期内每 RATE_LIMIT_THROTTLE_WINDOW 秒最多允许 RATE_LIMIT_THROTTLE 次解析.

    download_dir: Path = Path("downloads")

    database_url: str = Field(default="sqlite+aiosqlite:///data/db/database.db")

    debug: bool = Field(default=False)
    debug_skip_cleanup: bool = Field(default=False, description="跳过资源清理")

    demo_mode: bool = Field(default=False, description="启用演示模式")

    def model_post_init(self, __context: Any) -> None:
        """模型初始化后的操作"""
        self.sessions_path.mkdir(parents=True, exist_ok=True)
        self.config_path.mkdir(parents=True, exist_ok=True)

        url = make_url(self.database_url)
        if url.get_backend_name() == "sqlite" and url.database:
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)

        if self.ffmpeg_threads > 0:
            os.environ.setdefault("PARSEHUB_FFMPEG_THREADS", str(self.ffmpeg_threads))
        if self.max_download_size_mb > 0:
            os.environ.setdefault("PARSEHUB_MAX_FILESIZE", f"{self.max_download_size_mb}M")

    @property
    def whitelist_enabled(self) -> bool:
        return bool(self.allowed_users or self.allowed_chats)

    @property
    def effective_allowed_users(self) -> frozenset[int]:
        return frozenset(self.allowed_users) | frozenset(self.admin_ids)

    @property
    def sessions_path(self) -> Path:
        return self.data_path / "sessions"

    @property
    def config_path(self) -> Path:
        return self.data_path / "config"

    @property
    def bot_session_name(self) -> str:
        return f"bot_{self.bot_token.split(':')[0]}"

    @field_validator("bot_proxy", mode="before")
    @classmethod
    def bot_proxy_init(cls, v: str | None) -> str | None:
        """BOT_PROXY= 空串视为未配置"""
        return v or None

    @field_validator("admin_ids", "allowed_users", "allowed_chats", mode="before")
    @classmethod
    def admin_ids_init(cls, v: str | list[int]) -> list[int] | list[str]:
        if isinstance(v, str):
            return [i.strip() for i in v.split(",") if i.strip()]
        return v

    @field_validator("data_path", mode="before")
    @classmethod
    def data_path_init(cls, v: str | Path) -> Path:
        p = Path(v) if isinstance(v, str) else v
        p.mkdir(exist_ok=True, parents=True)
        return p


bs = BotSettings()  # type: ignore[call-arg]
