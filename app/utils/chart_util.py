import logging
import os
from typing import List

import matplotlib
import matplotlib.pyplot as plt
import seaborn as sns

from app.domain.models import DataPoint

# 配置中文字体
matplotlib.rcParams['font.sans-serif'] = ['SimHei']  # 使用黑体字体
matplotlib.rcParams['axes.unicode_minus'] = False  # 正常显示负号

logger = logging.getLogger(__name__)

def generate_chart(data_points: List[DataPoint], output_path: str) -> str:
    """
    生成趋势图表并保存到指定路径。
    """
    logger.info("生成图表", extra={"count": len(data_points), "output": output_path})
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    dates = [dp.date for dp in data_points]
    values = [dp.value for dp in data_points]

    plt.figure(figsize=(10, 6))
    sns.lineplot(x=dates, y=values, marker='o', label="数据趋势")
    plt.title('趋势图')
    plt.xlabel('日期')
    plt.ylabel('数值')
    plt.xticks(rotation=45)
    plt.tight_layout()

    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()

    logger.info("图表已保存", extra={"path": output_path})
    return output_path