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
  # 1) 把 “逗号前后出现的空白” 统一删掉，再去掉头尾空白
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
HAS_ROSBAG_SUCCESS=$(cocli record describe "$COS_RECORDID" -o json | jq -r '.labels[]?.display_name' | grep -w lerobot_success || true)
if [[ -n "$HAS_ROSBAG_SUCCESS" ]]; then
  echo "✅ 当前记录已存在 lerobot_success 标签，跳过 Step1~Step4"
  echo "🎉 所有处理完成！（无需重复转换）"
  # Step 5: 复制 lerobot 文件夹到指定记录的 /result 目录
  echo "========== Step 5: 复制到指定记录 =========="
  # echo "目标项目ID: $projectName"
  echo "目标记录ID: $recordName"

  echo "上传整个 lerobot 文件夹"
  # 找出 export/lerobot 下的唯一文件夹（uuid文件夹）
  UUID_FOLDER=$(ls -d "$COS_FILE_VOLUME/export/lerobot"/*/ 2>/dev/null | head -n1)
  if [[ -z "$UUID_FOLDER" ]]; then
    echo "❌ 未找到 export/lerobot 下的文件夹"
    exit 1
  fi
  UUID_NAME=$(basename "$UUID_FOLDER")
  echo "找到 UUID 文件夹: $UUID_NAME"

  # 复制到根目录
  cp -r "$UUID_FOLDER" "$COS_FILE_VOLUME/"
  echo "已复制到 $COS_FILE_VOLUME/$UUID_NAME"

  # # 列出所有文件的相对路径
  # cd "$COS_FILE_VOLUME"
  # file_to_copy=$(find "$UUID_NAME" -type f | tr '\n' ',' | sed 's/,$//')
  # echo "要上传的文件: $file_to_copy"

  # 上传文件
  #if cocli record file copy "$COS_RECORDID" "$recordName" --files "$file_to_copy" -f ; then
  if cocli record file copy "$COS_RECORDID" "$recordName" --files "$UUID_NAME/" -f ; then
    echo "✅ 已上传文件到 $recordName"
  else
    echo "❌ 上传失败"
    rm -rf "$COS_FILE_VOLUME/$UUID_NAME"
    exit 1
  fi
    # 删除临时复制的文件夹
  rm -rf "$COS_FILE_VOLUME/$UUID_NAME"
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
fi
# Step 1: 获取当前记录的 moments.json 文件
echo "========== Step 1: 获取 Moments 数据 =========="
echo "当前记录ID: $COS_RECORDID"
echo "文件存储路径: $COS_FILE_VOLUME"
echo "项目ID: $COS_PROJECTID"
echo ""

# 获取 moments.json（如果已存在则跳过下载）
if [[ -f "$COS_FILE_VOLUME/moments.json" ]]; then
  echo "⚠️ 已存在 moments.json，跳过下载"
else
  echo "正在获取记录$COS_RECORDID的 moments 数据..."
  if cocli record list-moments "$COS_RECORDID" -o json | jq '{
    moments: [
      .events[] | {
        triggerTime: .triggerTime,
        duration: .duration,
        customFieldValues: (
          .customFieldValues | map({
            (.property.name): .text.value
          }) | add
        )
      }
    ]
  }' > "$COS_FILE_VOLUME/moments.json"; then
    echo "✅ Moments 数据已成功保存到: $COS_FILE_VOLUME/moments.json"
    MOMENTS_COUNT=$(jq -r '.moments | length' "$COS_FILE_VOLUME/moments.json" 2>/dev/null || echo "0")
    echo "📊 发现 $MOMENTS_COUNT 个 moment 事件"
  else
    echo "❌ 获取 moments 数据失败，重建空 moments.json"
    rm -f "$COS_FILE_VOLUME/moments.json"
    echo '{"moments":[]}' > "$COS_FILE_VOLUME/moments.json"
    echo "已生成空 moments.json，继续执行后续步骤"
  fi
fi
echo ""

# 获取 metadata.json（如果已存在则跳过下载）
if [[ -f "$COS_FILE_VOLUME/metadata.json" ]]; then
  echo "⚠️ 已存在 metadata.json，跳过下载"
else
curl --location --request GET "https://openapi.coscene.cn/dataplatform/v1alpha1/projects/$COS_PROJECTID/records/$COS_RECORDID" \
  --header "Authorization: Basic ${basicAuth}" \
  --header 'Accept: */*' \
  --header 'Host: openapi.coscene.cn' \
  --header 'Connection: keep-alive' | jq 'if .customFieldValues == null then {} else .customFieldValues | map({(.property.name): .text.value}) | add end' >  $COS_FILE_VOLUME/metadata.json
fi

# Step 2: 执行 ROSbag 到 Lerobot 转换
echo "========== Step 2: ROSbag 转换处理 =========="
echo "转换脚本: master_generate_lerobot.py"
echo "输入目录: $COS_FILE_VOLUME"
echo "输出目录: $COS_FILE_VOLUME/export/lerobot"
echo ""

# 检查必要的输入文件
echo "检查输入文件..."
if [[ ! -f "$COS_FILE_VOLUME/moments.json" ]]; then
  echo "❌ 缺少 moments.json 文件"
  exit 1
fi

if [[ ! -f "$COS_FILE_VOLUME/metadata.json" ]]; then
  echo "❌ 缺少 metadata.json 文件"
  exit 1
fi

# 查找 rosbag 文件
ROSBAG_FILES=$(find "${COS_FILE_VOLUME}" -name "*.bag")
ROSBAG_COUNT=$(echo "${ROSBAG_FILES}" | grep -v "^$" | wc -l)
if [[ $ROSBAG_COUNT -eq 0 ]]; then
  echo "❌ 未找到 .bag 文件"
  exit 1
fi

echo "✅ 输入文件检查通过"
echo "📊 发现 $ROSBAG_COUNT 个 rosbag 文件"
echo ""

echo "开始执行 ROSbag 转换..."
START_TIME=$(date +%s)

mkdir -p $OUTPUT_DIR

# 使用数组构建参数（更安全的方法）
ARGS=(
  "python3" "kuavo/master_generate_lerobot.py"
  "--bag_dir" "$COS_FILE_VOLUME"
  "--moment_json_dir" "$COS_FILE_VOLUME/moments.json" 
  "--metadata_json_dir" "$COS_FILE_VOLUME/metadata.json"
  "--output_dir" "$OUTPUT_DIR"
)

if [[ -n "${train_frequency:-}" ]]; then
  ARGS+=("--train_frequency" "$train_frequency")
  echo "✅ 设置 --train_frequency $train_frequency"
fi

if [[ -n "${only_arm:-}" ]]; then
  ARGS+=("--only_arm" "$only_arm")
  echo "✅ 设置 --only_arm $only_arm"
fi

if [[ -n "${which_arm:-}" ]]; then
  ARGS+=("--which_arm" "$which_arm")
  echo "✅ 设置 --which_arm $which_arm"
fi

if [[ -n "${dex_dof_needed:-}" ]]; then
  ARGS+=("--dex_dof_needed" "$dex_dof_needed")
  echo "✅ 设置 --dex_dof_needed $dex_dof_needed"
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
  
else
  echo "❌ ROSbag 转换失败"
  exit 1
fi
echo ""

# Step 3: 处理转换结果
echo "========== Step 3: 处理转换结果 =========="
echo "开始处理输出文件..."

if [[ -n "${TARGET_PROJECT_SLUG:-}" ]]; then
  # 情况1: 上传到指定项目的新记录
  echo "🎯 上传模式: 上传到目标项目 (Project SLUG: $TARGET_PROJECT_SLUG)"

  # 获取当前记录名字
  CURRENT_RECORD_TITLE=$(cocli record describe $COS_RECORDID -o json | jq -r '.title')
  # 创建新记录到指定项目
  NEW_RECORD_NAME=$(cocli record create -p "${TARGET_PROJECT_SLUG}" --title "${CURRENT_RECORD_TITLE} 转换结果-$(date +%Y%m%d_%H%M%S)" -o json | jq -r '.name')
  echo "✅ 已创建新记录: $NEW_RECORD_NAME"

  if cocli record upload -R "$NEW_RECORD_NAME" $OUTPUT_DIR -p "$TARGET_PROJECT_SLUG"; then
    cocli record update $NEW_RECORD_NAME -p $TARGET_PROJECT_SLUG --append-labels $SUCCESS_LABELS
    echo "✅ 文件已上传到新记录: $NEW_RECORD_NAME"

    # 清理临时文件
    echo "🗑️ 清理临时文件..."
    rm -rf $OUTPUT_DIR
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
  NEW_RECORD_NAME=$(cocli record create --title "${CURRENT_RECORD_TITLE} 转换结果-$(date +%Y%m%d_%H%M%S)" -o json | jq -r '.name')
  echo "✅ 已创建新记录: $NEW_RECORD_NAME"

  # 上传文件到新记录
  if cocli record upload -R "$NEW_RECORD_NAME" $OUTPUT_DIR; then
    cocli record update $NEW_RECORD_NAME --append-labels $SUCCESS_LABELS
    echo "✅ 文件已上传到新记录: $NEW_RECORD_NAME"
    # 清理临时文件
    echo "🗑️ 清理临时文件..."
    rm -rf $OUTPUT_DIR
    echo "✅ 临时文件清理完成"
  else
    echo "❌ 在当前项目中创建新记录失败"
    exit 1
  fi

else
  # 情况3: 保存到当前记录的output目录
  echo "📂 保存模式: 保存到当前记录的output目录"

  # 创建output目录并移动文件
  echo "📁 移动文件到输出目录..."
  if [[ -d "$COS_FILE_VOLUME/export/lerobot" ]]; then
    echo "⚠️ 发现已存在 lerobot 文件夹，正在删除..."
    rm -rf "$COS_FILE_VOLUME/export/lerobot"
  fi
  mkdir -p "$COS_FILE_VOLUME/export/lerobot"

  if mv $OUTPUT_DIR/* "$COS_FILE_VOLUME/export/lerobot/"; then
    echo "✅ 成功移动文件到 $COS_FILE_VOLUME/export/lerobot"
    # 清理空的临时目录
    rm -rf $OUTPUT_DIR
    echo "✅ 临时目录清理完成"
  else
    echo "❌ 移动文件失败"
    exit 1
  fi
fi

# ----------- mask图片与动作帧处理 -----------
UUID_FOLDER=$(ls -d "$COS_FILE_VOLUME/export/lerobot"/*/ 2>/dev/null | head -n1)
UUID_NAME=$(basename "$UUID_FOLDER")

