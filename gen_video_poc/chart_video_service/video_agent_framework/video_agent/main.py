import asyncio
from video_agent.services.pipeline_service import VideoPipeline

async def main():
    pipeline = VideoPipeline()
    await pipeline.run("example.jpg")

if __name__ == "__main__":
    asyncio.run(main())