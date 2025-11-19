# run.sh 脚本分析

**文件路径：** `leju/legacy_scripts/run.sh`  
**脚本类型：** Bash 自动化转换脚本  
**用途：** 在 CoScene 平台上自动化执行 ROSbag → RLDS 转换流程

---

## 📋 脚本概述

这是一个完整的自动化转换流水线脚本，用于：
1. 从 CoScene 平台获取记录数据
2. 执行 ROSbag 到 RLDS 格式转换
3. 处理转换结果并上传到平台
4. 管理标签和状态

---

## 🔄 主要流程

### Step 0: 检查是否已转换

**功能：** 检查当前记录是否已有 `rlds_success` 标签

```bash
HAS_RLDS_SUCCESS=$(cocli record describe "$COS_RECORDID" -o json | jq -r '.labels[]?.display_name' | grep -w rlds_success || true)
```

**逻辑：**
- 如果已存在 `rlds_success` 标签 → 跳过转换，直接执行 Step 5（复制文件）
- 如果不存在 → 继续执行完整流程

**目的：** 避免重复转换，节省时间

---

### Step 1: 获取 Metadata 数据

**功能：** 从 CoScene API 下载记录的 metadata.json

**API 调用：**
```bash
curl --location --request GET \
  "https://openapi.coscene.cn/dataplatform/v1alpha1/projects/$COS_PROJECTID/records/$COS_RECORDID" \
  --header "Authorization: Basic ${basicAuth}" \
  | jq 'if .customFieldValues == null then {} else .customFieldValues | map({(.property.name): .text.value}) | add end' \
  > "$COS_FILE_VOLUME/metadata.json"
```

**处理：**
- 从 API 响应中提取 `customFieldValues` 字段
- 转换为扁平化的 JSON 对象
- 保存到 `$COS_FILE_VOLUME/metadata.json`
- 如果失败，创建空的 `{}` JSON 文件

**关键点：**
- ✅ **会下载 JSON 文件**（从 CoScene API）
- 使用 `curl` 和 `jq` 进行 API 调用和数据提取

---

### Step 2: ROSbag 转换处理

**功能：** 执行 ROSbag → RLDS 转换

**关键步骤：**

1. **查找 rosbag 文件**
   ```bash
   ROSBAG_FILES=$(find "${COS_FILE_VOLUME}" -name "*.bag")
   ROSBAG_FILE=$(echo "${ROSBAG_FILES}" | head -n1)  # 只处理第一个
   ```

2. **构建转换命令**
   ```bash
   ARGS=(
     "python3" "rlds/writer.py"  # 使用旧脚本
     "--bag" "$ROSBAG_FILE"
     "--out" "$OUTPUT_DIR"
   )
   ```

3. **添加 metadata.json 作为 sidecar**
   ```bash
   if [[ -f "$COS_FILE_VOLUME/metadata.json" ]]; then
     ARGS+=("--meta" "$COS_FILE_VOLUME/metadata.json")
     ARGS+=("--clip-to-marks")  # 自动启用裁剪
   fi
   ```

4. **执行转换**
   ```bash
   timeout 36000 "${ARGS[@]}"  # 10小时超时
   ```

**关键点：**
- 使用旧脚本 `rlds/writer.py`（不是新的 `rosbag_to_openx.py`）
- 如果存在 `metadata.json`，**自动启用 `--clip-to-marks`**
- 支持可选参数：`--timeline`、`--eef`、`--compress`

---

### Step 2.5: 转换为标准 TFDS 格式

**功能：** 将原始 TFRecord 转换为 TFDS 标准格式

```bash
python3 scripts/prepare_tfds.py \
  --source_dir "$OUTPUT_DIR" \
  --data_dir "$TFDS_OUTPUT_DIR" \
  --dataset_name "${dataset_name:-delivery}"
```

**处理：**
- 如果转换成功 → 使用 TFDS 输出作为最终输出
- 如果转换失败 → 使用原始 TFRecord 格式

---

### Step 3: 处理转换结果

