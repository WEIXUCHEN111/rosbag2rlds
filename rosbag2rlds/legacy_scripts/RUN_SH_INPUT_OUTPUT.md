# run.sh 输入输出与环境变量说明

**文件路径：** `leju/legacy_scripts/run.sh`  
**最后更新：** 2025-11-18

---

## 📥 输入信息

### 1. 必需环境变量

| 环境变量 | 用途 | 示例值 |
|---------|------|--------|
| `COS_RECORDID` | 当前 CoScene 记录ID | `r25:abc123` |
| `COS_PROJECTID` | CoScene 项目ID | `p25:project_xyz` |
| `COS_FILE_VOLUME` | 文件存储路径（容器内） | `/work` 或 `/data` |
| `basicAuth` | CoScene API 认证信息（Base64） | `dXNlcm5hbWU6cGFzc3dvcmQ=` |
| `recordName` | 目标记录ID（Step 5 复制目标） | `r25:target_record` |

### 2. 可选环境变量

| 环境变量 | 用途 | 默认值 | 示例值 |
|---------|------|--------|--------|
| `customer` | 客户标签（可选） | 无 | `client:company_a` |
| `timeline` | 时间线类型 | 无 | `camera` 或 `joint` |
| `eef_type` | 末端执行器类型 | 无 | `auto`、`leju_claw`、`dexhand` |
| `compress` | 压缩选项 | 无 | `none` 或 `gzip` |
| `dataset_name` | 数据集名称 | `delivery` | `delivery_openx` |
| `TARGET_PROJECT_SLUG` | 目标项目 SLUG（模式1） | 无 | `target-project` |
| `CREATE_NEW_RECORD` | 是否创建新记录（模式2） | `false` | `true` |
| `SUCCESS_ADDITIONAL_LABELS` | 额外成功标签（逗号分隔） | 无 | `label1,label2,label3` |

### 3. 输入文件

| 文件路径 | 来源 | 说明 |
|---------|------|------|
| `$COS_FILE_VOLUME/*.bag` | 容器内文件系统 | ROSbag 文件（至少一个） |
| `$COS_FILE_VOLUME/metadata.json` | CoScene API 下载 | 记录的元数据（Step 1 下载） |
| `$COS_FILE_VOLUME/<bag_name>.json` | 本地文件系统 | Sidecar JSON（如果 metadata.json 不存在） |

---

## 📤 输出信息

### 1. 输出文件

#### 转换结果文件

| 文件/目录 | 路径 | 说明 |
|----------|------|------|
| **TFRecord 文件** | `$OUTPUT_DIR/*.tfrecord*` | 转换后的 TFRecord 数据文件 |
| **TFDS 格式文件** | `$TFDS_OUTPUT_DIR/*` | 标准 TFDS 格式文件（Step 2.5） |
| **元数据文件** | `$OUTPUT_DIR/rlds_metadata.json` | 数据集元数据 |
| **最终输出** | `$COS_FILE_VOLUME/export/rlds/...` | 根据模式保存到不同位置 |

#### 目录结构（模式3：保存到当前记录）

**层级结构（如果 metadata.json 字段完整）：**
```
export/rlds/
  └── {scene_code}/
      └── {sub_scene_code}/
          └── {task_group_code|task_code}/
              └── {bag_basename}/
                  ├── *.tfrecord*
                  ├── rlds_metadata.json
                  └── ...
```

**单级结构（如果 metadata.json 字段不完整）：**
```
export/rlds/
  ├── *.tfrecord*
  ├── rlds_metadata.json
  └── ...
```

### 2. 标签输出

| 标签 | 触发条件 | 说明 |
|------|---------|------|
| `rlds_success` | 转换成功（Step 4） | 标记记录已成功转换 |
| `r25:success` | 转换成功（模式1/2） | 默认成功标签 |
| `r25:failed` | 脚本异常退出 | 失败标签（cleanup 函数） |
| `$customer` | 如果设置了 customer 变量 | 客户标签（Step 0 快速路径） |
| `$SUCCESS_ADDITIONAL_LABELS` | 如果设置了额外标签 | 自定义成功标签 |

