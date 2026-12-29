import asyncio
import shutil
import time
from pathlib import Path

from log import logger

_cleanup_logger = logger.bind(name="Cleanup")


def _latest_mtime(path: Path) -> float:
    latest = path.stat().st_mtime
    if path.is_dir():
        for child in path.rglob("*"):
            try:
                mtime = child.stat().st_mtime
            except OSError:
                continue
            if mtime > latest:
                latest = mtime
    return latest


def cleanup_stale_downloads(download_dir: Path, max_age_seconds: float = 3600.0, *, now: float | None = None) -> int:
    """清理下载目录中超过 max_age_seconds 未更新的残留文件/子目录。"""
    if not download_dir.exists():
        return 0

    cutoff = (time.time() if now is None else now) - max_age_seconds
    removed = 0
    for entry in list(download_dir.iterdir()):
        try:
            if _latest_mtime(entry) > cutoff:
                continue
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
            removed += 1
        except OSError as e:
            _cleanup_logger.debug(f"清理下载残留失败: {entry}, err={e}")
    return removed


async def stale_download_sweeper(
    download_dir: Path,
    *,
    interval_seconds: float = 1800.0,
    max_age_seconds: float = 3600.0,
) -> None:
    """后台定时巡检并清理孤儿下载残留。"""
    while True:
        await asyncio.sleep(interval_seconds)
        removed = await asyncio.to_thread(cleanup_stale_downloads, download_dir, max_age_seconds)
        if removed:
            _cleanup_logger.info(f"定期清理孤儿下载残留 {removed} 项")
