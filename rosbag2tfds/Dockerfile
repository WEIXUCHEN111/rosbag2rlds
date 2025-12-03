FROM osrf/ros:noetic-desktop

SHELL ["/bin/bash", "-c"]

# 环境变量：避免交互、允许在系统环境直接 pip 安装
ENV DEBIAN_FRONTEND=noninteractive \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    TZ=Etc/UTC

# 复制仓库，以便在构建阶段运行 env_setup/setup_container.sh
WORKDIR /work
COPY . /work

# 在镜像构建阶段完成依赖安装，后续运行容器无需重复执行
RUN chmod +x /work/setup_container.sh && \
    /work/setup_container.sh && \
    rm -rf /var/lib/apt/lists/*

# 复制 tools 目录到 /app/tools
RUN mkdir -p /app/tools
COPY tools/*.py /app/tools/
# 确保 __init__.py 存在（如果不存在则创建）
RUN touch /app/tools/__init__.py 2>/dev/null || true

# 复制 run.sh 到 /app/run.sh
COPY tools/run.sh /app/run.sh
RUN chmod +x /app/run.sh

# 设置 PYTHONPATH，确保可以导入 tools 模块
ENV PYTHONPATH=/app:$PYTHONPATH

CMD ["/bin/bash"]
