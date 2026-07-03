import json
import re
from openai import OpenAI
from video_agent.config.settings import settings
from video_agent.core.exceptions import VLGenerateException
from video_agent.utils.base64_util import image_to_base64

class VLService:

    def __init__(self):
        self.client = OpenAI(
            api_key=settings.DASHSCOPE_API_KEY,
            base_url=settings.VL_API_URL
        )

    def generate_scenes(self, image_path: str):
        image_base64 = image_to_base64(image_path)

        prompt = "请生成图表讲解JSON数组"

        completion = self.client.chat.completions.create(
            model=settings.MODEL_VL,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image_url","image_url":{"url": f"data:image/jpeg;base64,{image_base64}"}},
                    {"type": "text","text": prompt}
                ],
            }],
        )

        raw_text = completion.choices[0].message.content

        try:
            return json.loads(raw_text)
        except:
            match = re.search(r"\[.*\]", raw_text, re.S)
            if not match:
                raise VLGenerateException("VL JSON解析失败")
            return json.loads(match.group())