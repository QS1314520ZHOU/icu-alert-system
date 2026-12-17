#!/usr/bin/env bash
set -euo pipefail

PROJECT_NAME="icu-alert-system"
IMAGE_NAME="${PROJECT_NAME}-gpu-builder"
OUTPUT_DIR="dist/${PROJECT_NAME}-ubuntu2004-gpu"

echo "============================================"
echo "  ICU Alert System - GPU 打包构建 (优化版)"
echo "============================================"

# ---- 预检 ----
if ! command -v docker &>/dev/null; then
    echo "错误: 未安装 Docker"; exit 1
fi

if [ ! -d "backend" ] || [ ! -d "frontend" ]; then
    echo "未找到 backend/frontend 目录，正在克隆..."
    git clone https://github.com/QS1314520ZHOU/icu-alert-system.git _tmp_src
    cp -r _tmp_src/backend ./backend
    cp -r _tmp_src/frontend ./frontend
    rm -rf _tmp_src
fi

if [ ! -f "entry.py" ]; then
    echo "错误: 缺少 entry.py"; exit 1
fi

# ---- .dockerignore ----
if [ ! -f ".dockerignore" ]; then
    cat > .dockerignore << 'EOF'
.git
node_modules
__pycache__
*.pyc
dist
build
.venv
venv
*.egg-info
.env
EOF
    echo ">>> 已生成 .dockerignore"
fi

# ---- 构建 ----
echo ""
echo ">>> 开始 Docker 构建..."
echo ">>> 首次约 10-15 分钟, 后续改代码重建约 2-5 分钟"
echo ""

export DOCKER_BUILDKIT=1

# 仅导出最终 /build/output，避免整镜像 --load 占满磁盘
EXPORT_DIR="/tmp/icu_gpu_export"
rm -rf "${EXPORT_DIR}"
mkdir -p "${EXPORT_DIR}"

if docker buildx version &>/dev/null 2>&1; then
    echo ">>> 使用 docker buildx --output local (仅导出产物)"
    docker buildx build \
        --output "type=local,dest=${EXPORT_DIR}" \
        -f Dockerfile.gpu-build \
        .
else
    echo ">>> 使用 docker build + export stage"
    docker build \
        --target export-output \
        -f Dockerfile.gpu-build \
        -o "type=local,dest=${EXPORT_DIR}" \
        .
fi

# ---- 提取产物并压缩 ----
echo ""
echo ">>> 提取构建产物..."
rm -rf "${OUTPUT_DIR}"
mkdir -p "${OUTPUT_DIR}"

# local output 根目录含 output/ 或直接是文件树
if [ -d "${EXPORT_DIR}/build/output" ]; then
    cp -a "${EXPORT_DIR}/build/output/." "${OUTPUT_DIR}/"
elif [ -d "${EXPORT_DIR}/output" ]; then
    cp -a "${EXPORT_DIR}/output/." "${OUTPUT_DIR}/"
else
    # 探测：找到 icu-alert-system 二进制所在目录
    BIN=$(find "${EXPORT_DIR}" -maxdepth 4 -type f -name 'icu-alert-system' 2>/dev/null | head -1)
    if [ -n "${BIN}" ]; then
        SRC_DIR=$(dirname "${BIN}")
        echo ">>> 发现产物目录 ${SRC_DIR}"
        cp -a "${SRC_DIR}/." "${OUTPUT_DIR}/"
    else
        echo "错误: 未找到构建产物"
        find "${EXPORT_DIR}" -maxdepth 3 -type d | head -30
        exit 1
    fi
fi
echo ">>> 产物大小: $(du -sh "${OUTPUT_DIR}" | cut -f1)"

# 兜底: 确保 passlib.handlers.bcrypt 存在（PyInstaller 可能漏收集）
PASSLIB_HANDLERS="${OUTPUT_DIR}/_internal/passlib/handlers/bcrypt.py"
if [ ! -f "${PASSLIB_HANDLERS}" ]; then
  echo ">>> 补齐 passlib.handlers.bcrypt ..."
  python3 - <<'PY'
import urllib.request, zipfile, io, os, sys
out = "/tmp/icu_passlib_whl"
os.makedirs(out, exist_ok=True)
url = "https://files.pythonhosted.org/packages/3b/a4/ab6b7589382ca3df236e03faa71deac88cae040af60c071a78d254a62172/passlib-1.7.4-py2.py3-none-any.whl"
path = os.path.join(out, "passlib.whl")
if not os.path.exists(path):
    urllib.request.urlretrieve(url, path)
