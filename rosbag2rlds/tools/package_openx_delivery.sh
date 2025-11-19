#!/usr/bin/env bash
set -euo pipefail

# Simple helper to bundle delivery_openx exports for distribution.

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <dataset_dir> <output_tar>"
  exit 1
fi

DATASET_DIR="$1"
OUTPUT_TAR="$2"

if [[ ! -d "${DATASET_DIR}" ]]; then
  echo "Dataset directory not found: ${DATASET_DIR}"
  exit 2
fi

tar --exclude='*.pyc' --exclude='__pycache__' -czf "${OUTPUT_TAR}" -C "${DATASET_DIR}" .
echo "📦 Package created at ${OUTPUT_TAR}"
