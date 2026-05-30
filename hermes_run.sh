#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

hermes \
	-m qwen3:8b \
	--provider ollama \
	-t terminal \
	--accept-hooks \
	--yolo \
	--oneshot "$(cat hermes_prompt.txt)"
