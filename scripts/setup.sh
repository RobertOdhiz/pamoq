#!/usr/bin/env bash
# One-time local setup: creates .env with fresh secrets and checks prerequisites.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  echo "• .env already exists, leaving it alone"
else
  cp .env.example .env
  while grep -q "__generate_hex64__" .env; do
    sed -i.bak "s/__generate_hex64__/$(openssl rand -hex 32)/" .env
  done
  while grep -q "__generate_fernet__" .env; do
    sed -i.bak "s/__generate_fernet__/$(openssl rand -base64 32 | tr '+/' '-_')/" .env
  done
  while grep -q "__generate__" .env; do
    sed -i.bak "s/__generate__/$(openssl rand -hex 16)/" .env
  done
  rm -f .env.bak
  echo "✓ Created .env with generated secrets"
fi
# Add keys introduced after .env was first created
if ! grep -q '^PAMOQ_MASTER_KEY=' .env; then
  printf '\n# Encrypts secrets at rest\nPAMOQ_MASTER_KEY=%s\n' "$(openssl rand -base64 32 | tr '+/' '-_')" >> .env
  echo "✓ Added PAMOQ_MASTER_KEY to .env"
fi

command -v docker >/dev/null || { echo "✗ Docker is required"; exit 1; }
echo "✓ Docker found"

provider=${LLM_PROVIDER:-$(sed -n 's/^LLM_PROVIDER=//p' .env)}
if [[ "$provider" == hosted ]]; then
  if [[ -z "${GROQ_API_KEY:-}${OPENROUTER_API_KEY:-}${GEMINI_API_KEY:-}" ]] &&
      ! grep -qE '^(GROQ|OPENROUTER|GEMINI)_API_KEY=.' .env; then
    echo "! Add at least one platform API key to .env before using hosted analysis"
  fi
elif [[ "$provider" == groq ]]; then
  if [[ -z "${GROQ_API_KEY:-}" ]] && ! grep -q '^GROQ_API_KEY=.' .env; then
    echo "! Set GROQ_API_KEY in .env before using Groq analysis"
  fi
elif command -v ollama >/dev/null; then
  model=${LLM_MODEL:-$(sed -n 's/^LLM_MODEL=//p' .env)}
  model=${model:-qwen2.5-coder:7b}
  if ollama list | awk 'NR>1 {print $1}' | grep -qx "$model"; then
    echo "✓ Ollama model $model is available"
  else
    echo "• Pulling Ollama model $model"; ollama pull "$model"
  fi
else
  echo "! Ollama not found. Install it from ollama.com, or set LLM_PROVIDER=hosted"
fi

echo
echo "Next: make up   (then open http://localhost:3000)"
