from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass(frozen=True)
class DataPoint:
    date: str
    value: float


@dataclass(frozen=True)
class Scene:
    scene: int
    text: str


def normalize_scenes(raw: Any) -> List[Scene]:
    """
    兼容模型输出：
    - [{"scene": 1, "text": "..."}]
    - [{"scene": "1", "text": "..."}]
    """
    if not isinstance(raw, list):
        raise ValueError("scenes 必须是 JSON 数组")
    out: List[Scene] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("scenes 元素必须是对象")
        if "scene" not in item or "text" not in item:
            raise ValueError("scenes 元素必须包含 scene/text")
        out.append(Scene(scene=int(item["scene"]), text=str(item["text"]).strip()))
    out.sort(key=lambda s: s.scene)
    return out