# 检查 mask 或 masks 文件夹
MASK_DIR=""
if [[ -d "$COS_FILE_VOLUME/mask" ]]; then
  MASK_DIR="$COS_FILE_VOLUME/mask"
  echo "📷 发现 mask 文件夹: $MASK_DIR"
elif [[ -d "$COS_FILE_VOLUME/masks" ]]; then
  MASK_DIR="$COS_FILE_VOLUME/masks"
  echo "📷 发现 masks 文件夹: $MASK_DIR"
fi

METADATA_JSON="$COS_FILE_VOLUME/export/lerobot/$UUID_NAME/metadata.json"
TARGET_MASK_DIR="$COS_FILE_VOLUME/export/lerobot/$UUID_NAME/mask/chunk-000/episode_000000"

# 检查mask文件夹和metadata.json是否存在
if [[ -n "$MASK_DIR" && -f "$METADATA_JSON" ]]; then
  echo "🔍 开始处理 mask 图片..."
  ACTION_COUNT=$(jq '.label_info.action_config | length' "$METADATA_JSON" 2>/dev/null || echo "0")
  MASK_FILES=($(ls "$MASK_DIR"/mask_*.jpg 2>/dev/null))
  MASK_COUNT=${#MASK_FILES[@]}
  
  echo "📊 动作数量: $ACTION_COUNT, mask图片数量: $MASK_COUNT"

  if [[ "$ACTION_COUNT" -eq 0 ]]; then
    echo "⚠️ metadata.json中无动作，跳过mask处理"
  elif [[ "$MASK_COUNT" -eq 0 ]]; then
    echo "⚠️ mask文件夹中无图片，跳过mask处理"
  elif [[ "$ACTION_COUNT" -ne "$MASK_COUNT" ]]; then
    echo "⚠️ 动作数量($ACTION_COUNT)与mask图片数量($MASK_COUNT)不一致，跳过mask处理"
  else
    echo "✅ 开始复制 mask 图片..."
    mkdir -p "$TARGET_MASK_DIR"
    for ((i=0; i<"$ACTION_COUNT"; i++)); do
      # 获取动作帧
      START_FRAME=$(jq ".label_info.action_config[$i].start_frame" "$METADATA_JSON")
      END_FRAME=$(jq ".label_info.action_config[$i].end_frame" "$METADATA_JSON")
      MASK_SRC="${MASK_FILES[$i]}"
      MASK_BASENAME=$(basename "$MASK_SRC" .jpg)
      MASK_TARGET="$TARGET_MASK_DIR/${MASK_BASENAME}_${START_FRAME}-${END_FRAME}.jpg"
      
      if cp "$MASK_SRC" "$MASK_TARGET"; then
        echo "✅ 已保存mask图片: $(basename "$MASK_TARGET")"
      else
        echo "❌ 复制失败: $MASK_SRC -> $MASK_TARGET"
      fi
    done
    echo "🎯 mask 图片处理完成，共处理 $ACTION_COUNT 张图片"
  fi
else
  if [[ -z "$MASK_DIR" ]]; then
    echo "⚠️ 未找到 mask 或 masks 文件夹，跳过mask处理"
  elif [[ ! -f "$METADATA_JSON" ]]; then
    echo "⚠️ 未找到 metadata.json，跳过mask处理"
  fi
fi
# ----------- mask图片与动作帧处理结束 -----------
# Step 4: 给当前记录打 lerobot_success 标签
echo "========== Step 4: 打标签 =========="
echo "为当前记录 $COS_RECORDID 添加标签 lerobot_success ..."
if cocli record update "$COS_RECORDID" --append-labels lerobot_success; then
  echo "✅ 已成功添加标签 lerobot_success"
else
  echo "❌ 添加标签失败"
  exit 1
fi

# Step 5: 复制文件夹到指定记录的 /result 目录
echo "========== Step 5: 复制到指定记录 =========="
# echo "目标项目ID: $projectName"
echo "目标记录ID: $recordName"

echo "上传整个 lerobot 文件夹"

# 找出 export/lerobot 下的唯一文件夹（uuid文件夹）
UUID_FOLDER=$(ls -d "$COS_FILE_VOLUME/export/lerobot"/*/ 2>/dev/null | head -n1)
if [[ -z "$UUID_FOLDER" ]]; then
  echo "❌ 未找到 export/lerobot 下的文件夹"
  exit 1
fi
UUID_NAME=$(basename "$UUID_FOLDER")
echo "找到 UUID 文件夹: $UUID_NAME"

# 复制到根目录
cp -r "$UUID_FOLDER" "$COS_FILE_VOLUME/"
echo "已复制到 $COS_FILE_VOLUME/$UUID_NAME"

# # 列出所有文件的相对路径
# cd "$COS_FILE_VOLUME"
# file_to_copy=$(find "$UUID_NAME" -type f | tr '\n' ',' | sed 's/,$//')
# echo "要上传的文件: $file_to_copy"

# 上传文件
#if cocli record file copy "$COS_RECORDID" "$recordName" --files "$file_to_copy" -f; then
if cocli record file copy "$COS_RECORDID" "$recordName" --files "$UUID_NAME/" -f ; then
  echo "✅ 已上传文件到 $recordName"
else
  echo "❌ 上传失败"
  rm -rf "$COS_FILE_VOLUME/$UUID_NAME"
  exit 1
fi

# 删除临时复制的文件夹
rm -rf "$COS_FILE_VOLUME/$UUID_NAME"
echo "已删除临时文件夹"


echo "🎉 所有处理完成！"

exit 0

