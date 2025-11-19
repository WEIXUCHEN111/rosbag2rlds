# ROSbag 到 Open-X RLDS 数据集转换指南

本指南详细介绍如何将 ROSbag 文件转换为符合 Open-X Embodiment 格式的 RLDS 数据集。

## 目录

1. [概述](#概述)
2. [环境准备](#环境准备)
3. [数据准备](#数据准备)
4. [转换步骤](#转换步骤)
5. [验证数据集](#验证数据集)
6. [TFDS 加载](#tfds-加载)
7. [参数说明](#参数说明)
8. [常见问题](#常见问题)

---

## 概述

### 转换流程

```
ROSbag (.bag) 
    ↓
rosbag_to_openx.py (转换脚本)
    ↓
TFRecord 文件 + 元数据
    ↓
verify_openx_delivery.py (验证)
    ↓
tfds_adapter_delivery_openx.py (TFDS 加载)
    ↓
Open-X Notebooks (训练/推理)
```

### 输出数据结构

转换后的数据集包含以下内容：

```
output/openx/<bag_name>/
├── delivery_openx-train.tfrecord-00000-of-00002
├── delivery_openx-train.tfrecord-00001-of-00002
├── rlds_metadata.json          # 数据集元数据
└── metadata/
    ├── camera_extrinsics.json   # 相机外参
    └── processing_log.json      # 处理日志
```

---

## 环境准备

### Docker 环境（推荐）

1. **启动容器**
   ```bash
   docker-compose up -d
   ```

2. **进入容器**
   ```bash
   docker-compose exec <service_name> bash
   ```

3. **安装依赖**
   ```bash
   bash /work/env_setup/setup_container.sh
   ```

### 本地环境

1. **安装 ROS Noetic**
   ```bash
   # 参考 ROS 官方文档
   ```

2. **安装 Python 依赖**
   ```bash
   pip install -r env_setup/requirements.txt
   ```

3. **配置环境变量（可选）**
   ```bash
   export TF_TOPIC="/tf"                    # TF 话题名称
   export BASE_FRAME="base_link"           # 基础坐标系
   export TCP_FRAME_LEFT="zarm_l7_link"     # 左臂 TCP frame
   export TCP_FRAME_RIGHT="zarm_r7_link"   # 右臂 TCP frame
   ```

---

## 数据准备

### 必需文件

1. **ROSbag 文件** (`.bag`)
   - 包含相机图像、关节状态、控制命令等话题

2. **Sidecar JSON 文件** (可选，但推荐)
   - 与 bag 文件同名，包含语言指令和标记点
   - 例如：`A02-A04-6-66-666-yangli08-leju_claw-20251113174401-v1.json`

3. **URDF 文件** (可选)
   - 机器人模型文件，用于提取相机外参和关节顺序
   - 如果未提供，将使用 TF 数据动态计算

### 文件组织

```
rosbag/
├── your_bag_file.bag
├── your_bag_file.json          # Sidecar 文件（可选）
└── biped_s49/
    └── urdf/
        └── biped_s49.urdf      # URDF 文件（可选）
```

---

## 转换步骤

### 基本转换命令

```bash
python3 tools/rosbag_to_openx.py \
    --bag rosbag/your_bag_file.bag \
    --output_root output/openx \
    --dataset_name delivery_openx \
    --split train
```

### 完整转换命令（推荐）

```bash
python3 tools/rosbag_to_openx.py \
    --bag rosbag/A02-A04-6-66-666-yangli08-leju_claw-20251113174401-v1.bag \
    --output_root output/openx \
    --urdf rosbag/biped_s49/urdf/biped_s49.urdf \
    --sidecar rosbag/A02-A04-6-66-666-yangli08-leju_claw-20251113174401-v1.json \
    --clip_to_marks \
    --main_rgb_topic /cam_h/color/image_raw/compressed \
    --rgb_topics /cam_h/color/image_raw/compressed,/cam_l/color/image_raw/compressed,/cam_r/color/image_raw/compressed \
    --depth_topics /cam_h/depth/image_raw/compressed,/cam_l/depth/image_rect_raw/compressed,/cam_r/depth/image_rect_raw/compressed \
    --camera_info_topics /cam_h/color/camera_info,/cam_l/color/camera_info,/cam_r/color/camera_info \
    --camera_link_hints head:camera_head_optical_link,left:camera_left_optical_link,right:camera_right_optical_link \
    --timeline camera \
    --dataset_name delivery_openx \
    --split train \
    --eef auto
```

### 批量转换

如果不指定 `--bag`，脚本会自动扫描 `--bag_dir` 目录下的所有 `.bag` 文件：

```bash
python3 tools/rosbag_to_openx.py \
    --bag_dir rosbag \
    --output_root output/openx \
    --dataset_name delivery_openx \
    --split train
```

### 转换过程说明

脚本会自动执行以下操作：

1. **读取 ROSbag**
   - 自动检测并处理未索引的 bag 文件（自动 reindex）
   - 读取所有指定的话题数据

2. **时间同步**
   - 使用主相机时间线对齐所有传感器数据
   - 确保多模态数据的时间一致性

3. **TCP 位姿计算**
   - 优先使用 TF 数据动态计算 TCP 位姿（相对于 `base_frame`）
   - 如果 TF 数据不可用，自动回退到 URDF + 正向运动学计算
   - 自动检测 TCP frame 名称（支持 `_end_effector` 和 `_link` 变体）

4. **相机外参计算**
   - 优先使用 TF 数据动态计算相机外参（每个 step 更新）
   - 如果 TF 数据不可用，使用 URDF 中的静态外参

5. **动作计算**
   - 计算 `world_vector`（TCP 位置变化）
   - 计算 `rotation_delta`（TCP 姿态变化）

6. **数据写入**
   - 生成 TFRecord 分片文件
   - 保存元数据和处理日志

---

## 验证数据集

转换完成后，使用验证脚本检查数据集质量：

```bash
python3 tools/verify_openx_delivery.py \
    --dataset_dir output/openx/your_bag_file \
    --sample_steps 64
```

### 验证内容

验证脚本会检查：

- ✅ **必需字段**：确保所有必需字段存在且非空
  - `observation/state/joint_*`
  - `action/agent/joint_*`
  - `observation/image_primary/encoded`

- ⚠️ **重要字段**：检查重要字段的完整性
  - TCP 位姿（`tcp_position_left/right`, `tcp_orientation_left/right`）
  - 末端执行器状态（`eef_*`）
  - 动作字段（`world_vector`, `rotation_delta`）

- 📊 **数据统计**：输出字段统计信息
  - 缺失字段计数
  - 空值字段计数
  - 全零字段检测（常见转换问题）

### 验证输出示例

```
✓ All required fields are present and non-empty
✓ All important fields are present and non-empty

📊 Field Statistics:
  observation/state/joint_position: 723 steps, shape (28,)
  action/agent/world_vector_left: 723 steps, shape (3,)
  ...
```

---

## TFDS 加载

### 在 Python 中加载数据集

```python
from tfds_adapter_delivery_openx import DeliveryOpenx

# 创建 TFDS builder
builder = DeliveryOpenx(source_dir="output/openx/your_bag_file")
builder.download_and_prepare()

# 加载数据集
ds = builder.as_dataset(split="train")

# 遍历数据
for episode in ds.take(1):
    for step in episode["steps"].as_numpy_iterator():
        image = step["observation"]["image_primary"]["image"]
        joint_pos = step["observation"]["state"]["joint_position"]
        action = step["action"]["agent"]["world_vector_left"]
        # ... 处理数据
```

### 在 Open-X Notebooks 中使用

转换后的数据集可以直接在 Open-X 官方 Notebooks 中使用：

1. **可视化数据集**
   ```python
   # 在 Open_X_Embodiment_Datasets.ipynb 中
   builder = DeliveryOpenx(source_dir="/path/to/output/openx/your_bag_file")
   ds = builder.as_dataset(split="train")
   # ... 可视化代码
   ```

2. **训练模型**
   ```python
   # 在 Minimal_Training_Example.ipynb 中
   # 替换 dataset_name 或直接使用 source_dir
   ```

---

## 参数说明

### 输入/输出参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--bag` | 单个 ROSbag 文件路径 | - |
| `--bag_dir` | ROSbag 文件目录（批量转换） | `rosbag` |
| `--output_root` | 输出根目录 | `output/openx` |
| `--dataset_name` | 数据集名称（用于 TFRecord） | `delivery_openx` |
| `--split` | TFDS split 名称 | `train` |

### 相机参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--main_rgb_topic` | 主相机 RGB 话题（用于时间线对齐） | `/cam_h/color/image_raw/compressed` |
| `--rgb_topics` | RGB 相机话题列表（逗号分隔） | `/cam_h/color/image_raw/compressed,...` |
| `--depth_topics` | 深度相机话题列表（逗号分隔） | `/cam_h/depth/image_raw/compressed,...` |
| `--camera_info_topics` | 相机内参话题列表 | `/cam_h/color/camera_info,...` |
| `--camera_link_hints` | 相机 frame 映射（URDF 外参） | `head:camera_head_optical_link,...` |
| `--max_aux_streams` | 最大辅助图像流数量 | `8` |

### 机器人参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--joint_cmd_topic` | 关节控制命令话题 | `/joint_cmd` |
| `--sensors_data_raw_topic` | 传感器数据话题 | `/sensors_data_raw` |
| `--eef` | 末端执行器类型 | `auto` (自动检测) |
| `--urdf` | URDF 文件路径（可选） | - |

### TF 相关参数

| 参数 | 说明 | 默认值 | 环境变量 |
|------|------|--------|----------|
| `--tf_topic` | TF 话题名称 | `/tf` | `TF_TOPIC` |
| `--base_frame` | 基础坐标系 | `base_link` | `BASE_FRAME` |
| `--tcp_frame_left` | 左臂 TCP frame | `zarm_l7_end_effector` | `TCP_FRAME_LEFT` |
| `--tcp_frame_right` | 右臂 TCP frame | `zarm_r7_end_effector` | `TCP_FRAME_RIGHT` |

**注意**：脚本会自动检测 TCP frame 名称，如果默认名称不存在，会尝试：
- `_end_effector` → `_link`
- `end_effector` → `link`
- 其他常见变体

### 数据处理参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--sidecar` | Sidecar JSON 文件路径（可选） | 自动查找同名 `.json` 文件 |
| `--clip_to_marks` | 根据 sidecar marks 裁剪 episode | `False` |
| `--timeline` | 时间线选择 | `camera` |
| `--shard_bytes` | 每个分片的最大字节数 | `256MB` |
| `--compress` | 压缩方式 | `none` |
| `--min_shards` | 最小分片数 | `1` |
| `--max_shards` | 最大分片数 | `100` |

---

## 常见问题

### 1. ROSbag 未索引错误

**错误信息**：
```
ROSBagUnindexedException: Unindexed bag
```

**解决方案**：
脚本会自动检测并执行 `rosbag reindex`，无需手动处理。

### 2. TCP 位姿全为零

**问题**：验证时发现 `tcp_position_left/right` 全为零

**可能原因**：
- TF 数据中找不到指定的 TCP frame
- `base_frame` 设置错误

**解决方案**：
1. 检查 TF 数据中可用的 frame：
   ```bash
   # 脚本会自动打印所有可用 frame
   ```
2. 设置正确的 TCP frame 名称：
   ```bash
   export TCP_FRAME_LEFT="zarm_l7_link"
   export TCP_FRAME_RIGHT="zarm_r7_link"
   ```
3. 或通过命令行参数指定：
   ```bash
   --tcp_frame_left zarm_l7_link --tcp_frame_right zarm_r7_link
   ```

### 3. 相机外参缺失

**问题**：`camera_extrinsics_json` 为空

**可能原因**：
- TF 数据中找不到相机 frame
- URDF 中未定义相机外参

**解决方案**：
1. 检查 `--camera_link_hints` 参数是否正确
2. 确认 TF 数据中包含相机 frame
3. 提供 URDF 文件作为备用方案

### 4. 时间同步问题

**问题**：某些 step 的传感器数据缺失

**可能原因**：
- 传感器数据频率不一致
- 时间戳对齐失败

**解决方案**：
- 脚本会自动处理时间对齐，缺失的数据会被跳过
- 检查 `processing_log.json` 查看跳过的帧数

### 5. 内存不足

**问题**：处理大 bag 文件时内存溢出

**解决方案**：
- 使用 `--clip_to_marks` 裁剪 episode 范围
- 减小 `--shard_bytes` 参数值
- 增加系统内存或使用更大的机器

### 6. JSON 序列化错误

**错误信息**：
```
TypeError: Object of type float32 is not JSON serializable
```

**解决方案**：
此问题已在最新版本中修复，确保使用最新代码。

---

## 高级用法

### 自定义相机配置

如果使用非标准相机话题名称：

```bash
python3 tools/rosbag_to_openx.py \
    --bag your_bag.bag \
    --main_rgb_topic /custom/camera/rgb \
    --rgb_topics /custom/camera/rgb,/custom/camera/rgb2 \
    --camera_info_topics /custom/camera/info,/custom/camera/info2
```

### 使用环境变量配置

```bash
export TF_TOPIC="/tf_static"
export BASE_FRAME="world"
export TCP_FRAME_LEFT="left_arm_end_effector"
export TCP_FRAME_RIGHT="right_arm_end_effector"

python3 tools/rosbag_to_openx.py --bag your_bag.bag
```

### 只使用 URDF（不使用 TF）

如果 TF 数据不可用，可以只使用 URDF：

```bash
python3 tools/rosbag_to_openx.py \
    --bag your_bag.bag \
    --urdf path/to/robot.urdf \
    --camera_link_hints head:camera_head,left:camera_left,right:camera_right
```

**注意**：使用 URDF 时，相机外参和 TCP 位姿将是静态的（不会随时间变化）。

---

## 输出文件说明

### `rlds_metadata.json`

包含数据集的元数据信息：
- Episode 列表
- Split 信息
- 处理参数
- 统计信息（steps 数、时长等）

### `metadata/camera_extrinsics.json`

相机外参信息（优先使用 TF 数据，否则使用 URDF）：
- 每个相机的变换矩阵
- 相对于 `base_frame` 的位置和姿态

### `metadata/processing_log.json`

处理日志：
- 命令行参数
- Git 版本信息
- 统计信息（跳过的帧数、对齐错误等）
- 质量检查结果

---

## 性能优化建议

1. **使用 SSD 存储**：ROSbag 读取是 I/O 密集型操作
2. **批量处理**：使用 `--bag_dir` 批量转换多个文件
3. **裁剪数据**：使用 `--clip_to_marks` 只转换需要的部分
4. **调整分片大小**：根据数据大小调整 `--shard_bytes`

---

## 参考文档

- [字段说明](docs/FIELD_OVERVIEW.md)
- [架构文档](ARCHITECTURE.md)
- [world_vector 计算说明](docs/WORLD_VECTOR_ROTATION_DELTA_COMPUTATION.md)

---

## 技术支持

如遇到问题，请检查：
1. `processing_log.json` 中的错误信息
2. 验证脚本的输出
3. ROSbag 文件是否完整

