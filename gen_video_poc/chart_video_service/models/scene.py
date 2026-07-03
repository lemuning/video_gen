from dataclasses import dataclass

@dataclass
class Scene:
    scene_id: int
    text: str
    duration: int = None