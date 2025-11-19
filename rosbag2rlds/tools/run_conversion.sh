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

# 3. 调用 rosbag_to_openx.py，带上所有你想要的参数
exec python3 /work/tools/rosbag_to_openx.py \
    --bag /work/rosbag/A02-A04-6-66-666-yangli08-leju_claw-20251113174401-v1.bag \
    --output_root /work/output \
    --urdf /work/rosbag/biped_s49/urdf/biped_s49.urdf \
    --clip_to_marks \
    --sidecar /work/rosbag/A02-A04-6-66-666-yangli08-leju_claw-20251113174401-v1.json \
    --main_rgb_topic /cam_h/color/image_raw/compressed \
    --rgb_topics /cam_h/color/image_raw/compressed,/cam_l/color/image_raw/compressed,/cam_r/color/image_raw/compressed \
    --depth_topics /cam_h/depth/image_raw/compressedDepth,/cam_l/depth/image_rect_raw/compressedDepth,/cam_r/depth/image_rect_raw/compressedDepth \
    --camera_info_topics /cam_h/color/camera_info,/cam_l/color/camera_info,/cam_r/color/camera_info \
    --camera_link_hints head:camera_head_optical_link,left:camera_left_optical_link,right:camera_right_optical_link \
    --timeline camera \
    --dataset_name delivery_openx \
    --split train \
    --eef auto
