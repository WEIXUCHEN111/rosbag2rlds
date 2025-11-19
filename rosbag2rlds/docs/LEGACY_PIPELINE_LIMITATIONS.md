# 旧版转换 / 加载脚本失效原因说明

> 适用范围：`leju/legacy_scripts` 目录下的 `writer.py`（最早的 rosbag→Open-X 转换器）和 `tfds_adapter.py`（最早的 TFDS builder）。  
> 当前推荐的脚本是 `leju/tools/rosbag_to_openx.py` 与 `leju/tfds_adapter_delivery_openx.py`；本文档对比了两代方案，并总结旧版无法继续使用的主要原因。

## 1. 图像处理链路与 Open-X 规范不兼容

| 问题 | legacy 行为 | 影响 |
| --- | --- | --- |
| **仅保存压缩字节** | `tfds_adapter.py` 的 `observation/images/*/rgb|depth/encoded` 字段直接透传 JPEG/PNG 字节，TFDS feature 声明为 `tf.string`。 | - TFDS 使用者必须手动解码，不符合 Open-X 官方范式（应使用 `tfds.features.Image`，返回已解码的 ndarray）。<br>- 无法在 TFDS schema 中声明 dtype/shape，导致后续 Open-X 模型或可视化工具无法推断通道顺序、位深。 |
| **深度图被当作 8bit RGB** | 旧转换脚本没有解析 PNG IHDR 位深，也不保存 depth/rgb 标记。 | - 16bit depth PNG 被错误地当成 8bit 图像使用，数值范围被截断。<br>- RT-1-X 之类需要真实深度的模型无法直接利用该数据。 |
| **无摄像头元数据** | legacy 只保存 topic/format 到 JSON，不写入 TFDS metadata。 | - Notebook/下游工具无法知道某一帧来自哪个相机（head/left/right）、是 RGB 还是 depth。<br>- 需要手动比对 topic 名称，成本高且易错。 |

## 2. Action/State 维度与字段缺失

| 问题 | legacy 行为 | 影响 |
| --- | --- | --- |
| **缺少 Open-X 动作字段** | 旧版只保存 `joint_q/v/tau`、`eef_pos/vel`，完全没有 `action/world_vector*` / `rotation_delta*`。 | - 无法与 RT-1/RT-1-X 的 action space 对齐，直接导致训练脚本报 `KeyError`。<br>- 也不计算 `gripper_closedness_action`、`terminate_episode`，Open-X 导入脚本无法运行。 |
| **未包含 TCP Pose** | `observation/state/*` 只有关节/手爪信息。 | - `world_vector`、`rotation_delta` 无从计算。<br>- 坐标系对齐、可视化都缺关键数据。 |
| **语言指令、sidecar 数据缺失** | legacy 版本没有写入 `natural_language_instruction`、`subtask_language_instruction`、sidecar 标注。 | - 无法复现官方示例中的多模态字段。<br>- 依赖语言提示的评测/训练脚本直接失败。 |

## 3. 元数据/分片管理脆弱

| 问题 | legacy 行为 | 影响 |
| --- | --- | --- |
| **硬编码相机结构** | `images = {head/left/right}->{rgb, depth}`，无法扩展。 | - 新数据集增加额外相机或辅助深度流时，builder 立即报错。 |
| **路径解析不可靠** | `tfds_adapter.py` 只尝试 `meta["shards"]` 的绝对路径，再 fallback 到同名文件，不支持 `output/<episode>/delivery_openx-train.tfrecord-*` 的新目录层级。 | - 迁移到新输出结构后无法找到 TFRecord，`download_and_prepare()` 直接抛异常。 |
| **缺少 `rlds_metadata.json` 补充信息** | Legacy writer 不写 `joint_names`、`camera_intrinsics/extrinsics` 等字段。 | - TFDS `info.metadata` 中为空，Notebook/调试脚本无法读取传感器参数。 |

## 4. 维护成本与现代依赖不匹配

- **转换代码散落在 `legacy_scripts/writer.py`**：复用 `rosbag_to_openx.py` 的任何改动（例如 TCP FK、efd 类型识别、剪辑策略）都需要重复修补，非常容易漏改。
- **TFDS builder 无法支持 `tfds.features.Image`**：旧版 schema 固定输出 `encoded` 字段，缺少 `bit_depth`、`camera/topic` 等信息，导致 `Open_X_Embodiment_Datasets.ipynb` 一类的 notebook 必须自己解析字节流，已经与 Open-X 官方推荐用法完全脱节。

## 5. 结论与建议

- **不要再使用 `legacy_scripts`** 下的转换/加载脚本，它们既无法表达完整的数据，又会在现代 TFDS/TensorFlow 上频繁报错（字段缺失、dtype 不匹配等）。
- **统一使用**：
  - `leju/tools/rosbag_to_openx.py`：负责 rosbag→Open-X RLDS，同时生成 `rlds_metadata.json`、TCP Pose、语言指令等。
  - `leju/tfds_adapter_delivery_openx.py`：负责 TFDS builder，支持自动推断主/辅相机，图像按 `tfds.features.Image` 输出并记录真实位深，字段对齐 Open-X 官方 schema。
- **历史文件仅供参考**：如果需要阅读旧格式，可把 legacy 脚本当作文档示例，但不要在新数据或新环境上执行。

将此文档与 `FIELD_OVERVIEW.md`、`WORLD_VECTOR_ROTATION_DELTA_COMPUTATION.md` 搭配使用，可快速理解新版管线的字段设计与生成逻辑。***
