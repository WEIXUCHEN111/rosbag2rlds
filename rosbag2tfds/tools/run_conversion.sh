#!/usr/bin/env bash
set -euo pipefail

# 1. Source ROS 环境（确保 rosbag 模块可用）
if [ -f /opt/ros/noetic/setup.bash ]; then
    source /opt/ros/noetic/setup.bash
fi

# 2. 若已创建 Python 虚拟环境，激活它
if [ -f /work/venv_robotics/bin/activate ]; then
    source /work/venv_robotics/bin/activate
fi

# 默认参数（可通过环境变量覆盖）
MAIN_RGB_TOPIC="${MAIN_RGB_TOPIC:-/cam_h/color/image_raw/compressed}"
RGB_TOPICS="${RGB_TOPICS:-/cam_h/color/image_raw/compressed,/cam_l/color/image_raw/compressed,/cam_r/color/image_raw/compressed}"
DEPTH_TOPICS="${DEPTH_TOPICS:-/cam_h/depth/image_raw/compressedDepth,/cam_l/depth/image_rect_raw/compressedDepth,/cam_r/depth/image_rect_raw/compressedDepth}"
CAMERA_INFO_TOPICS="${CAMERA_INFO_TOPICS:-/cam_h/color/camera_info,/cam_l/color/camera_info,/cam_r/color/camera_info}"
CAMERA_LINK_HINTS_JSON="${CAMERA_LINK_HINTS_JSON:-{\"head\":\"zhead_1_link\",\"left\":\"zarm_l7_link\",\"right\":\"zarm_r7_link\"}}"
TF_TOPIC="${TF_TOPIC:-/tf}"
BASE_FRAME="${BASE_FRAME:-base_link}"
TCP_FRAME_LEFT="${TCP_FRAME_LEFT:-zarm_l7_end_effector}"
TCP_FRAME_RIGHT="${TCP_FRAME_RIGHT:-zarm_r7_end_effector}"
SPLIT="${SPLIT:-train}"
TIMELINE="${TIMELINE:-camera}"

# 3. 调用 rosbag_to_tfds.py：批量处理 input_root 下的 bag 子目录，输出标准 TFDS 目录
#    默认一包一分片，最终输出位于 /work/tfds_out/delivery_openx/1.0.0/
exec python3 /work/tools/rosbag_to_tfds.py \
    --input_root /work/rosbag/retry \
    --output_dir /work/tfds_out \
    --split "${SPLIT}" \
    --timeline "${TIMELINE}" \
    --main_rgb_topic "${MAIN_RGB_TOPIC}" \
    --rgb_topics "${RGB_TOPICS}" \
    --depth_topics "${DEPTH_TOPICS}" \
    --camera_info_topics "${CAMERA_INFO_TOPICS}" \
    --tf_topic "${TF_TOPIC}" \
    --base_frame "${BASE_FRAME}" \
    --tcp_frame_left "${TCP_FRAME_LEFT}" \
    --tcp_frame_right "${TCP_FRAME_RIGHT}" \
    --camera_link_hints "${CAMERA_LINK_HINTS_JSON}" \
    "$@"
