FROM osrf/ros:noetic-desktop

SHELL ["/bin/bash", "-c"]

# 环境变量：避免交互、允许在系统环境直接 pip 安装
ENV DEBIAN_FRONTEND=noninteractive \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    TZ=Etc/UTC \
    PYTHONUNBUFFERED=1

# 配置国内镜像源
RUN sed -i 's|http://archive.ubuntu.com|https://mirrors.tuna.tsinghua.edu.cn|g' /etc/apt/sources.list && \
    sed -i 's|http://security.ubuntu.com|https://mirrors.tuna.tsinghua.edu.cn|g' /etc/apt/sources.list && \
    if [ -f /etc/apt/sources.list.d/ros1-latest.list ]; then \
        sed -i 's|http://packages.ros.org|https://mirrors.tuna.tsinghua.edu.cn/ros|g' /etc/apt/sources.list.d/ros1-latest.list; \
    fi && \
    if [ -f /etc/apt/sources.list.d/ros-latest.list ]; then \
        sed -i 's|http://packages.ros.org|https://mirrors.tuna.tsinghua.edu.cn/ros|g' /etc/apt/sources.list.d/ros-latest.list; \
    fi

# 配置 pip 使用清华镜像源
RUN mkdir -p /root/.pip && \
    echo "[global]" > /root/.pip/pip.conf && \
    echo "index-url = https://pypi.tuna.tsinghua.edu.cn/simple" >> /root/.pip/pip.conf && \
    echo "[install]" >> /root/.pip/pip.conf && \
    echo "trusted-host = pypi.tuna.tsinghua.edu.cn" >> /root/.pip/pip.conf

# 只复制必要的文件（避免复制 rosbag、output 等大文件）
WORKDIR /work
# 复制 env_setup 目录（包含 setup_container.sh）
COPY env_setup/ /work/env_setup/
# 复制 tools 目录（setup_container.sh 需要验证 rosbag_to_openx.py）
COPY tools/ /work/tools/
# 创建 delivery-dataset-demo 目录并复制 requirements.txt（用于安装额外依赖）
RUN mkdir -p /work/delivery-dataset-demo
COPY env_setup/requirements.txt /work/delivery-dataset-demo/requirements.txt

# 安装系统工具（jq 用于 JSON 处理）
RUN apt-get update -y && \
    apt-get install -y --no-install-recommends \
    jq \
    curl \
    ca-certificates && \
    rm -rf /var/lib/apt/lists/*

# 安装 cocli 客户端
RUN curl -fL https://download.coscene.cn/cocli/install.sh | sh

# 在镜像构建阶段完成依赖安装，后续运行容器无需重复执行
# 增加超时时间和重试机制
RUN chmod +x /work/env_setup/setup_container.sh && \
    /work/env_setup/setup_container.sh 2>&1 | tee /tmp/setup.log && \
    rm -rf /var/lib/apt/lists/*

# 可选：清理构建时不需要的文件（减小镜像大小）
# 注意：如果需要在运行时调试或重新运行 setup_container.sh，可以保留
# RUN rm -rf /work/env_setup /work/docs /work/legacy_scripts /work/delivery-dataset-demo /work/rosbag /work/output /work/__pycache__ 2>/dev/null || true

# 创建 /app 目录并复制必要的文件
RUN mkdir -p /app/tools

# 复制 tools 目录下的所有 Python 模块和脚本
COPY tools/*.py /app/tools/
# 确保 __init__.py 存在（如果不存在则创建）
RUN touch /app/tools/__init__.py 2>/dev/null || true

# 复制 run.sh 到 /app/run.sh
COPY tools/run.sh /app/run.sh
RUN chmod +x /app/run.sh

# 设置 PYTHONPATH，确保可以导入 tools 模块
# rosbag_to_openx.py 使用 "from tools.xxx"，所以需要 /app 在 PYTHONPATH 中
ENV PYTHONPATH=/app:$PYTHONPATH

# 设置工作目录为 /app
WORKDIR /app

CMD ["/bin/bash"]
