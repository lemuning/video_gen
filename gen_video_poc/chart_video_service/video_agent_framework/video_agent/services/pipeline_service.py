from video_agent.services.vl_service import VLService
from video_agent.services.video_service import VideoService

class VideoPipeline:

    def __init__(self):
        self.vl = VLService()
        self.video = VideoService()

    async def run(self, image_path: str):
        scenes = self.vl.generate_scenes(image_path)
        print("生成分镜：", scenes)