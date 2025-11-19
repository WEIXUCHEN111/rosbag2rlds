# Open-X 环境设置文档（2025-11）

本文档汇总用于 Open-X 数据集转换与 Notebook 验证的环境设置，包括 Docker 容器环境和本地开发环境。

---

## 目录

1. [Docker 容器环境](#1-docker-容器环境) - 推荐使用
2. [本地开发环境](#2-本地开发环境) - 可选
3. [env_setup 目录脚本说明](#3-env_setup-目录脚本说明)

---

## 1. Docker 容器环境

### 1.1 概述

推荐使用 Docker 容器环境进行数据转换，所有依赖已自动配置。

**配置文件位置：**
- `Dockerfile` - 定义镜像构建过程
- `docker-compose.yaml` - 定义容器运行时配置
- `env_setup/setup_container.sh` - 实际安装脚本（由 Dockerfile 调用）

### 1.2 快速开始

```bash
# 构建镜像（首次或更新依赖后）
cd leju
docker-compose build

# 启动容器
docker-compose up -d

# 进入容器
docker-compose exec ros1-noetic bash

# 在容器内执行转换
python3 tools/rosbag_to_openx.py --bag <path/to.bag> --output_root /work/output
```

### 1.3 Dockerfile 说明

**基础镜像：** `osrf/ros:noetic-desktop`（ROS Noetic 官方镜像）

**环境变量：**
- `DEBIAN_FRONTEND=noninteractive` - 避免交互式提示
- `PIP_BREAK_SYSTEM_PACKAGES=1` - 允许在系统环境安装 pip 包
- `TZ=Etc/UTC` - 时区设置

**构建过程：**
1. 复制项目代码到 `/work`
2. 执行 `env_setup/setup_container.sh` 安装所有依赖
3. 清理 APT 缓存

### 1.4 docker-compose.yaml 说明

**资源配置：**
- CPU：8 核
- 内存：16GB（限制）/ 12GB（预留）

**卷挂载：**
- `./:/work` - 项目代码目录
- `./env_setup:/work/env_setup` - 环境设置脚本

**启动命令：**
- 自动 source ROS 环境：`source /opt/ros/noetic/setup.bash`
- 保持交互式终端：`stdin_open: true`, `tty: true`

### 1.5 容器内安装的依赖

通过 `setup_container.sh` 自动安装：

**系统包：**
- 基础工具：`ca-certificates`, `curl`, `gnupg`, `lsb-release`, `wget`
- 开发工具：`python3-pip`, `python3-venv`, `build-essential`

**Drake 库（Forward Kinematics）：**
- 优先通过 APT 安装（推荐）
- 失败时回退到 pip 安装 `pydrake`

**Python 包：**
- TensorFlow 2.13.*
- tensorflow-datasets >= 4.9.0
- dm-reverb[tensorflow]
- rlds
- numpy < 2（避免与 SciPy 冲突）
- scipy < 1.11
- opencv-python, pillow, matplotlib

**验证：**
- 构建完成后自动验证 ROS 和 Python 环境
- 检查 Drake 是否可用

---

## 2. 本地开发环境

### 2.1 系统环境

- **OS**：Ubuntu 22.04
- **GPU**：NVIDIA GeForce RTX 5070 Laptop GPU（compute capability 12.0）
- **NVIDIA 驱动**：`nvidia-smi` 显示 `Driver Version: 575.64.03`

### 2.2 CUDA / cuDNN

1. 安装 CUDA 11.8：
   ```bash
   wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/cuda-keyring_1.1-1_all.deb
   sudo dpkg -i cuda-keyring_1.1-1_all.deb
   sudo apt update
   sudo apt install cuda-toolkit-11-8
   ```
2. 安装 cuDNN 8.6：
   ```bash
   sudo apt install libcudnn8=8.6.0.163-1+cuda11.8 \
                    libcudnn8-dev=8.6.0.163-1+cuda11.8
   ```
3. `.bashrc` 中的关键环境变量：
   ```bash
   export CUDA_HOME=/usr/local/cuda
   export LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu:/usr/local/cuda/lib64:$LD_LIBRARY_PATH
   export PATH=/usr/local/cuda/bin:$PATH
   ```
   `nvcc --version` 显示 `Cuda compilation tools, release 11.8, V11.8.89`。

### 2.3 Python 虚拟环境

- **位置**：`~/Desktop/midlle-east/leju/tools/venv_robotics`
- **Python 版本**：3.10.12
- **激活命令**：
  ```bash
  source ~/Desktop/midlle-east/leju/tools/venv_robotics/bin/activate
  ```

#### 核心 Python 依赖
| 包 | 版本 | 备注 |
| --- | --- | --- |
| tensorflow | 2.12.1 | 离线 wheel，匹配 CUDA 11.8 + cuDNN 8.6 |
| tensorflow-io-gcs-filesystem | 0.32.0 | TF 2.12.x 配套 |
| tensorflow-datasets | 4.9.9 | Open-X Notebook 依赖 |
| rlds | 最新 pip | RLDS schema |
| dm-reverb | `dm-reverb[tensorflow]` | Notebook 推理/训练示例使用 |
| numpy | 1.24.3 | 强制 `<2` 避免 SciPy ABI 冲突 |
| scipy | <1.11 | Ubuntu 22.04 系统包（1.10.x） |
| typing-extensions | 4.5.0 | 满足 TF 2.12.1 约束 |
| optree | 0.14.1 | 与 typing-extensions 4.5.0 兼容 |
| notebook | <7 (配 JupyterLab<4, IPython<=8.12, exceptiongroup<1.2) | 锁在 Notebook 6.x/JupyterLab 3.x 以保持 `typing-extensions<4.6`，命令示例：`pip install "notebook<7" "jupyterlab<4" "ipython<=8.12" "exceptiongroup<1.2"` |
| pillow / opencv-python / matplotlib | 最新 | 可视化需求 |

此外，`pip check` 已确认无依赖冲突。

#### 安装 TensorFlow 步骤（离线）
```bash
mkdir -p ~/whl_cache
wget -c \
  https://files.pythonhosted.org/packages/5a/eb/912d970b667fa8884199eb7cc2c351b86f8c73ea3d57a161ea91547c5d3b/ \
  tensorflow-2.12.1-cp310-cp310-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
pip install ~/whl_cache/tensorflow-2.12.1-cp310-cp310-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
pip install 'tensorflow-io-gcs-filesystem==0.32.0'
```

### 2.4 后续操作提示
1. 每次新终端需 `source ~/.bashrc` 然后激活 venv。
2. 若需在官方 Notebook 中加载数据，确保此 venv 的依赖已安装到执行环境。
3. 升级 TF 或 CUDA 时需重新检查 `typing-extensions / optree / numpy / scipy` 的兼容性。

---

## 3. env_setup 目录脚本说明

`env_setup/` 目录包含环境设置和验证脚本：

### 3.1 setup_container.sh

**用途：** Docker 容器构建时自动执行的安装脚本

**功能：**
1. 安装系统基础工具（apt-get）
2. 安装 Drake 库（Forward Kinematics 计算）
   - 优先通过 APT 安装
   - 失败时回退到 pip 安装
3. 验证 ROS1 Noetic 环境
4. 安装 Python 依赖（TensorFlow、TFDS、RLDS 等）
5. 验证环境是否正确配置

**调用方式：**
- 由 `Dockerfile` 在构建时自动调用
- 需要 root 权限执行

**输出：**
- 安装进度信息
- 环境验证结果
- Drake 可用性检查

### 3.2 check_gpu.sh

**用途：** 验证 TensorFlow GPU 支持

**功能：**
- 检查 TensorFlow 版本
- 列出可用的物理 GPU 设备

**使用方法：**
```bash
bash env_setup/check_gpu.sh
```

**预期输出：**
```
TF version: 2.12.1
Physical GPUs: [PhysicalDevice(name='/physical_device:GPU:0', device_type='GPU')]
```

### 3.3 check_libcuda.sh

**用途：** 验证 CUDA 库是否可加载

**功能：**
- 尝试加载 `libcuda.so.1` 动态库
- 验证 CUDA 驱动是否正确安装

**使用方法：**
```bash
bash env_setup/check_libcuda.sh
```

**预期输出：**
```
libcuda loaded OK
```

**失败情况：**
- 如果 CUDA 驱动未安装或路径不正确，会抛出异常

### 3.4 ENVIRONMENT_SETUP.md

**用途：** 本文档，记录环境设置说明

---

## 4. 环境选择建议

### 推荐：Docker 容器环境
- ✅ 所有依赖自动配置
- ✅ 环境隔离，不影响主机
- ✅ 易于复现和分发
- ✅ 适合生产环境

### 可选：本地开发环境
- ⚠️ 需要手动配置 CUDA、Python 环境
- ⚠️ 可能影响系统其他应用
- ✅ 适合需要 GPU 加速的开发场景

---

## 5. 常见问题

### Q: 容器内没有 GPU？
A: Docker 容器默认不访问 GPU。如需 GPU 支持，需要在 `docker-compose.yaml` 中添加：
```yaml
deploy:
  resources:
    reservations:
      devices:
        - driver: nvidia
          count: 1
          capabilities: [gpu]
```

### Q: Drake 安装失败？
A: 检查 `setup_container.sh` 的输出日志。常见原因：
- 网络问题（无法访问 Drake APT 仓库）
- Ubuntu 版本不兼容
- 可以手动安装：`pip install pydrake`

### Q: TCP 位置全为 0？
A: 检查 FK 计算器是否初始化成功。运行转换脚本时会显示：
- `✓ FK calculator initialized successfully` - 正常
- `Warning: FK calculator initialization failed` - 需要检查 URDF 文件和 Drake 安装

---

## 6. 更新日志

- **2025-11-18**: 添加 Docker 容器环境说明和 env_setup 脚本说明
- **2025-11**: 初始版本，记录本地环境设置