### 3. 控制台输出

#### Step 0: 检查是否已转换
```
========== Step 0: 获取 记录 数据 ==========
当前记录ID: $COS_RECORDID
项目ID: $COS_PROJECTID
目标记录ID: $recordName
✅ 当前记录已存在 rlds_success 标签，跳过 Step1~Step4
```

#### Step 1: 获取 Metadata
```
========== Step 1: 获取 Metadata 数据 ==========
正在获取记录$COS_RECORDID的 metadata 数据...
✅ Metadata 数据已成功保存到: $COS_FILE_VOLUME/metadata.json
📊 Metadata 内容: {...}
```

#### Step 2: ROSbag 转换
```
========== Step 2: ROSbag 转换处理 ==========
转换脚本: rlds/writer.py
✅ 找到 rosbag 文件: $ROSBAG_FILE
📊 发现 $ROSBAG_COUNT 个 rosbag 文件
✅ 使用 metadata.json 作为 sidecar metadata
✅ 启用 --clip-to-marks 参数
📝 执行命令: python3 rlds/writer.py ...
✅ ROSbag 转换成功完成！
⏱️  转换耗时: ${DURATION} 秒
📊 输出文件大小: $OUTPUT_SIZE
📊 输出文件数量: $OUTPUT_FILES 个
```

#### Step 2.5: TFDS 转换
```
========== Step 2.5: 转换为标准 TFDS 格式 ==========
✅ TFDS 格式转换成功完成！
⏱️  转换耗时: ${PREPARE_DURATION} 秒
📊 TFDS 输出大小: $TFDS_SIZE
📊 TFDS 文件数量: $TFDS_FILES 个
```

#### Step 3: 处理转换结果
```
========== Step 3: 处理转换结果 ==========
📋 从 metadata.json 提取目录结构信息...
  第一级目录 (scene_code): ${SCENE_CODE}
  第二级目录 (sub_scene_code): ${SUB_SCENE_CODE}
  第三级目录 (task_group_code/task_code): ${THIRD_LEVEL}
✅ 成功移动文件到 $TARGET_DIR
```

#### Step 4: 打标签
```
========== Step 4: 打标签 ==========
为当前记录 $COS_RECORDID 添加标签 rlds_success ...
✅ 已成功添加标签 rlds_success
```

#### Step 5: 复制到指定记录
```
========== Step 5: 复制到指定记录 ==========
目标记录ID: $recordName
✅ 已上传文件到 $recordName
✅ 已成功添加标签 customer（如果设置了 customer）
```

---

## 🔄 环境变量详细说明

### 必需环境变量

#### `COS_RECORDID`
- **用途：** 当前 CoScene 记录ID
- **使用位置：** 所有步骤
- **示例：** `r25:abc123def456`
- **必需：** ✅ 是

#### `COS_PROJECTID`
- **用途：** CoScene 项目ID
- **使用位置：** Step 1（API 调用）
- **示例：** `p25:project_xyz`
- **必需：** ✅ 是

#### `COS_FILE_VOLUME`
- **用途：** 文件存储路径（容器内工作目录）
- **使用位置：** 所有文件操作
- **示例：** `/work`、`/data`
- **必需：** ✅ 是

#### `basicAuth`
- **用途：** CoScene API 认证信息（Base64 编码）
- **使用位置：** Step 1（下载 metadata.json）
- **格式：** `Base64(username:password)`
- **示例：** `dXNlcm5hbWU6cGFzc3dvcmQ=`
- **必需：** ✅ 是

#### `recordName`
- **用途：** 目标记录ID（Step 5 复制目标）
- **使用位置：** Step 0、Step 5
- **示例：** `r25:target_record`
- **必需：** ⚠️ 是（Step 5 需要）

---

### 可选环境变量

#### `customer`
- **用途：** 客户标签（用于标记记录属于哪个客户）
- **使用位置：** Step 0（快速路径）
- **格式：** 任意字符串（建议格式：`client:xxx` 或 `customer:xxx`）
- **示例：** `client:company_a`、`customer:leju_robotics`
- **必需：** ❌ 否（如果未设置，不会报错）

