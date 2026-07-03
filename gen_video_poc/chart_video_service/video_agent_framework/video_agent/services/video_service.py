import asyncio
import aiohttp
import requests
from video_agent.config.settings import settings
from video_agent.core.exceptions import VideoSubmitException, VideoTaskFailedException
from video_agent.utils.base64_util import estimate_duration

class VideoService:

    async def submit_task(self, session, payload):
        async with session.post(settings.VIDEO_API_URL, json=payload) as resp:
            data = await resp.json()
            if "output" not in data:
                raise VideoSubmitException(data)
            return data["output"]["task_id"]

    async def query_task(self, session, task_id):
        while True:
            async with session.get(settings.TASK_QUERY_URL.format(task_id)) as resp:
                result = await resp.json()
                status = result["output"]["task_status"]
                if status == "SUCCEEDED":
                    return result["output"]["video_url"]
                if status == "FAILED":
                    raise VideoTaskFailedException(result)
            await asyncio.sleep(5)

    async def generate_video(self, payload, index: int):
        async with aiohttp.ClientSession() as session:
            task_id = await self.submit_task(session, payload)
            video_url = await self.query_task(session, task_id)

            save_path = f"segment_{index}.mp4"
            r = requests.get(video_url)
            with open(save_path, "wb") as f:
                f.write(r.content)

            return save_path, video_url