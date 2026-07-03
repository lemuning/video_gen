import asyncio
from domain.models import VideoTask
from service.video_service import VideoService
from config import settings

async def run_pipeline():

    service = VideoService()

    first_task = VideoTask(
        model=settings.MODEL_I2V,
        text="大家好，这是第一段讲解。",
        image_base64="base64_image_here"
    )

    await service.generate(first_task, 1)

if __name__ == "__main__":
    asyncio.run(run_pipeline())