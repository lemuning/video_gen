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

# def generate_chart(data_points: List[DataPoint], output_path: str) -> str:
#     """
#     生成趋势图表并保存到指定路径。
#     """
#     logger.info("生成图表", extra={"count": len(data_points), "output": output_path})
#     os.makedirs(os.path.dirname(output_path), exist_ok=True)
#
#     dates = [dp.date for dp in data_points]
#     values = [dp.value for dp in data_points]
#
#     plt.figure(figsize=(10, 6),dpi=300)
#     sns.lineplot(x=dates, y=values, marker='o', label="数据趋势")
#     plt.title('趋势图',fontsize=20,fontweight='bold')
#     plt.xlabel('日期', fontsize=18)
#     plt.ylabel('数值', fontsize=18)
#     plt.xticks(rotation=45, fontsize=16)
#     plt.yticks(fontsize=16)
#     plt.tight_layout()
#
#     plt.savefig(output_path, dpi=300, bbox_inches='tight')
#     plt.close()
#
#     logger.info("图表已保存", extra={"path": output_path})
#     return output_path

def generate_chart(data_points: List[DataPoint], output_path: str) -> str:
    """
    生成趋势图表并保存到指定路径。
    """
    logger.info("生成图表", extra={"count": len(data_points), "output": output_path})
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    dates = [dp.date for dp in data_points]
    values = [dp.value for dp in data_points]

    plt.figure(figsize=(10, 6),dpi=300)
    sns.lineplot(x=dates, y=values, marker='o', label="数据趋势", color='white', linewidth=4, markersize=6)
    plt.title('趋势图',fontsize=24,fontweight='bold', color='white')
    plt.xlabel('日期', fontsize=20, color='white')
    plt.ylabel('数值', fontsize=20, color='white')
    plt.xticks(rotation=45, fontsize=18, color='white')
    plt.yticks(fontsize=18, color='white')
    plt.tight_layout()

    plt.savefig(output_path, dpi=300, bbox_inches='tight', transparent=True)
    plt.close()

    logger.info("图表已保存", extra={"path": output_path})
    return output_path