**功能：** 根据配置将转换结果保存或上传

**三种模式：**

#### 模式 1: 上传到指定项目的新记录
```bash
if [[ -n "${TARGET_PROJECT_SLUG:-}" ]]; then
  NEW_RECORD_NAME=$(cocli record create -p "${TARGET_PROJECT_SLUG}" ...)
  cocli record upload -R "$NEW_RECORD_NAME" ${FINAL_OUTPUT_DIR} -p "$TARGET_PROJECT_SLUG"
fi
```

#### 模式 2: 在当前项目创建新记录
```bash
elif [[ "${CREATE_NEW_RECORD:-false}" == "true" ]]; then
  NEW_RECORD_NAME=$(cocli record create --title ...)
  cocli record upload -R "$NEW_RECORD_NAME" ${FINAL_OUTPUT_DIR}
fi
```

#### 模式 3: 保存到当前记录的 export/rlds 目录（默认）
```bash
else
  # 层级结构：rlds/$SCENE_CODE/$SUB_SCENE_CODE/$THIRD_LEVEL/$BAG_BASENAME
  # 或单级结构：rlds/
  TARGET_DIR="$COS_FILE_VOLUME/export/rlds/..."
  mv ${FINAL_OUTPUT_DIR}/* "$TARGET_DIR/"
fi
```

**目录结构逻辑：**
- 从 `metadata.json` 提取：`scene_code`、`sub_scene_code`、`task_group_code`/`task_code`
- 如果字段完整 → 创建三级目录结构
- 如果字段不完整 → 使用单级目录

---

### Step 4: 打标签

**功能：** 为当前记录添加 `rlds_success` 标签

```bash
cocli record update "$COS_RECORDID" --append-labels rlds_success
```

**目的：** 标记转换成功，下次运行时跳过转换

---

### Step 5: 复制到指定记录

**功能：** 将转换结果复制到另一个记录

```bash
cp -r "$COS_FILE_VOLUME/export/rlds" "$COS_FILE_VOLUME/rlds_output"
cocli record file copy "$COS_RECORDID" "$recordName" --files "rlds_output/" -f
```

**目的：** 将结果分享到其他记录

---

## 🔑 关键特性

### 1. 错误处理

**Cleanup 机制：**
```bash
cleanup() {
  local status=$?
  if [[ "${status}" -ne 0 ]]; then
    cocli record update "$COS_RECORDID" --append-labels r25:failed
  fi
  rm -rf "$OUTPUT_DIR"
}
trap cleanup EXIT
```

- 脚本异常退出时自动打 `r25:failed` 标签
- 自动清理临时目录

### 2. 成功标签管理

**默认标签：**
```bash
SUCCESS_LABELS="r25:success"
```

**可扩展：**
- 通过环境变量 `SUCCESS_ADDITIONAL_LABELS` 添加额外标签
- 支持逗号分隔的多个标签

### 3. 自动启用 clip-to-marks

**逻辑：**
```bash
if [[ -f "$COS_FILE_VOLUME/metadata.json" ]]; then
  ARGS+=("--meta" "$COS_FILE_VOLUME/metadata.json")
  ARGS+=("--clip-to-marks")  # 自动启用
fi
```

**行为：** 如果存在 `metadata.json`，**自动添加 `--clip-to-marks` 参数**

---

## 📊 环境变量依赖

| 变量名 | 用途 | 必需 |
|--------|------|------|
| `COS_RECORDID` | 当前记录ID | ✅ |
| `COS_PROJECTID` | 项目ID | ✅ |
| `COS_FILE_VOLUME` | 文件存储路径 | ✅ |
| `basicAuth` | API 认证 | ✅ |
| `recordName` | 目标记录ID（Step 5） | ⚠️ |
| `timeline` | 时间线类型 | ❌ |
| `eef_type` | 末端执行器类型 | ❌ |
| `compress` | 压缩选项 | ❌ |
| `dataset_name` | 数据集名称 | ❌ |
| `TARGET_PROJECT_SLUG` | 目标项目（模式1） | ❌ |
| `CREATE_NEW_RECORD` | 是否创建新记录（模式2） | ❌ |
| `customer` | 客户标签 | ❌ |
| `SUCCESS_ADDITIONAL_LABELS` | 额外成功标签 | ❌ |