#### `timeline`
- **用途：** 主时间线类型
- **使用位置：** Step 2（传递给 `rlds/writer.py`）
- **可选值：** `camera`、`joint`
- **默认：** `camera`（如果未设置，使用 writer.py 的默认值）
- **必需：** ❌ 否

#### `eef_type`
- **用途：** 末端执行器类型
- **使用位置：** Step 2（传递给 `rlds/writer.py`）
- **可选值：** `auto`、`leju_claw`、`dexhand`
- **默认：** `auto`（如果未设置，使用 writer.py 的默认值）
- **必需：** ❌ 否

#### `compress`
- **用途：** TFRecord 压缩选项
- **使用位置：** Step 2（传递给 `rlds/writer.py`）
- **可选值：** `none`、`gzip`
- **默认：** `none`（如果未设置，使用 writer.py 的默认值）
- **必需：** ❌ 否

#### `dataset_name`
- **用途：** 数据集名称（用于 TFDS 格式）
- **使用位置：** Step 2.5（传递给 `scripts/prepare_tfds.py`）
- **默认：** `delivery`
- **示例：** `delivery_openx`
- **必需：** ❌ 否

#### `TARGET_PROJECT_SLUG`
- **用途：** 目标项目 SLUG（用于模式1：上传到指定项目）
- **使用位置：** Step 3（模式判断）
- **格式：** 项目 SLUG 字符串
- **示例：** `target-project-slug`
- **必需：** ❌ 否（仅模式1需要）

#### `CREATE_NEW_RECORD`
- **用途：** 是否在当前项目创建新记录（用于模式2）
- **使用位置：** Step 3（模式判断）
- **可选值：** `true`、`false`
- **默认：** `false`
- **必需：** ❌ 否（仅模式2需要）

#### `SUCCESS_ADDITIONAL_LABELS`
- **用途：** 额外的成功标签（逗号分隔）
- **使用位置：** 脚本开头（标签组装）、Step 3（模式1/2）
- **格式：** 逗号分隔的标签列表
- **示例：** `label1,label2,label3`
- **处理：** 自动清理空白和空标签
- **必需：** ❌ 否

---

## 📋 输入输出流程图

```
输入：
├── 环境变量
│   ├── 必需：COS_RECORDID, COS_PROJECTID, COS_FILE_VOLUME, basicAuth, recordName
│   └── 可选：customer, timeline, eef_type, compress, dataset_name, ...
├── 文件
│   ├── $COS_FILE_VOLUME/*.bag（ROSbag 文件）
│   └── $COS_FILE_VOLUME/<bag_name>.json（可选，sidecar）
└── API
    └── CoScene API（下载 metadata.json）

处理：
├── Step 0: 检查是否已转换
├── Step 1: 下载 metadata.json
├── Step 2: ROSbag → RLDS 转换
├── Step 2.5: 转换为 TFDS 格式
├── Step 3: 处理转换结果（保存/上传）
├── Step 4: 打 rlds_success 标签
└── Step 5: 复制到指定记录

输出：
├── 文件
│   ├── $OUTPUT_DIR/*.tfrecord*（转换结果）
│   ├── $TFDS_OUTPUT_DIR/*（TFDS 格式）
│   └── $COS_FILE_VOLUME/export/rlds/...（最终保存位置）
├── 标签
│   ├── rlds_success（成功标记）
│   ├── r25:success（默认成功标签）
│   ├── $customer（客户标签，如果设置）
│   └── r25:failed（失败标签，如果异常）
└── 控制台输出
    └── 详细的执行日志
```

---

## 🔍 环境变量使用位置

### Step 0（快速路径）
- `COS_RECORDID` - 检查标签
- `recordName` - 目标记录
- `customer` - 添加客户标签（可选）

### Step 1（下载 Metadata）
- `COS_PROJECTID` - API 调用
- `COS_RECORDID` - API 调用
- `COS_FILE_VOLUME` - 保存路径
- `basicAuth` - API 认证

