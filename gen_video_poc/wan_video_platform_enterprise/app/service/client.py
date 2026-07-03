from openai import OpenAI
import json


# 初始化OpenAI客户端
client = OpenAI(
    api_key="your-openai-api-key",
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)

def fetch_data_from_llm(topic: str, time_range: str):
    # 构建查询的 prompt
    prompt = f"""
    请提供关于{topic}在{time_range}内的数据。输出格式为JSON数组，每个元素包括日期和相关数据。例如：{"date": "2023-01-01", "value": 500}
    """

    response = client.chat.completions.create(
        model="qwen3-vl-plus",
        messages=[{"role": "user", "content": prompt}]
    )

    raw_text = response.choices[0].message.content
    try:
        data = json.loads(raw_text)
        return data
    except json.JSONDecodeError:
        raise Exception("无法解析数据，请检查API响应格式。")