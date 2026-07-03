import os
import base64
import asyncio
import aiohttp
import requests
import json
import re
import matplotlib.pyplot as plt
import seaborn as sns
from openai import OpenAI
from config import Settings

# 配置API
DASHSCOPE_API_KEY = 'your-dashscope-api-key'
VIDEO_API_URL = 'your-video-api-url'
TASK_QUERY_URL = 'your-task-query-url'
CLIENT = OpenAI(
    api_key="your-openai-api-key",
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)

# 全局参数
MODEL_VL = "qwen3-vl-plus"
MODEL_VIDEO_I2V = "wan2.6-i2v"
MODEL_VIDEO_R2V = "wan2.6-r2v-flash"
TARGET_SECONDS = 15
MIN_SECONDS = 5
MAX_SECONDS = 15

# 获取最近一周的黄金价格（假设是通过联网搜索，以下为模拟）
def fetch_gold_price_data():
    prompt = """
    请提供最近一周的黄金价格趋势数据。输出数据包括日期和黄金价格。
    """
    response = CLIENT.chat.completions.create(
        model=MODEL_VL,
        messages=[{"role": "user", "content": prompt}]
    )
    raw_text = response.choices[0].message.content
    try:
        # 解析JSON格式数据
        data = json.loads(raw_text)
        return data
    except json.JSONDecodeError:
        raise Exception("无法解析黄金价格数据，请检查API响应格式。")

# 生成黄金价格趋势图
def generate_price_trend_chart(gold_price_data, chart_save_path):
    dates = [item['date'] for item in gold_price_data]
    prices = [item['price'] for item in gold_price_data]

    # 使用matplotlib绘制图表
    plt.figure(figsize=(10, 6))
    sns.lineplot(x=dates, y=prices, marker='o', label="黄金价格")
    plt.title('最近一周黄金价格趋势')
    plt.xlabel('日期')
    plt.ylabel('黄金价格（单位：元）')
    plt.xticks(rotation=45)
    plt.tight_layout()

    # 保存图表到本地
    plt.savefig(chart_save_path)
    plt.close()

# 将图片转为Base64格式
def image_to_base64(image_path):
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")

# 获取黄金价格数据并生成图表
async def main_pipeline():
    # Step 1: 获取最近一周的黄金价格数据
    gold_price_data = fetch_gold_price_data()

    # Step 2: 生成黄金价格趋势图并保存到本地
    chart_save_path = "gold_price_trend.png"
    generate_price_trend_chart(gold_price_data, chart_save_path)

    # Step 3: 将图像转换为Base64格式
    image_base64 = image_to_base64(chart_save_path)

    # 返回图像路径和Base64编码（可作为URL）
    image_url = f"data:image/png;base64,{image_base64}"
    return chart_save_path, image_url

# 执行主流程
if __name__ == "__main__":
    local_image_path, image_url = asyncio.run(main_pipeline())
    print(f"图表已保存至: {local_image_path}")
    print(f"图表的URL为: {image_url}")