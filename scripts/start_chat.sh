#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec python -m brainvela_studio.chat_cli \
    --data-root "${BRAINVELA_DATA_ROOT:-${EEG_DATA_ROOT:-./examples/demo_npz}}" \
    --output-root "${BRAINVELA_OUTPUT_ROOT:-${EEG_OUTPUT_ROOT:-./agent_runs}}" \
    --model "${BRAINVELA_LLM_MODEL:-${EEG_LLM_MODEL:-qwen3-8b}}" \
    --base-url "${BRAINVELA_LLM_BASE_URL:-${EEG_LLM_BASE_URL:-http://127.0.0.1:8000/v1}}" \
    "$@"
