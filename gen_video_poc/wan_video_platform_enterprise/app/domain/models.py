from dataclasses import dataclass
from typing import Optional, List

@dataclass
class VideoTask:
    model: str
    text: str
    image_base64: Optional[str] = None
    reference_urls: Optional[List[str]] = None