---

## 🔄 与当前实现的对比

### 使用的脚本

| 功能 | 旧脚本 (run.sh) | 当前实现 |
|------|----------------|---------|
| 转换脚本 | `rlds/writer.py` | `rosbag_to_openx.py` |
| 参数名 | `--clip-to-marks` | `--clip_to_marks` |
| TFDS 转换 | `scripts/prepare_tfds.py` | 内置 TFDS 格式 |

### 关键差异

1. **脚本路径：**
   - 旧：`rlds/writer.py`
   - 新：`tools/rosbag_to_openx.py`

2. **参数格式：**
   - 旧：`--clip-to-marks`（连字符）
   - 新：`--clip_to_marks`（下划线）

3. **TFDS 处理：**
   - 旧：需要额外的 `prepare_tfds.py` 步骤
   - 新：直接输出 TFDS 兼容格式

---

## ⚠️ 注意事项

### 1. 自动启用 clip-to-marks

**行为：** 如果存在 `metadata.json`，脚本会**自动添加 `--clip-to-marks` 参数**

**影响：**
- 转换结果只包含 marks 覆盖的时间范围
- 如果 marks 不完整，可能丢失数据

### 2. 只处理第一个 bag 文件

```bash
ROSBAG_FILE=$(echo "${ROSBAG_FILES}" | head -n1)
```

**限制：** 如果目录中有多个 bag 文件，只处理第一个

### 3. 超时设置

```bash
timeout 36000 "${ARGS[@]}"  # 10小时
```

**限制：** 转换超时时间为 10 小时

### 4. 依赖 CoScene 平台

**必需工具：**
- `cocli` - CoScene CLI 工具
- `curl` - HTTP 客户端
- `jq` - JSON 处理工具

---

## 💡 迁移建议

如果要迁移到新的 `rosbag_to_openx.py`，需要修改：

1. **脚本路径：**
   ```bash
   # 旧
   "python3" "rlds/writer.py"
   
   # 新
   "python3" "tools/rosbag_to_openx.py"
   ```

2. **参数名：**
   ```bash
   # 旧
   ARGS+=("--clip-to-marks")
   
   # 新
   ARGS+=("--clip_to_marks")
   ```

3. **参数调整：**
   ```bash
   # 新脚本需要更多参数
   ARGS+=("--output_root" "$OUTPUT_DIR")
   ARGS+=("--main_rgb_topic" "/cam_h/color/image_raw/compressed")
   ARGS+=("--rgb_topics" "...")
   ARGS+=("--depth_topics" "...")
   ARGS+=("--camera_info_topics" "...")
   ARGS+=("--urdf" "$URDF_PATH")  # 如果可用
   ```

4. **移除 Step 2.5：**
   - 新脚本直接输出 TFDS 格式，不需要 `prepare_tfds.py`

---

## 📝 总结

### 脚本功能

1. ✅ **自动下载 metadata.json**（从 CoScene API）
2. ✅ **自动启用 clip-to-marks**（如果存在 metadata.json）
3. ✅ **执行 ROSbag 转换**（使用旧脚本）
4. ✅ **转换为 TFDS 格式**（额外步骤）
5. ✅ **处理结果**（保存或上传）
6. ✅ **标签管理**（成功/失败标签）
7. ✅ **错误处理**（自动清理和标签）

### 关键发现

- **会下载 JSON 文件**：从 CoScene API 下载 `metadata.json`
- **自动启用 clip-to-marks**：如果存在 `metadata.json`
- **使用旧脚本**：`rlds/writer.py`（不是新的 `rosbag_to_openx.py`）
- **需要额外步骤**：`prepare_tfds.py` 转换

---

**最后更新：** 2025-11-18

