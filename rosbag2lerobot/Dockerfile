FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# 设置时区
RUN ln -sf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime
ENV TZ=Asia/Shanghai

RUN apt-get update && apt-get install -y \
    wget \
    git \
    curl \
    jq \
    libgl1 \
    libglib2.0-0 \
    libx11-6 \
    libsm6 \
    ffmpeg \
    ca-certificates \
    gnupg \
    lsb-release \
    golang \
    && rm -rf /var/lib/apt/lists/*

# 安装 cocli
# RUN curl -fL https://download.coscene.cn/cocli/install.sh | sh

# 安装 Miniconda
RUN wget --quiet https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh -O ~/miniconda.sh && \
    bash ~/miniconda.sh -b -p /opt/conda && \
    rm ~/miniconda.sh

ENV PATH=/opt/conda/bin:$PATH

RUN conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main && \
    conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r

WORKDIR /app
COPY lerobot /app/lerobot

RUN conda create -y -n kuavo_il python=3.10.16
RUN /bin/bash -c "source /opt/conda/etc/profile.d/conda.sh && \
    conda activate kuavo_il && \
    pip install -e lerobot -i https://pypi.tuna.tsinghua.edu.cn/simple"

RUN /bin/bash -c "source /opt/conda/etc/profile.d/conda.sh && \
    conda activate kuavo_il && \
    pip install --no-cache-dir --upgrade pip && \
    pip install joblib -i https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install h5py -i https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install bagpy -i https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install scikit-learn -i https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install opencv-contrib-python opencv-python-headless -i https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install drake==1.19.0 && \
    pip install --no-dependencies numpy==1.26.4 -i https://pypi.tuna.tsinghua.edu.cn/simple"
RUN curl -fL https://download.coscene.cn/cocli/install.sh | sh -s -- v1.3.0-rc3
# 复制应用文件
COPY kuavo /app/kuavo

# 设置脚本可执行权限
RUN chmod +x /app/kuavo/*.sh

# 设置环境变量
ENV PATH=/opt/conda/envs/kuavo_il/bin:$PATH

CMD ["/bin/bash"]
