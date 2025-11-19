# 旧版转换管道限制与差异说明

本文档对比旧版转换脚本（`legacy_scripts/writer.py` 和 `legacy_scripts/tfds_adapter.py`）与新版转换脚本（`tools/rosbag_to_openx.py` 和 `tfds_adapter_delivery_openx.py`）的功能和逻辑差异。

## 目录

1. [数据读取方式差异](#数据读取方式差异)
2. [数据格式差异](#数据格式差异)
3. [TCP 位姿计算差异](#tcp-位姿计算差异)
4. [动作字段差异](#动作字段差异)
5. [相机外参处理差异](#相机外参处理差异)
6. [TFDS Adapter 差异](#tfds-adapter-差异)
7. [时间对齐方式差异](#时间对齐方式差异)
8. [元数据处理差异](#元数据处理差异)
9. [错误处理差异](#错误处理差异)

---

## 数据读取方式差异

### 旧版（writer.py）

**方式**：多次遍历 ROSbag 文件
- 每次遍历只读取一个话题
- 需要 8-12 次遍历才能读取所有数据
- 每次遍历都需要重新打开和解析 bag 文件

**代码示例**：
```python
# 分别读取各个话题
jc = read_joint_cmd(bag, topic=args.joint_cmd_topic)
sdr = read_sensors_data_raw(bag, topic=args.sensors_data_raw_topic)

# 分别读取每个相机话题
for t in rgb_topics:
    data, ts, fmt = read_topic_series(bag, t)
    cam[(t, "rgb")] = (data, ts, fmt)

for t in depth_topics:
    data, ts, fmt = read_topic_series(bag, t)
    cam[(t, "depth")] = (data, ts, fmt)
```

**问题**：
- 效率低：需要多次遍历大文件
- I/O 开销大：重复读取和解析
- 时间成本高：对于 5GB+ 文件，每次遍历需要数分钟

### 新版（rosbag_to_openx.py）

**方式**：单次遍历读取所有话题
- 使用 `read_all_topics()` 函数一次性读取所有数据
- 只需 1 次遍历即可获取所有话题数据
- 在遍历过程中同时收集所有需要的数据

**代码示例**：
```python
# 单次遍历读取所有话题
all_data = read_all_topics(
    bag,
    camera_topics=camera_topic_list,
    joint_cmd_topic=args.joint_cmd_topic,
    sensors_data_raw_topic=args.sensors_data_raw_topic,
    camera_info_topics=_parse_topics(args.camera_info_topics),
)
```

**优势**：
- 效率高：只需一次遍历
- I/O 开销小：减少重复读取
- 时间成本低：大幅减少处理时间

---

## 数据格式差异

### 旧版（writer.py + tfds_adapter.py）

**图像格式**：
- 保存为压缩字节（JPEG/PNG 原始字节）
- TFDS feature 声明为 `tf.string`
- 需要手动解码才能使用

**字段结构**：
```python
# 旧版字段结构
observation = {
    "images": {
        "head": {"rgb": {"encoded": bytes, "format": str}, "depth": {...}},
        "left": {"rgb": {...}, "depth": {...}},
        "right": {"rgb": {...}, "depth": {...}},
    },
    "state": {
        "joint_q": [28 floats],
        "joint_v": [28 floats],
        "tau": [28 floats],
        "eef_pos": [12 floats],
        "eef_vel": [12 floats],
        "eef_effort": [12 floats],
    },
}
```

**问题**：
- 不符合 Open-X 规范：Open-X 要求使用 `tfds.features.Image`
- 无法自动推断 dtype/shape：需要手动处理
- 深度图位深信息丢失：16bit depth 被当作 8bit 处理

### 新版（rosbag_to_openx.py + tfds_adapter_delivery_openx.py）

**图像格式**：
- 使用 `tfds.features.Image` 自动解码
- 自动推断 dtype（uint8 for RGB, uint16 for depth）
- 自动推断 shape 和通道数

**字段结构**：
```python
# 新版字段结构（符合 Open-X 规范）
observation = {
    "image_primary": {
        "image": tfds.features.Image(...),  # 自动解码的数组
        "format": str,
        "camera": str,
        "topic": str,
        "stream_type": str,
        "bit_depth": int,
    },
    "image_aux_1": {...},  # 最多 8 个辅助流
    "state": {
        "joint_position": [28 floats],
        "joint_velocity": [28 floats],
        "joint_torque": [28 floats],
        "eef_position": [12 floats],
        "eef_velocity": [12 floats],
        "eef_effort": [12 floats],
        "tcp_position_left": [3 floats],      # 新增
        "tcp_position_right": [3 floats],     # 新增
        "tcp_orientation_left": [4 floats],  # 新增
        "tcp_orientation_right": [4 floats], # 新增
    },
    "natural_language_instruction": str,      # 新增
    "subtask_language_instruction": str,     # 新增
}
```

**优势**：
- 符合 Open-X 规范：可直接用于 Open-X 模型训练
- 自动解码：无需手动处理图像数据
- 保留元数据：相机信息、位深等完整保留

---

## TCP 位姿计算差异

### 旧版（writer.py）

**方式**：
- 可能没有 TCP 位姿计算
- 或仅使用 URDF + 正向运动学（如果实现）
- 静态计算，不随时间变化

**问题**：
- 缺少 TCP 位姿数据
- 无法计算 `world_vector` 和 `rotation_delta`
- 无法与 Open-X 动作格式对齐

### 新版（rosbag_to_openx.py）

**方式**：
- **优先使用 TF 数据**：动态计算 TCP 位姿（每个 step 更新）
- **自动检测 TCP frame**：支持 `_end_effector` 和 `_link` 变体
- **URDF 备用**：如果 TF 数据不可用，使用 URDF + 正向运动学

**实现**：
```python
# 读取 TF 数据
tf_buffer, tf_timestamps = read_tf_from_bag(bag, tf_topic=args.tf_topic)

# 自动检测 TCP frame
if not tf_buffer.has_frame(args.tcp_frame_left):
    # 尝试替代名称
    alternatives = [
        args.tcp_frame_left.replace("_end_effector", "_link"),
        "zarm_l7_link",
        ...
    ]

# 动态计算 TCP 位姿（每个 step）
tcp_pose_left = get_tcp_pose_from_tf(
    tf_buffer, args.base_frame, tcp_frame_left_actual, ts_ns
)
```

**优势**：
- 动态计算：反映实际机器人运动
- 自动检测：无需手动配置 frame 名称
- 容错性强：TF 不可用时自动回退到 URDF

---

## 动作字段差异

### 旧版（writer.py）

**动作字段**：
```python
action = {
    "joint_q": [28 floats],
    "joint_v": [28 floats],
    "tau": [28 floats],
    "eef_pos": [12 floats],
    "eef_vel": [12 floats],
}
```

**缺失字段**：
- ❌ `world_vector_left/right`：TCP 位置变化
- ❌ `rotation_delta_left/right`：TCP 姿态变化
- ❌ `gripper_closedness_action`：夹爪状态
- ❌ `terminate_episode`：episode 终止标志

**问题**：
- 无法与 Open-X 模型（RT-1, RT-1-X）直接兼容
- 缺少关键动作字段，训练脚本会报 `KeyError`

### 新版（rosbag_to_openx.py）

**动作字段**：
```python
action = {
    "agent": {
        "joint_position": [28 floats],
        "joint_velocity": [28 floats],
        "joint_torque": [28 floats],
        "eef_position": [12 floats],
        "eef_velocity": [12 floats],
        "world_vector_left": [3 floats],      # 新增
        "world_vector_right": [3 floats],     # 新增
        "rotation_delta_left": [3 floats],     # 新增
        "rotation_delta_right": [3 floats],   # 新增
    },
}
```

**计算方式**：
```python
# 计算 world_vector（TCP 位置变化）
world_vector_left = tcp_pos_left_current - tcp_pos_left_previous

# 计算 rotation_delta（TCP 姿态变化）
rotation_delta_left = compute_rotation_delta(
    tcp_quat_left_current, tcp_quat_left_previous
)
```

**优势**：
- 完全符合 Open-X 格式要求
- 可直接用于 RT-1/RT-1-X 训练
- 包含完整的动作信息

---

## 相机外参处理差异

### 旧版（writer.py）

**方式**：
- 仅从 URDF 提取静态外参
- 外参不随时间变化
- 可能没有外参数据

**问题**：
- 静态外参无法反映相机实际位置变化
- 如果 URDF 不准确，外参也不准确

### 新版（rosbag_to_openx.py）

**方式**：
- **优先使用 TF 数据**：动态计算相机外参（每个 step 更新）
- **URDF 备用**：如果 TF 数据不可用，使用 URDF 静态外参
- **自动查找 URDF**：支持在 `/cos/files` 中查找 URDF 文件

**实现**：
```python
# 动态计算相机外参（每个 step）
if use_tf:
    for camera_name, camera_frame in camera_link_hints.items():
        extrinsics = get_camera_extrinsics_from_tf(
            tf_buffer, args.base_frame, camera_frame, ts_ns
        )
        if extrinsics:
            camera_extrinsics_from_tf[camera_name] = extrinsics
```

**优势**：
- 动态外参：反映相机实际位置
- 容错性强：TF 不可用时自动回退
- 自动查找：简化 URDF 路径配置

---

## TFDS Adapter 差异

### 旧版（tfds_adapter.py）

**类名**：`Delivery`

**功能**：
- 简单的 TFRecord 解析
- 图像数据保持为压缩字节
- 字段结构不符合 Open-X 规范

**问题**：
- 图像需要手动解码
- 缺少 Open-X 必需字段
- 无法直接用于 Open-X 模型训练

### 新版（tfds_adapter_delivery_openx.py）

**类名**：`DeliveryOpenx`

**功能**：
- 符合 Open-X RLDS 规范
- 自动解码图像数据
- 完整的元数据支持

**关键特性**：
- **自动图像解码**：使用 `tfds.features.Image` 自动解码
- **位深检测**：自动检测 PNG 位深（8bit/16bit）
- **元数据完整**：包含相机信息、话题名称等
- **Open-X 兼容**：可直接用于 Open-X Notebooks

**代码示例**：
```python
# 新版自动解码图像
def _decode_image(self, encoded_data, format_str, stream_type):
    if format_str == "png" and stream_type == "depth":
        # 自动处理 16bit depth PNG
        image = tf.io.decode_png(encoded_data, dtype=tf.uint16)
    else:
        # 自动处理 8bit RGB JPEG
        image = tf.io.decode_jpeg(encoded_data)
    return image
```

---

## 时间对齐方式差异

### 旧版（writer.py）

**方式**：
- 对每个话题单独进行时间对齐
- 使用 `nearest_indices()` 函数逐个对齐
- 重复排序和搜索操作

**代码示例**：
```python
# 分别对齐每个话题
idx_map = {}
for (t, kind), (_, ts, _) in cam.items():
    idx_map[(t, kind)] = nearest_indices(ts, ts_main)

idx_joint_action = nearest_indices(jc["ts"], ts_main)
idx_joint_state = nearest_indices(sdr["ts"], ts_main)
```

**问题**：
- 效率低：重复排序操作
- 代码冗余：多次调用对齐函数

### 新版（rosbag_to_openx.py）

**方式**：
- 批量时间对齐：使用 `build_alignments_batch()` 一次性对齐所有话题
- 复用排序结果：只排序一次目标时间戳
- 批量计算索引

**代码示例**：
```python
# 批量对齐所有话题
src_ts_dict = {
    args.joint_cmd_topic: jc["ts"],
    args.sensors_data_raw_topic: sdr["ts"],
    "leju_claw_cmd": lc_ts,
    ...
}
batch_alignments = build_alignments_batch(src_ts_dict, ts_main)
```

**优势**：
- 效率高：减少重复排序
- 代码简洁：批量处理
- 性能提升：减少计算开销

---

## 元数据处理差异

### 旧版（writer.py + tfds_adapter.py）

**元数据**：
- 简单的 episode metadata
- 缺少相机外参信息
- 缺少语言指令信息

**结构**：
```python
episode_metadata = {
    "episode_id": str,
    "bag_path": str,
    "eef_type": str,
    "eef_dim": int,
    "timeline": str,
    "num_steps": int,
    "camera_info_json": str,  # 仅内参
    "sidecar_json": str,
}
```

**问题**：
- 缺少相机外参
- 缺少语言指令字段
- 元数据不完整

### 新版（rosbag_to_openx.py + tfds_adapter_delivery_openx.py）

**元数据**：
- 完整的 episode metadata
- 包含相机内参和外参
- 包含语言指令信息
- 包含处理日志

**结构**：
```python
episode_metadata = {
    "episode_id": str,
    "bag_path": str,
    "eef_type": str,
    "eef_dim": int,
    "timeline": str,
    "num_steps": int,
    "camera_intrinsics_json": str,      # 内参
    "camera_extrinsics_json": str,      # 外参（新增）
    "sidecar_json": str,
    "joint_names_json": str,            # 关节名称（新增）
    "processing_log": {...},            # 处理日志（新增）
}
```

**优势**：
- 元数据完整：包含所有必要信息
- 便于调试：处理日志记录转换过程
- 便于使用：下游工具可直接获取所需信息

---

## 错误处理差异

### 旧版（writer.py）

**错误处理**：
- 基本的异常处理
- 未索引 bag 文件会导致转换失败
- 需要手动处理常见问题

**问题**：
- 容错性差：遇到问题需要人工干预
- 错误信息不明确：难以定位问题

### 新版（rosbag_to_openx.py）

**错误处理**：
- **自动 reindex**：自动检测并处理未索引的 bag 文件
- **自动检测 TCP frame**：自动尝试替代 frame 名称
- **详细错误信息**：提供清晰的错误提示和调试信息
- **容错机制**：TF 不可用时自动回退到 URDF

**实现**：
```python
# 自动处理未索引 bag
try:
    bag = rosbag.Bag(str(bag_path), "r")
except Exception as e:
    if "unindexed" in str(e).lower():
        subprocess.run(["rosbag", "reindex", str(bag_path)], ...)
        bag = rosbag.Bag(str(bag_path), "r")

# 自动检测 TCP frame
if not tf_buffer.has_frame(args.tcp_frame_left):
    # 尝试替代名称
    alternatives = [...]
    for alt in alternatives:
        if tf_buffer.has_frame(alt):
            tcp_frame_left_actual = alt
            break
```

**优势**：
- 自动化处理：减少人工干预
- 容错性强：自动处理常见问题
- 易于调试：详细的错误信息和提示

---

## EEF 类型自动选择差异

### 旧版（writer.py）

**自动选择逻辑**：
- 在转换脚本中，会根据 `--eef` 参数（或自动检测）选择使用哪些 topic
- 同时读取两种类型的 eef topic，然后根据检测结果选择使用哪种

**实现方式**：
```python
# 1. 同时读取两种类型的 eef topic
lc_pos, lc_vel, lc_ts = read_leju_claw_cmd(bag)      # /leju_claw_command
ls_pos, ls_vel, ls_eff, ls_ts = read_leju_claw_state(bag)  # /leju_claw_state
dx_pos, dx_ts = read_dexhand_cmd(bag)                # /control_robot_hand_position
ds_pos, ds_vel, ds_eff, ds_ts = read_dexhand_state(bag)   # /dexhand/state

# 2. 自动检测或使用指定类型
eef_type = args.eef
if eef_type == "auto":
    claw_count = max(len(lc_ts), len(ls_ts))
    dex_count = max(len(dx_ts), len(ds_ts))
    eef_type = "leju_claw" if claw_count >= dex_count else "dexhand"

# 3. 根据 eef_type 选择使用哪些数据
if eef_type == "leju_claw":
    # 使用 leju_claw 的 topic 数据
    feat["action/eef/pos"] = _float_list(pos_2d + [0.0] * 10)  # 来自 lc_pos
    feat["state/eef/pos"] = _float_list(pos_2d + [0.0] * 10)   # 来自 ls_pos
else:  # dexhand
    # 使用 dexhand 的 topic 数据
    feat["action/eef/pos"] = _float_list(_row(dx_pos, idx_dx, i, 12))  # 来自 dx_pos
    feat["state/eef/pos"] = _float_list(_row(ds_pos, idx_ds, i, 12))    # 来自 ds_pos
```

**Topic 映射**：
- `leju_claw`: 
  - Command: `/leju_claw_command`
  - State: `/leju_claw_state`
- `dexhand`:
  - Command: `/control_robot_hand_position`
  - State: `/dexhand/state`

**问题**：
- 需要同时读取两种类型的 topic，即使最终只使用一种
- 自动检测基于数据量，可能不够准确

### 新版（rosbag_to_openx.py）

**自动选择逻辑**：
- 同样支持自动检测 eef 类型
- 在单次遍历中同时读取所有 eef topic，然后根据检测结果选择使用哪种

**实现方式**：
```python
# 1. 在单次遍历中读取所有 eef topic
all_data = read_all_topics(
    bag,
    ...
    leju_claw_cmd_topic="/leju_claw_command",
    leju_claw_state_topic="/leju_claw_state",
    dexhand_cmd_topic="/control_robot_hand_position",
    dexhand_state_topic="/dexhand/state",
)

# 2. 自动检测或使用指定类型（逻辑相同）
eef_type = args.eef
if eef_type == "auto":
    claw_count = max(len(lc_ts), len(ls_ts))
    dex_count = max(len(dx_ts), len(ds_ts))
    eef_type = "leju_claw" if claw_count >= dex_count else "dexhand"

# 3. 根据 eef_type 选择使用哪些数据（逻辑相同）
```

**优势**：
- 在单次遍历中完成所有 topic 读取，效率更高
- 自动检测逻辑相同，但读取效率提升

**注意**：
- `tfds_adapter.py` 和 `tfds_adapter_delivery_openx.py` 本身不进行 topic 选择
- 它们只是读取已经转换好的数据，topic 选择是在转换脚本（writer.py / rosbag_to_openx.py）中完成的

---

## 总结

### 主要差异对比表

| 功能 | 旧版 | 新版 | 影响 |
|------|------|------|------|
| **数据读取** | 多次遍历（8-12次） | 单次遍历 | 性能大幅提升 |
| **图像格式** | 压缩字节（需手动解码） | tfds.features.Image（自动解码） | 符合 Open-X 规范 |
| **TCP 位姿** | 无或静态计算 | 动态计算（TF 优先） | 支持 Open-X 动作格式 |
| **动作字段** | 缺少 world_vector/rotation_delta | 完整 Open-X 动作字段 | 可直接用于训练 |
| **相机外参** | 仅 URDF 静态外参 | TF 动态外参 + URDF 备用 | 更准确的外参数据 |
| **时间对齐** | 逐个对齐 | 批量对齐 | 性能提升 |
| **错误处理** | 基本处理 | 自动 reindex + 自动检测 | 容错性提升 |
| **元数据** | 简单元数据 | 完整元数据 + 处理日志 | 便于调试和使用 |

### 旧版无法继续使用的原因

1. **不符合 Open-X 规范**：图像格式、动作字段等不符合 Open-X 要求
2. **缺少关键字段**：缺少 TCP 位姿、world_vector、rotation_delta 等
3. **性能问题**：多次遍历导致转换速度慢
4. **容错性差**：无法自动处理常见问题（如未索引 bag）
5. **元数据不完整**：缺少相机外参、语言指令等重要信息

### 建议

- **使用新版脚本**：`tools/rosbag_to_openx.py` 和 `tfds_adapter_delivery_openx.py`
- **旧版仅作参考**：`legacy_scripts/` 目录下的文件仅用于参考，不建议继续使用

---

**最后更新**：2025-11-19