dest = "/tmp/icu_gpu_out/_internal"
# OUTPUT_DIR path - use env
import pathlib
# find output dir from argv-less: use fixed path relative
# we'll pass via shell
print("whl ready", path)
PY
  # extract into package
  WHL=$(ls /tmp/icu_passlib_whl/passlib.whl 2>/dev/null || true)
  if [ -z "$WHL" ]; then
    mkdir -p /tmp/icu_passlib_whl
    curl -fsSL -o /tmp/icu_passlib_whl/passlib.whl \
      "https://files.pythonhosted.org/packages/3b/a4/ab6b7589382ca3df236e03faa71deac88cae040af60c071a78d254a62172/passlib-1.7.4-py2.py3-none-any.whl"
    WHL=/tmp/icu_passlib_whl/passlib.whl
  fi
  python3 - <<PY
import zipfile
whl = "/tmp/icu_passlib_whl/passlib.whl"
dest = "${OUTPUT_DIR}/_internal"
with zipfile.ZipFile(whl) as z:
    names = [n for n in z.namelist() if n.startswith("passlib/")]
    z.extractall(dest, members=names)
print("extracted", len(names), "passlib files to", dest)
PY
fi
if [ -f "${PASSLIB_HANDLERS}" ]; then
  echo ">>> passlib.handlers.bcrypt OK"
else
  echo "错误: passlib.handlers.bcrypt 仍缺失"
  exit 1
fi

# 打包内置模型（bge embedding + chronos 轨迹）
if [ -d "models" ]; then
  echo ">>> 复制模型到产物包 icu-models/ ..."
  rm -rf "${OUTPUT_DIR}/icu-models"
  mkdir -p "${OUTPUT_DIR}/icu-models"
  cp -a models/. "${OUTPUT_DIR}/icu-models/"
  # 保证 .env 模板指向包内模型
  if [ -f "${OUTPUT_DIR}/.env.template" ]; then
    if grep -q "^ICU_MODELS_DIR=" "${OUTPUT_DIR}/.env.template"; then
      sed -i 's#^ICU_MODELS_DIR=.*#ICU_MODELS_DIR=icu-models#' "${OUTPUT_DIR}/.env.template"
    else
      printf '\nICU_MODELS_DIR=icu-models\n' >> "${OUTPUT_DIR}/.env.template"
    fi
  fi
  du -sh "${OUTPUT_DIR}/icu-models" || true
fi

echo ">>> 生成完整包 manifest..."
(cd "${OUTPUT_DIR}" && \
    find . -type f \
        ! -name 'manifest.sha256' \
        ! -path './.env' \
        ! -name '*.pid' \
        ! -name '*.log' \
        ! -path './backups/*' \
        ! -path './.delta-backups/*' \
        -print | sort | while IFS= read -r file; do
            sha256sum "$file" | sed 's#  \./#  #'
        done > manifest.sha256)

# 压缩
ARCHIVE_NAME="${PROJECT_NAME}-ubuntu2004-gpu.tar.gz"
ARCHIVE_PATH="dist/${ARCHIVE_NAME}"
echo ">>> 压缩打包: ${ARCHIVE_PATH}"
tar -czf "${ARCHIVE_PATH}" -C "dist" "$(basename "${OUTPUT_DIR}")"
ARCHIVE_SIZE=$(du -sh "${ARCHIVE_PATH}" | cut -f1)
echo ">>> 压缩完成: ${ARCHIVE_SIZE}"

# ---- 验证 ----
echo ""
if [ -f "${OUTPUT_DIR}/${PROJECT_NAME}" ]; then
    chmod +x "${OUTPUT_DIR}/${PROJECT_NAME}"
    chmod +x "${OUTPUT_DIR}/run.sh" 2>/dev/null || true
    echo "============================================"
    echo "  构建成功! (GPU 版, 含 CUDA 12.1 运行库)"
    echo "============================================"
    echo "  产物目录:  ${OUTPUT_DIR}/"
    echo "  压缩包:    ${ARCHIVE_PATH} (${ARCHIVE_SIZE})"
    echo "  二进制:    $(du -sh "${OUTPUT_DIR}/${PROJECT_NAME}" | cut -f1)"
    echo "  未压缩总:  $(du -sh "${OUTPUT_DIR}" | cut -f1)"
    echo ""
    echo "  部署步骤:"
    echo "  1. scp ${ARCHIVE_PATH} user@gpu-server:/opt/"
    echo "  2. cd /opt && tar xzf ${ARCHIVE_NAME}"
    echo "  3. cd ${PROJECT_NAME}-ubuntu2004-gpu"
    echo "  4. cp .env.template .env && vim .env"
    echo "  5. ./run.sh start"
    echo "============================================"
else
    echo "构建失败！产物不存在"
    echo "查看日志: docker run --rm ${IMAGE_NAME} tail -100 /build/pyinstaller.log"
    exit 1
fi
