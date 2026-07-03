import asyncio
from config import settings
from domain.exceptions import VideoSubmitError, TaskQueryError
from infra.http_client import AsyncHttpClient


class VideoGateway:

    def __init__(self):
        self.client = AsyncHttpClient()

    async def submit(self, payload):
        data = await self.client.post(settings.VIDEO_API_URL, payload)
        if "output" not in data:
            raise VideoSubmitError(data)
        return data["output"]["task_id"]

    async def query(self, task_id):
        while True:
            result = await self.client.get(settings.TASK_QUERY_URL.format(task_id))

            if "output" not in result:
                raise TaskQueryError(result)

            status = result["output"]["task_status"]

            if status == "SUCCEEDED":
                return result["output"]["video_url"]

            if status == "FAILED":
                raise TaskQueryError(result)

            await asyncio.sleep(5)