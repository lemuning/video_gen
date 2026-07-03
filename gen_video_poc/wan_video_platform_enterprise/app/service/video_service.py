import requests
from config import settings
from domain.models import VideoTask
from infra.video_gateway import VideoGateway

class VideoService:

    def __init__(self):
        self.gateway = VideoGateway()

    def _build_payload(self, task: VideoTask):

        if task.model == settings.MODEL_I2V:
            return {
                "model": settings.MODEL_I2V,
                "input": {
                    "prompt": task.text,
                    "img_url": task.image_base64
                },
                "parameters": {
                    "shot_type": settings.SHOT_TYPE,
                    "audio": True,
                    "seed": settings.DEFAULT_SEED
                }
            }

        elif task.model == settings.MODEL_R2V:
            return {
                "model": settings.MODEL_R2V,
                "input": {
                    "prompt": task.text,
                    "reference_urls": task.reference_urls
                },
                "parameters": {
                    "shot_type": settings.SHOT_TYPE,
                    "audio": True,
                    "seed": settings.DEFAULT_SEED
                }
            }

        raise ValueError("Unknown model")

    async def generate(self, task: VideoTask, index: int):

        payload = self._build_payload(task)
        task_id = await self.gateway.submit(payload)
        video_url = await self.gateway.query(task_id)

        save_path = f"segment_{index}.mp4"
        r = requests.get(video_url)

        with open(save_path, "wb") as f:
            f.write(r.content)

        return save_path, video_url