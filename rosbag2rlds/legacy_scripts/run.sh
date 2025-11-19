#!/usr/bin/env bash
set -euo pipefail
IFS=$'\n\t'

# SETUP
OUTPUT_DIR="temp"

##############################################
# 组装成功标签
##############################################
SUCCESS_LABELS="r25:success"

if [[ -n "${SUCCESS_ADDITIONAL_LABELS:-}" ]]; then
  # 1) 把 "逗号前后出现的空白" 统一删掉，再去掉头尾空白
  _trimmed=$(echo "${SUCCESS_ADDITIONAL_LABELS}" |
    sed -E 's/[[:space:]]*,[[:space:]]*/,/g' |
    sed -E 's/^[[:space:]]+|[[:space:]]+$//g')

  # 2) 过滤掉因输入形如 ",foo,," 产生的空标签
  IFS=',' read -r -a _parts <<<"${_trimmed}"
  _cleaned=()
  for p in "${_parts[@]}"; do
    [[ -n "$p" ]] && _cleaned+=("$p") # 忽略空串
  done

  # 3) 追加到 LABELS
  if ((${#_cleaned[@]})); then
    SUCCESS_LABELS+=","$(
      IFS=','
      echo "${_cleaned[*]}"
    )
  fi
fi

########################################
# defer-like 收尾：统一失败处理
########################################
cleanup() {
  local status=$? # 捕获最后一次命令的退出码
  set +e          # 关闭 -e，避免 cocli 失败递归触发

  if [[ "${status}" -ne 0 ]]; then
    echo "⚠️  脚本异常退出（exit code=${status}），给记录打失败标签..."
    cocli record update "$COS_RECORDID" --append-labels r25:failed || true
  fi

  # 无论成功或失败都清理临时目录
  rm -rf "$OUTPUT_DIR"
}
trap cleanup EXIT
trap 'echo "❌ 发生错误，行号: $LINENO";' ERR # 可选：行号提示

##################################
# Step 0: 判断当前记录有无执行过转换
echo "========== Step 0: 获取 记录 数据 =========="
echo "当前记录ID: $COS_RECORDID"
echo "项目ID: $COS_PROJECTID"
echo "目标记录ID: $recordName"

# 检查是否已成功转换
HAS_RLDS_SUCCESS=$(cocli record describe "$COS_RECORDID" -o json | jq -r '.labels[]?.display_name' | grep -w rlds_success || true)
if [[ -n "$HAS_RLDS_SUCCESS" ]]; then
  echo "✅ 当前记录已存在 rlds_success 标签，跳过 Step1~Step4"
  echo "🎉 所有处理完成！（无需重复转换）"
  # Step 5: 复制 rlds 文件夹到指定记录的 /result 目录
  echo "========== Step 5: 复制到指定记录 =========="
  echo "目标记录ID: $recordName"

  echo "上传整个 rlds 文件夹"
  # 找出 export/rlds 下的文件夹
  RLDS_FOLDER="$COS_FILE_VOLUME/export/rlds"
  if [[ ! -d "$RLDS_FOLDER" ]]; then
    echo "❌ 未找到 export/rlds 文件夹"
    exit 1
  fi
  echo "找到 RLDS 文件夹: $RLDS_FOLDER"

  # 复制到根目录
  cp -r "$RLDS_FOLDER" "$COS_FILE_VOLUME/rlds_output"
  echo "已复制到 $COS_FILE_VOLUME/rlds_output"

  # 上传文件
  if cocli record file copy "$COS_RECORDID" "$recordName" --files "rlds_output/" -f ; then
    echo "✅ 已上传文件到 $recordName"
  else
    echo "❌ 上传失败"
    rm -rf "$COS_FILE_VOLUME/rlds_output"
    exit 1
  fi
  # 删除临时复制的文件夹
  rm -rf "$COS_FILE_VOLUME/rlds_output"
  echo "已删除临时文件夹"

  # 给记录打标签（允许没有 customer 时不打标签）
  if [[ -n "${customer:-}" ]]; then
    if cocli record update "$COS_RECORDID" --append-labels "$customer"; then
      echo "✅ 已成功添加标签 customer"
    else
      echo "❌ 添加标签失败"
      exit 1
    fi
  fi
  exit 0
fi

# Step 1: 获取当前记录的 metadata.json 文件
echo "========== Step 1: 获取 Metadata 数据 =========="
echo "当前记录ID: $COS_RECORDID"
echo "文件存储路径: $COS_FILE_VOLUME"
echo "项目ID: $COS_PROJECTID"
echo ""

# 获取 metadata.json（每次都重新下载，避免批量处理时混淆）
echo "正在获取记录$COS_RECORDID的 metadata 数据..."
if curl --location --request GET "https://openapi.coscene.cn/dataplatform/v1alpha1/projects/$COS_PROJECTID/records/$COS_RECORDID" \
  --header "Authorization: Basic ${basicAuth}" \
  --header 'Accept: */*' \
  --header 'Host: openapi.coscene.cn' \
  --header 'Connection: keep-alive' | jq 'if .customFieldValues == null then {} else .customFieldValues | map({(.property.name): .text.value}) | add end' > "$COS_FILE_VOLUME/metadata.json"; then
  echo "✅ Metadata 数据已成功保存到: $COS_FILE_VOLUME/metadata.json"
  # 显示 metadata 内容（可选）
  if [[ -s "$COS_FILE_VOLUME/metadata.json" ]]; then
    echo "📊 Metadata 内容:"
    jq '.' "$COS_FILE_VOLUME/metadata.json" 2>/dev/null || echo "  (无法解析 JSON)"
  else
    echo "⚠️ metadata.json 为空"
  fi
else
  echo "❌ 获取 metadata 数据失败，创建空 metadata.json"
  echo '{}' > "$COS_FILE_VOLUME/metadata.json"
  echo "已生成空 metadata.json，继续执行后续步骤"
fi
echo ""

# Step 2: 执行 ROSbag 到 RLDS 转换
echo "========== Step 2: ROSbag 转换处理 =========="
echo "转换脚本: rlds/writer.py"
echo "输入目录: $COS_FILE_VOLUME"
echo "输出目录: $OUTPUT_DIR"
echo ""

# 查找 rosbag 文件
ROSBAG_FILES=$(find "${COS_FILE_VOLUME}" -name "*.bag")
ROSBAG_COUNT=$(echo "${ROSBAG_FILES}" | grep -v "^$" | wc -l)
if [[ $ROSBAG_COUNT -eq 0 ]]; then
  echo "❌ 未找到 .bag 文件"
  exit 1
fi

# 获取第一个 bag 文件
ROSBAG_FILE=$(echo "${ROSBAG_FILES}" | head -n1)
echo "✅ 找到 rosbag 文件: $ROSBAG_FILE"
echo "📊 发现 $ROSBAG_COUNT 个 rosbag 文件"

# 提取 bag 文件名（不含路径和 .bag 后缀）
BAG_BASENAME=$(basename "$ROSBAG_FILE" .bag)
echo "📝 Bag 文件名: $BAG_BASENAME"
echo ""

echo "开始执行 ROSbag 转换..."
START_TIME=$(date +%s)

mkdir -p $OUTPUT_DIR

# 使用数组构建参数（更安全的方法）
ARGS=(
  "python3" "rlds/writer.py"
  "--bag" "$ROSBAG_FILE"
  "--out" "$OUTPUT_DIR"
)

# 添加 metadata.json 作为 sidecar metadata（如果存在）
if [[ -f "$COS_FILE_VOLUME/metadata.json" ]]; then
  ARGS+=("--meta" "$COS_FILE_VOLUME/metadata.json")
  echo "✅ 使用 metadata.json 作为 sidecar metadata"

  # 添加 --clip-to-marks 参数（用于处理 metadata.json 中的标注信息）
  ARGS+=("--clip-to-marks")
  echo "✅ 启用 --clip-to-marks 参数"
else
  echo "⚠️ 未找到 metadata.json，将尝试使用与 bag 同名的 .json 文件"
fi

# 添加其他可选参数
if [[ -n "${timeline:-}" ]]; then
  ARGS+=("--timeline" "$timeline")
  echo "✅ 设置 --timeline $timeline"
fi

if [[ -n "${eef_type:-}" ]]; then
  ARGS+=("--eef" "$eef_type")
  echo "✅ 设置 --eef $eef_type"
fi

if [[ -n "${compress:-}" ]]; then
  ARGS+=("--compress" "$compress")
  echo "✅ 设置 --compress $compress"
fi

# 显示最终执行的命令（用于调试）
echo "📝 执行命令: ${ARGS[*]}"

# 执行命令
if timeout 36000 "${ARGS[@]}"; then

  END_TIME=$(date +%s)
  DURATION=$((END_TIME - START_TIME))
  echo ""
  echo "✅ ROSbag 转换成功完成！"
  echo "⏱️  转换耗时: ${DURATION} 秒"

  # 显示输出文件统计
  if [[ -d $OUTPUT_DIR ]]; then
    OUTPUT_SIZE=$(du -sh $OUTPUT_DIR | cut -f1)
    OUTPUT_FILES=$(find $OUTPUT_DIR -type f | wc -l)
    echo "📊 输出文件大小: $OUTPUT_SIZE"
    echo "📊 输出文件数量: $OUTPUT_FILES 个"
  fi

  # Step 2.5: 转换为标准 TFDS 格式
  echo ""
  echo "========== Step 2.5: 转换为标准 TFDS 格式 =========="
  echo "🔄 将原始 TFRecord 转换为 TFDS 标准格式..."

  # 定义 TFDS 输出目录
  TFDS_OUTPUT_DIR="${OUTPUT_DIR}_tfds"

  # 运行 prepare_tfds.py
  PREPARE_START=$(date +%s)

  if python3 scripts/prepare_tfds.py \
      --source_dir "$OUTPUT_DIR" \
      --data_dir "$TFDS_OUTPUT_DIR" \
      --dataset_name "${dataset_name:-delivery}"; then

    PREPARE_END=$(date +%s)
    PREPARE_DURATION=$((PREPARE_END - PREPARE_START))

    echo ""
    echo "✅ TFDS 格式转换成功完成！"
    echo "⏱️  转换耗时: ${PREPARE_DURATION} 秒"

    # 显示 TFDS 输出统计
    if [[ -d $TFDS_OUTPUT_DIR ]]; then
      TFDS_SIZE=$(du -sh $TFDS_OUTPUT_DIR | cut -f1)
      TFDS_FILES=$(find $TFDS_OUTPUT_DIR -type f | wc -l)
      echo "📊 TFDS 输出大小: $TFDS_SIZE"
      echo "📊 TFDS 文件数量: $TFDS_FILES 个"
      echo "📂 TFDS 输出目录: $TFDS_OUTPUT_DIR"
    fi

    # 将 TFDS 输出目录设置为最终输出（用于后续上传）
    FINAL_OUTPUT_DIR="$TFDS_OUTPUT_DIR"

  else
    echo "❌ TFDS 格式转换失败"
    echo "⚠️  将使用原始 TFRecord 格式作为输出"
    FINAL_OUTPUT_DIR="$OUTPUT_DIR"
  fi

else
  echo "❌ ROSbag 转换失败"
  exit 1
fi
echo ""

# Step 3: 处理转换结果
echo "========== Step 3: 处理转换结果 =========="
echo "开始处理输出文件..."

# 从 metadata.json 中提取目录结构字段
METADATA_FILE="$COS_FILE_VOLUME/metadata.json"
if [[ -f "$METADATA_FILE" ]]; then
  echo "📋 从 metadata.json 提取目录结构信息..."

  # 提取字段（使用下划线命名的字段）
  SCENE_CODE=$(jq -r '.scene_code // empty' "$METADATA_FILE")
  SUB_SCENE_CODE=$(jq -r '.sub_scene_code // empty' "$METADATA_FILE")
  TASK_GROUP_CODE=$(jq -r '.task_group_code // empty' "$METADATA_FILE")
  TASK_CODE=$(jq -r '.task_code // empty' "$METADATA_FILE")

  # 第三级目录：优先使用 task_group_code，如果为空则使用 task_code
  THIRD_LEVEL="${TASK_GROUP_CODE:-$TASK_CODE}"

  # 将空格替换为下划线（避免文件夹名称中有空格）
  SCENE_CODE="${SCENE_CODE// /_}"
  SUB_SCENE_CODE="${SUB_SCENE_CODE// /_}"
  THIRD_LEVEL="${THIRD_LEVEL// /_}"

  echo "  第一级目录 (scene_code): ${SCENE_CODE:-未设置}"
  echo "  第二级目录 (sub_scene_code): ${SUB_SCENE_CODE:-未设置}"
  echo "  第三级目录 (task_group_code/task_code): ${THIRD_LEVEL:-未设置}"

  # 检查是否所有必需字段都存在
  if [[ -n "$SCENE_CODE" && -n "$SUB_SCENE_CODE" && -n "$THIRD_LEVEL" ]]; then
    echo "✅ 目录结构信息完整，将创建三级目录"
    USE_HIERARCHICAL_STRUCTURE=true
  else
    echo "⚠️ 目录结构信息不完整，将使用默认单级目录"
    USE_HIERARCHICAL_STRUCTURE=false
  fi
else
  echo "⚠️ 未找到 metadata.json，将使用默认单级目录"
  USE_HIERARCHICAL_STRUCTURE=false
fi

if [[ -n "${TARGET_PROJECT_SLUG:-}" ]]; then
  # 情况1: 上传到指定项目的新记录
  echo "🎯 上传模式: 上传到目标项目 (Project SLUG: $TARGET_PROJECT_SLUG)"

  # 获取当前记录名字
  CURRENT_RECORD_TITLE=$(cocli record describe $COS_RECORDID -o json | jq -r '.title')
  # 创建新记录到指定项目
  NEW_RECORD_NAME=$(cocli record create -p "${TARGET_PROJECT_SLUG}" --title "${CURRENT_RECORD_TITLE} RLDS转换结果-$(date +%Y%m%d_%H%M%S)" -o json | jq -r '.name')
  echo "✅ 已创建新记录: $NEW_RECORD_NAME"

  if cocli record upload -R "$NEW_RECORD_NAME" ${FINAL_OUTPUT_DIR:-$OUTPUT_DIR} -p "$TARGET_PROJECT_SLUG"; then
    cocli record update $NEW_RECORD_NAME -p $TARGET_PROJECT_SLUG --append-labels $SUCCESS_LABELS
    echo "✅ 文件已上传到新记录: $NEW_RECORD_NAME"

    # 清理临时文件
    echo "🗑️ 清理临时文件..."
    rm -rf $OUTPUT_DIR ${FINAL_OUTPUT_DIR:-}
    echo "✅ 临时文件清理完成"
  else
    echo "❌ 上传到目标项目失败"
    exit 1
  fi

elif [[ "${CREATE_NEW_RECORD:-false}" == "true" ]]; then
  # 情况2: 在当前项目创建新记录
  echo "📝 上传模式: 在当前项目中创建新记录"

  # 获取当前记录名字
  CURRENT_RECORD_TITLE=$(cocli record describe $COS_RECORDID -o json | jq -r '.title')
  # 在当前项目创建新记录
  NEW_RECORD_NAME=$(cocli record create --title "${CURRENT_RECORD_TITLE} RLDS转换结果-$(date +%Y%m%d_%H%M%S)" -o json | jq -r '.name')
  echo "✅ 已创建新记录: $NEW_RECORD_NAME"

  # 上传文件到新记录
  if cocli record upload -R "$NEW_RECORD_NAME" ${FINAL_OUTPUT_DIR:-$OUTPUT_DIR}; then
    cocli record update $NEW_RECORD_NAME --append-labels $SUCCESS_LABELS
    echo "✅ 文件已上传到新记录: $NEW_RECORD_NAME"
    # 清理临时文件
    echo "🗑️ 清理临时文件..."
    rm -rf $OUTPUT_DIR ${FINAL_OUTPUT_DIR:-}
    echo "✅ 临时文件清理完成"
  else
    echo "❌ 在当前项目中创建新记录失败"
    exit 1
  fi

else
  # 情况3: 保存到当前记录的output目录
  echo "📂 保存模式: 保存到当前记录的export/rlds目录"

  # 创建output目录并移动文件
  echo "📁 移动文件到输出目录..."

  # 根据是否使用层级结构决定目标路径
  if [[ "$USE_HIERARCHICAL_STRUCTURE" == "true" ]]; then
    # 创建三级目录结构 + bag 文件名作为第四级
    TARGET_DIR="$COS_FILE_VOLUME/export/rlds/$SCENE_CODE/$SUB_SCENE_CODE/$THIRD_LEVEL/$BAG_BASENAME"
    echo "📂 创建目录结构: rlds/$SCENE_CODE/$SUB_SCENE_CODE/$THIRD_LEVEL/$BAG_BASENAME"
    mkdir -p "$TARGET_DIR"

    if mv ${FINAL_OUTPUT_DIR:-$OUTPUT_DIR}/* "$TARGET_DIR/"; then
      echo "✅ 成功移动文件到 $TARGET_DIR"
      # 清理空的临时目录
      rm -rf $OUTPUT_DIR ${FINAL_OUTPUT_DIR:-}
      echo "✅ 临时目录清理完成"
    else
      echo "❌ 移动文件失败"
      exit 1
    fi
  else
    # 使用默认单级目录
    if [[ -d "$COS_FILE_VOLUME/export/rlds" ]]; then
      echo "⚠️ 发现已存在 rlds 文件夹，正在删除..."
      rm -rf "$COS_FILE_VOLUME/export/rlds"
    fi
    mkdir -p "$COS_FILE_VOLUME/export/rlds"

    if mv ${FINAL_OUTPUT_DIR:-$OUTPUT_DIR}/* "$COS_FILE_VOLUME/export/rlds/"; then
      echo "✅ 成功移动文件到 $COS_FILE_VOLUME/export/rlds"
      # 清理空的临时目录
      rm -rf $OUTPUT_DIR ${FINAL_OUTPUT_DIR:-}
      echo "✅ 临时目录清理完成"
    else
      echo "❌ 移动文件失败"
      exit 1
    fi
  fi
fi

# Step 4: 给当前记录打 rlds_success 标签
echo "========== Step 4: 打标签 =========="
echo "为当前记录 $COS_RECORDID 添加标签 rlds_success ..."
if cocli record update "$COS_RECORDID" --append-labels rlds_success; then
  echo "✅ 已成功添加标签 rlds_success"
else
  echo "❌ 添加标签失败"
  exit 1
fi

# Step 5: 复制文件夹到指定记录
echo "========== Step 5: 复制到指定记录 =========="
echo "目标记录ID: $recordName"

echo "上传整个 rlds 文件夹"

# 检查 export/rlds 文件夹
RLDS_FOLDER="$COS_FILE_VOLUME/export/rlds"
if [[ ! -d "$RLDS_FOLDER" ]]; then
  echo "❌ 未找到 export/rlds 文件夹"
  exit 1
fi
echo "找到 RLDS 文件夹: $RLDS_FOLDER"

# 复制到根目录
cp -r "$RLDS_FOLDER" "$COS_FILE_VOLUME/rlds_output"
echo "已复制到 $COS_FILE_VOLUME/rlds_output"

# 上传文件
if cocli record file copy "$COS_RECORDID" "$recordName" --files "rlds_output/" -f ; then
  echo "✅ 已上传文件到 $recordName"
else
  echo "❌ 上传失败"
  rm -rf "$COS_FILE_VOLUME/rlds_output"
  exit 1
fi

# 删除临时复制的文件夹
rm -rf "$COS_FILE_VOLUME/rlds_output"
echo "已删除临时文件夹"

echo "🎉 所有处理完成！"

exit 0

