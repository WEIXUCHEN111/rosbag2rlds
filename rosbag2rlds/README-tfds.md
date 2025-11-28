# TFDS 数据集管线脚本

本目录收集了将 ROS bag 数据转换成静态 TFDS 数据集所需的核心脚本。

## 文件说明

- `tfds_builder_delivery_openx.py`：TFDS Builder，实现了 RLDS → TFDS 的解析、下载与导出逻辑，可将 TFDS 产出的分片复制/重切到指定目录。
- `tfds_adapter_delivery_openx.py`（leju）与 `tfds_adapter_delivery_openx.py`（open_x_embodiment 版）：供 Notebook 或训练脚本直接读取/导出 TFDS 数据，功能保持一致。
- `combine_episodes_to_tfds.py`：高层脚本，用于合并多个 episode 的 RLDS 输出、调用 Builder 生成 TFDS 文件、并将最终标准 TFDS 目录写入 `merged_dir`。

## 端到端流程

1. **ROS bag → 单集 RLDS**
   ```bash
   python3 leju/tools/rosbag_to_openx.py \
     --bag /data/rosbag/foo.bag \
     --output_root /data/converted \
     --sidecar /data/rosbag/foo.json \
     --main_rgb_topic /cam_h/color/image_raw/compressed \
     --rgb_topics /cam_h/color/image_raw/compressed,/cam_l/color/image_raw/compressed,/cam_r/color/image_raw/compressed \
     --depth_topics /cam_h/depth/image_raw/compressedDepth,/cam_l/depth/image_rect_raw/compressedDepth,/cam_r/depth/image_rect_raw/compressedDepth \
     --camera_info_topics /cam_h/color/camera_info,/cam_l/color/camera_info,/cam_r/color/camera_info
   ```
   生成的每个 episode 目录包含对应的 RLDS `.tfrecord-*` 与 `rlds_metadata.json`。

2. **合并 RLDS → 静态 TFDS**
   ```bash
   python3 tfds_pipeline/combine_episodes_to_tfds.py \
     --output_dir /data/converted \
     --merged_dir /data/delivery_openx_merged
   ```
   - 复制所有 RLDS 分片到 `merged_dir/delivery_openx/1.0.0/train`。
   - 运行 `DeliveryOpenxBuilder.download_and_prepare()`，在 TFDS 缓存中生成 TFDS 分片与 `dataset_info.json / features.json / metadata.json`。
   - 通过 `export_static_tfds()` 将 TFDS 分片/metadata 覆盖回 `merged_dir`，并根据
     `min(episode 数, RLDS 分片数)` 自动确定最终的 TFDS 分片个数，避免生成空分片。
   - 分片命名遵循 TFDS 规范：`delivery_openx-train.tfrecord-xxxxx-of-YYYYY`，其中
     `xxxxx` 为零填充分片序号，`YYYYY` 为总分片数。每个 `.tfrecord` 分片都包含若干
     独立的 episode，互不影响，可无序读取。
   - 修正 `dataset_info.json` 的 `filepathTemplate`／`shardLengths`，并在 `rlds_metadata.json` 中写入 TFDS 相关字段。

3. **加载数据**
   ```python
   import tensorflow_datasets as tfds
   builder = tfds.builder_from_directory(
       "/data/delivery_openx_merged/delivery_openx/1.0.0"
   )
   ds = builder.as_dataset(split="train")
   ```

## 容器依赖建议

- 系统层：ROS1（rosbag）、必要的解码库（libGL/FFmpeg 等按需安装）。
- Python 包：`tensorflow==2.12.x`、`tensorflow-datasets`、`apache-beam[gcp]==2.54.0`、`numpy`、`scipy`、`protobuf<4.22`、`pyarrow`、`pydot` 等。
- 如需 GPU 训练，请在容器中预装匹配版本的 CUDA/cuDNN 驱动。

## 需要leju继续实现： 
1. action里面现在要先把全部需要转换的原始记录全部转换成到一条记录里（其实就是要都存到一个文件夹里），也可以用s3的方式去访问一个项目。参考https://docs.coscene.cn/docs/category/s3/ 
2. 基于上一步，action里增加运行combine_episodes_to_tfds.py 脚本，把第一步里的文件夹座做为输入，输出到最终交付的位置。 最后的产物就是
delivery_openx/
└── 1.0.0
    ├── dataset_info.json
    ├── features.json
    ├── metadata.json
    └── train
        ├── delivery_openx-train.tfrecord-00000-of-00002
        └── delivery_openx-train.tfrecord-00001-of-00002

3. 再建一个最终打包的文件夹 把产物和tfds_adapter_delivery_openx.py 放进去，一起压缩，再联系刻行时空郑宇靖上传。
4. 有条件的话，让内部知道训练的同事测试一下

