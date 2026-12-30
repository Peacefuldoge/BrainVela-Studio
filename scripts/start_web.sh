#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export BRAINVELA_DATA_ROOT="${BRAINVELA_DATA_ROOT:-${EEG_DATA_ROOT:-$(pwd)/examples/demo_npz}}"
export BRAINVELA_OUTPUT_ROOT="${BRAINVELA_OUTPUT_ROOT:-${EEG_OUTPUT_ROOT:-$(pwd)/agent_runs}}"
export BRAINVELA_LLM_MODEL="${BRAINVELA_LLM_MODEL:-${EEG_LLM_MODEL:-qwen3-8b}}"
export BRAINVELA_LLM_BASE_URL="${BRAINVELA_LLM_BASE_URL:-${EEG_LLM_BASE_URL:-http://127.0.0.1:8000/v1}}"
exec python start_workbench.py "$@"