### Step 2（转换）
- `COS_FILE_VOLUME` - 查找 bag 文件
- `timeline` - 传递给 writer.py（可选）
- `eef_type` - 传递给 writer.py（可选）
- `compress` - 传递给 writer.py（可选）

### Step 2.5（TFDS 转换）
- `dataset_name` - 传递给 prepare_tfds.py（可选，默认 `delivery`）

### Step 3（处理结果）
- `COS_FILE_VOLUME` - 保存路径
- `TARGET_PROJECT_SLUG` - 模式1（可选）
- `CREATE_NEW_RECORD` - 模式2（可选）
- `SUCCESS_LABELS` - 成功标签（包含 `r25:success` 和额外标签）

### Step 4（打标签）
- `COS_RECORDID` - 目标记录

### Step 5（复制）
- `COS_RECORDID` - 源记录
- `recordName` - 目标记录
- `customer` - 客户标签（可选）

---

## 💡 使用示例

### 最小配置（必需环境变量）
```bash
export COS_RECORDID="r25:abc123"
export COS_PROJECTID="p25:project_xyz"
export COS_FILE_VOLUME="/work"
export basicAuth="dXNlcm5hbWU6cGFzc3dvcmQ="
export recordName="r25:target_record"

./run.sh
```

### 完整配置（包含可选参数）
```bash
# 必需变量
export COS_RECORDID="r25:abc123"
export COS_PROJECTID="p25:project_xyz"
export COS_FILE_VOLUME="/work"
export basicAuth="dXNlcm5hbWU6cGFzc3dvcmQ="
export recordName="r25:target_record"

# 可选变量
export customer="client:company_a"
export timeline="camera"
export eef_type="auto"
export compress="gzip"
export dataset_name="delivery_openx"
export SUCCESS_ADDITIONAL_LABELS="label1,label2"

# 模式选择（三选一）
# 模式1：上传到指定项目
export TARGET_PROJECT_SLUG="target-project"

# 模式2：在当前项目创建新记录
export CREATE_NEW_RECORD="true"

# 模式3：保存到当前记录（默认，无需设置）

./run.sh
```

---

## 📊 输出文件示例

### 转换结果目录结构
```
export/rlds/
  └── logistics_scene/
      └── quick_pass/
          └── quick_spacing/
              └── A02-A04-6-66-666-yangli08-leju_claw-20251113174401-v1/
                  ├── delivery-train.tfrecord-00000-of-00002
                  ├── delivery-train.tfrecord-00001-of-00002
                  ├── rlds_metadata.json
                  └── metadata/
                      └── processing_log.json
```

### 元数据文件内容（rlds_metadata.json）
```json
{
  "dataset_name": "delivery",
  "split": "train",
  "bag_path": "/work/rosbag/xxx.bag",
  "episode_id": "xxx",
  "num_steps": 735,
  "eef_type": "leju_claw",
  "shards": ["...", "..."],
  "marks_by_step": [...],
  "camera_info": {...}
}
```

---

## ⚠️ 注意事项

### 1. 环境变量优先级
- 如果设置了 `TARGET_PROJECT_SLUG` → 使用模式1（上传到指定项目）
- 如果设置了 `CREATE_NEW_RECORD=true` → 使用模式2（创建新记录）
- 否则 → 使用模式3（保存到当前记录）

### 2. 标签格式
- 标签可以是任意字符串
- 建议使用格式：`category:value`（如 `client:company_a`）
- 多个标签用逗号分隔（`SUCCESS_ADDITIONAL_LABELS`）

### 3. 文件路径
- 所有路径都是容器内的路径（`$COS_FILE_VOLUME`）
- Bag 文件必须在 `$COS_FILE_VOLUME` 目录下
- 输出文件保存在 `$COS_FILE_VOLUME/export/rlds/...`

### 4. API 认证
- `basicAuth` 必须是 Base64 编码的 `username:password`
- 可以使用：`echo -n "username:password" | base64`

---

**最后更新：** 2025-11-18

