# 视频生成Pipeline - 企业级重构版

## 架构概述

本项目已重构为企业级、模块化、可扩展的代码架构：

```
gen_video/
├── app/
│   ├── config/          # 配置管理（settings, logging）
│   ├── core/            # 核心框架（RunContext, Step, Pipeline）
│   ├── domain/          # 领域模型和异常
│   ├── services/        # 外部服务封装（LLM, Video）
│   └── utils/           # 工具函数（base64, chart, video）
├── main.py              # 入口文件
├── config.py            # 旧配置（向后兼容）
└── requirements.txt     # 依赖列表
```

## 核心特性

### 1. 模块化设计
- **Step模式**: 每个业务步骤都是独立的`Step`类，可插拔、可测试
- **Pipeline编排**: 统一的Pipeline编排器管理步骤执行顺序
- **服务层**: LLM和Video服务独立封装，便于替换

### 2. 完整的日志和追溯
- **按run归档**: 每次运行都有独立的`run_id`和目录
- **JSON日志**: 结构化日志便于采集和分析
- **Manifest**: 每一步的输入/输出都记录在`manifest.jsonl`中

### 3. 工件落盘
- **自动保存**: 每一步的输出都自动保存到`outputs/<run_id>/artifacts/`
- **完整追溯**: 所有中间文件（图表、分镜、视频片段等）都保留

## 使用方式

### 方式1: 命令行参数（推荐）

```bash
# 完整流程（从数据拉取到视频生成）
python main.py --topic "北京最高温度" --time-range "2026-03-01到2026-03-05"
# 使用已有图表（跳过数据拉取和图表生成）
python main.py --chart-image "path/to/chart.png" --avatar-image "path/to/avatar.png"

# 指定输出目录
python main.py --chart-image "chart.png" --output-dir "./my_outputs"
```

### 方式2: 兼容旧代码

```bash
# 旧方式仍然支持
python main.py "path/to/chart.png" ["path/to/avatar.png"]
```

## 环境变量配置

创建`.env`文件或设置系统环境变量：

```bash
# API配置
DASHSCOPE_API_KEY=your_api_key_here
VL_API_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
VIDEO_API_URL=https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis
TASK_QUERY_URL=https://dashscope.aliyuncs.com/api/v1/tasks/{}

# 模型配置
MODEL_VL=qwen3-vl-plus
MODEL_I2V=wan2.6-i2v
MODEL_R2V=wan2.6-r2v-flash

# 输出配置
OUTPUT_DIR=./outputs
LOG_LEVEL=INFO

# 视频参数
VIDEO_SIZE=1280*720
SHOT_TYPE=single
DEFAULT_SEED=1234
```

## 输出结构

每次运行都会在`outputs/<run_id>/`目录下生成：

```
outputs/
└── run_20240101_120000_abc12345/
    ├── artifacts/              # 所有中间产物
    │   ├── step1_fetch_data.json
    │   ├── step2_chart.png
    │   ├── step3_scenes.json
    │   ├── step4_i2v_segment_1.mp4
    │   ├── step6_r2v_segment_2.mp4
    │   └── step7_final_video.mp4
    ├── logs/
    │   └── app.log              # JSON格式日志
    └── manifest.jsonl           # 执行轨迹（JSONL格式）
```

## 扩展开发

### 添加新的Step

1. 在`app/core/business_steps.py`中定义新的Step类：

```python
class MyNewStep(Step[MyInput, MyOutput]):
    name = "my_new_step"
    
    def _run(self, ctx: RunContext, step_input: MyInput) -> MyOutput:
        # 实现逻辑
        # 使用ctx.save_*保存输出
        # 使用ctx.record_event记录事件
        return MyOutput(...)
```

2. 在`app/core/pipeline.py`中集成到Pipeline

### 自定义Pipeline

可以创建新的Pipeline类，组合不同的Step：

```python
class CustomPipeline:
    def __init__(self):
        self.my_step = MyNewStep()
        # ...
    
    def run(self, ctx: RunContext, input: PipelineInput) -> PipelineOutput:
        # 编排步骤
        pass
```

## 依赖安装

```bash
pip install -r requirements.txt
```

## 注意事项

1. **API Key**: 确保设置了`DASHSCOPE_API_KEY`环境变量
2. **MoviePy**: 视频拼接需要`moviepy`，首次使用可能需要下载ffmpeg
3. **日志文件**: 日志会自动轮转，最大20MB，保留10个备份

## 故障排查

- **查看日志**: `outputs/<run_id>/logs/app.log`
- **查看Manifest**: `outputs/<run_id>/manifest.jsonl`（JSONL格式，每行一个JSON对象）
- **检查配置**: 确保所有必需的环境变量已设置
