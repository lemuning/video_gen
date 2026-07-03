import base64

def image_to_base64(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()

def estimate_duration(text: str) -> int:
    return max(5, len(text) // 15)