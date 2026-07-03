import json
import logging
import os
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Optional


class JsonFormatter(logging.Formatter):
    """
    统一 JSON 日志（写文件），方便企业落地做采集/检索。
    控制台仍使用易读的文本格式。
    """

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "funcName": record.funcName,
            "lineNo": record.lineno,
        }
        # 附加结构化字段（如果调用端用 logger.info(msg, extra={...})）
        for k, v in getattr(record, "__dict__", {}).items():
            if k.startswith("_"):
                continue
            if k in payload:
                continue
            if k in ("args", "exc_info", "exc_text", "stack_info", "msg"):
                continue
            # 只把“常见自定义字段”写进去，避免把 handler 等复杂对象写爆
            if isinstance(v, (str, int, float, bool)) or v is None:
                payload[k] = v
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(
    *,
    run_dir: str,
    level: str = "INFO",
    console: bool = True,
    max_bytes: int = 20 * 1024 * 1024,
    backup_count: int = 10,
) -> str:
    """
    配置全局日志：
    - 控制台：人类可读
    - 文件：JSON 行日志 + 轮转
    返回日志文件路径。
    """
    os.makedirs(run_dir, exist_ok=True)
    log_dir = os.path.join(run_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)

    log_file = os.path.join(log_dir, "app.log")

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(JsonFormatter())
    root.addHandler(file_handler)

    if console:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(level)
        console_handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )
        root.addHandler(console_handler)

    # 降噪：第三方库
    logging.getLogger("aiohttp").setLevel("WARNING")
    logging.getLogger("matplotlib").setLevel("WARNING")
    logging.getLogger("urllib3").setLevel("WARNING")

    root.info("logging configured", extra={"run_dir": run_dir, "log_file": log_file})
    return log_file

