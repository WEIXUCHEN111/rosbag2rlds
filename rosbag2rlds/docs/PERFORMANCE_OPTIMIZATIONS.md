# 性能优化改动说明

本文档记录为了提升转换性能所做的主要代码改动。

## 目录

1. [ROSbag 读取优化](#rosbag-读取优化)
2. [时间对齐优化](#时间对齐优化)
3. [数值计算优化](#数值计算优化)
4. [数据结构优化](#数据结构优化)
5. [TF 数据处理优化](#tf-数据处理优化)
6. [其他优化](#其他优化)

---

## ROSbag 读取优化

### 单次遍历读取所有话题

**改动位置**：`tools/rosbag_reader.py`

**改动内容**：
- 新增 `read_all_topics()` 函数，单次遍历读取所有需要的话题数据
- 替代了原来需要多次遍历 bag 文件的方式

**实现方式**：
- 在单次遍历中同时收集：
  - 相机图像流（RGB/Depth）
  - 关节控制命令（`/joint_cmd`）
  - 传感器数据（`/sensors_data_raw`）
  - 末端执行器状态和命令
  - 相机内参信息

**相关代码**：
```python
def read_all_topics(bag, camera_topics, joint_cmd_topic, ...):
    # 单次遍历收集所有数据
```

---

## 时间对齐优化

### 批量时间对齐

**改动位置**：`tools/synchronization.py`

**改动内容**：
- 新增 `build_alignments_batch()` 函数
- 一次性对齐多个话题到主时间线，避免重复排序操作

**实现方式**：
- 对目标时间戳只排序一次
- 批量计算所有源话题的对齐索引

**相关代码**：
```python
def build_alignments_batch(src_ts_dict, dst_ts, ...):
    # 批量对齐多个话题
```

---

## 数值计算优化

### 优化的四元数计算

**改动位置**：`tools/rosbag_to_openx.py`

**改动内容**：
- 新增 `compute_rotation_delta()` 函数
- 使用纯 NumPy 操作替代 `scipy.spatial.transform.Rotation`
- 避免对象创建开销，直接计算四元数乘法和欧拉角转换

**实现方式**：
- 直接使用 NumPy 数组进行四元数运算
- 使用数学公式直接计算欧拉角，避免 scipy 对象创建

**相关代码**：
```python
def compute_rotation_delta(quat_current, quat_previous):
    # 纯 NumPy 实现，避免 scipy 对象创建
```

---

## 数据结构优化

### NumPy 数组替代 Python 列表

**改动位置**：`tools/rosbag_to_openx.py`

**改动内容**：
- 优化 `_row()` 函数，直接返回 NumPy 数组
- 减少 Python 列表和 NumPy 数组之间的类型转换

**实现方式**：
- 使用 `np.zeros()` 和数组切片操作
- 直接返回 `np.float32` 类型的数组

**相关代码**：
```python
def _row(arr, idx, i_step, dim):
    # 返回 NumPy 数组，避免列表转换
    return np.zeros(dim, dtype=np.float32)
```

### 预分配字典

**改动位置**：`tools/rosbag_to_openx.py`

**改动内容**：
- 在创建 step 特征字典时，预先分配所有已知字段
- 减少字典动态扩容操作

**实现方式**：
- 在循环开始前就定义好字典结构
- 预先设置固定字段，避免后续动态添加

---

## TF 数据处理优化

### TF 缓冲区实现

**改动位置**：`tools/tf_reader.py`

**改动内容**：
- 新增 `TFBuffer` 类，用于缓存 TF 数据
- 实现 `read_tf_from_bag()` 函数，一次性读取所有 TF 数据到内存

**实现方式**：
- 使用字典结构存储 TF 数据：`{frame_id: {timestamp: transform}}`
- 支持 transform chain 遍历（递归查找）
- 实现循环检测，防止无限递归

**相关代码**：
```python
class TFBuffer:
    def get_transform(self, target_frame, source_frame, timestamp_ns, ...):
        # 支持 transform chain 遍历
```

### 自动 TCP Frame 检测

**改动位置**：`tools/rosbag_to_openx.py`

**改动内容**：
- 自动检测 TCP frame 名称变体（如 `_end_effector` vs `_link`）
- 如果默认名称不存在，尝试替代名称

**实现方式**：
- 检查 TF buffer 中是否存在指定的 frame
- 如果不存在，尝试常见的变体名称
- 使用检测到的实际 frame 名称进行后续计算

---

## 其他优化

### 自动 ROSbag Reindex

**改动位置**：`tools/rosbag_to_openx.py`

**改动内容**：
- 自动检测未索引的 bag 文件
- 自动执行 `rosbag reindex` 命令

**实现方式**：
- 捕获 `ROSBagUnindexedException` 异常
- 使用 `subprocess` 调用 `rosbag reindex`
- 设置超时保护（3600 秒）

**相关代码**：
```python
try:
    bag = rosbag.Bag(str(bag_path), "r")
except Exception as e:
    if "unindexed" in str(e).lower():
        subprocess.run(["rosbag", "reindex", str(bag_path)], ...)
```

### 话题名称自动适配

**改动位置**：`tools/rosbag_reader.py`

**改动内容**：
- 新增 `_adapt_topic_name()` 函数
- 自动适配话题名称变体（如 `compressed` vs `compressedDepth`）

**实现方式**：
- 检查话题是否存在
- 如果不存在，尝试常见的变体名称
- 在单次遍历中完成所有适配

### 缓存机制

**改动位置**：`tools/drake_fk_utils.py`

**改动内容**：
- 在 `DrakeFKCalculator` 类中缓存关节索引
- 避免重复计算关节索引和 TCP frame

**实现方式**：
- 使用实例变量缓存 `_left_arm_joint_indices` 和 `_right_arm_joint_indices`
- 只在第一次调用时计算，后续直接使用缓存

---

## 总结

以上改动主要集中在以下几个方面：

1. **减少 I/O 操作**：单次遍历读取所有数据，减少 bag 文件读取次数
2. **批量处理**：批量时间对齐，减少重复计算
3. **算法优化**：使用更高效的数值计算方法
4. **数据结构优化**：使用 NumPy 数组，减少类型转换
5. **缓存机制**：缓存重复计算的结果
6. **自动化处理**：自动处理常见问题（如未索引 bag、话题名称变体等）

这些改动旨在提升转换效率，减少处理时间。
