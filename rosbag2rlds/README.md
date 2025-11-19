# leju-rosbag-to-rlds

Conversion utilities that turn ROS bag recordings into Open-X RLDS datasets.

## 目录结构说明

### `tools/` - 核心转换工具
包含 ROSbag 到 Open-X RLDS 格式转换的核心脚本：
- **`rosbag_to_openx.py`**: 主转换脚本，将 ROSbag 文件转换为 TFRecord 格式（包含相机对齐、语言标注、元数据等）
- **`rosbag_reader.py`**: ROSbag 文件读取工具
- **`tf_reader.py`**: TF (Transform) 数据读取和处理工具，用于动态计算 TCP 位姿和相机外参
- **`urdf_utils.py`**: URDF 文件解析工具，用于提取机器人模型信息和相机外参（静态备用）
- **`drake_fk_utils.py`**: 使用 Drake 库进行正向运动学计算（备用方案）
- **`synchronization.py`**: 多传感器数据时间同步工具
- **`sidecar_utils.py`**: 辅助 JSON 文件（sidecar）处理工具
- **`writer.py`**: TFRecord 数据写入工具
- **`verify_openx_delivery.py`**: 转换结果验证脚本
- **`run.sh`**: 云端执行脚本（用于容器环境）
- **`run_conversion.sh`**: 本地转换执行脚本
- **`package_openx_delivery.sh`**: 数据集打包脚本

### `docs/` - 文档目录
包含项目相关的技术文档：
- **`FIELD_OVERVIEW.md`**: 数据集字段说明，包含 Observation/Action 字段表
- **`LEGACY_PIPELINE_LIMITATIONS.md`**: 旧版本管道的限制说明
- **`WORLD_VECTOR_ROTATION_DELTA_COMPUTATION.md`**: world_vector 和 rotation_delta 计算说明

### `env_setup/` - 环境配置
包含 Docker 容器环境设置脚本和文档：
- **`setup_container.sh`**: 一键安装 ROS1 + TensorFlow 依赖的脚本
- **`requirements.txt`**: Python 依赖包列表
- **`check_gpu.sh`**: GPU 检查脚本
- **`check_libcuda.sh`**: CUDA 库检查脚本
- **`ENVIRONMENT_SETUP.md`**: 环境设置详细文档

### `legacy_scripts/` - 旧版脚本
保留的旧版本转换脚本和文档（用于参考）：
- **`run.sh`**: 旧版运行脚本
- **`tfds_adapter.py`**: 旧版 TFDS 适配器
- **`writer.py`**: 旧版写入工具
- **`rlds_metadata.json`**: 示例元数据文件
- **`RUN_SH_ANALYSIS.md`**: 旧版脚本分析文档
- **`RUN_SH_INPUT_OUTPUT.md`**: 旧版脚本输入输出说明

### `rosbag/` - ROSbag 文件目录
用于存放待转换的 ROSbag 文件（`.bag` 格式）和相关的元数据文件（`.json` 格式）

### `output/` - 输出目录
转换后生成的 TFRecord 数据集文件会保存在此目录

### 根目录文件
- **`tfds_adapter_delivery_openx.py`**: TFDS 构建器，使转换后的数据可以通过 `tfds.load` 在 Open-X notebooks 中加载
- **`ARCHITECTURE.md`**: 项目架构说明文档
- **`CONVERSION_GUIDE_CN.md`**: 端到端工作流程指南（转换 → 验证 → TFDS）
- **`Dockerfile`**: Docker 镜像构建文件
- **`docker-compose.yaml`**: Docker Compose 配置文件，用于启动容器环境

## 快速开始

### Docker 环境

`docker-compose.yaml` 会将仓库根目录以及 `env_setup/` 映射到容器内 `/work` 和 `/work/env_setup`，在容器里可直接运行：
```bash
bash /work/env_setup/setup_container.sh
```
以一键安装 ROS1 + TensorFlow 依赖。

### 使用说明

详细的使用说明请参考 `CONVERSION_GUIDE_CN.md`。转换后的数据集可以在 Open-X notebooks 中使用 `tfds_adapter_delivery_openx.DeliveryOpenx` 进行可视化、推理和训练。
