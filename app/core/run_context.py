import json
import logging
import os
import shutil
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional


logger = logging.getLogger(__name__)


def _now_compact() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def new_run_id(prefix: str = "run") -> str:
    return f"{prefix}_{_now_compact()}_{uuid.uuid4().hex[:8]}"


@dataclass(frozen=True)
class RunContext:
    run_id: str
    run_dir: str
    artifacts_dir: str
    manifest_path: str

    def ensure_dirs(self) -> None:
        os.makedirs(self.run_dir, exist_ok=True)
        os.makedirs(self.artifacts_dir, exist_ok=True)
        os.makedirs(os.path.dirname(self.manifest_path), exist_ok=True)

    def artifact_path(self, *parts: str) -> str:
        path = os.path.join(self.artifacts_dir, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path

    def record_event(self, event: Dict[str, Any]) -> None:
        """
        追加一行 JSON 到 manifest（JSONL），保证每一步都有可追溯的输入/输出索引。
        """
        event = dict(event)
        event.setdefault("run_id", self.run_id)
        event.setdefault("ts", time.time())
        with open(self.manifest_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def save_json(self, rel_path: str, obj: Any) -> str:
        path = self.artifact_path(rel_path)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        self.record_event({"type": "artifact", "format": "json", "path": path})
        return path

    def save_text(self, rel_path: str, text: str) -> str:
        path = self.artifact_path(rel_path)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        self.record_event({"type": "artifact", "format": "text", "path": path})
        return path

    def save_bytes(self, rel_path: str, data: bytes) -> str:
        path = self.artifact_path(rel_path)
        with open(path, "wb") as f:
            f.write(data)
        self.record_event({"type": "artifact", "format": "bytes", "path": path})
        return path

    def copy_in(self, src_path: str, rel_path: str) -> str:
        dst_path = self.artifact_path(rel_path)
        shutil.copyfile(src_path, dst_path)
        self.record_event({"type": "artifact", "format": "copy", "src": src_path, "path": dst_path})
        return dst_path

