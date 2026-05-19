#!/usr/bin/env bash
# Setup script for ACE-Step LoRA style models
# Run this after downloading safetensors files into the loras/ directories.
#
# Usage:
#   1. Download LoRA safetensors from Civitai into each subdirectory
#   2. Run: bash scripts/setup-loras.sh
#
# This script creates adapter_config.json and meta.json for each LoRA,
# and renames files if needed.

set -euo pipefail
LORA_BASE="${HOME}/apps/ACE-Step-1.5/loras"

# Default PEFT adapter config for ACE-Step LoRAs
peft_config() {
  cat <<'EOF'
{
  "peft_type": "LORA",
  "auto_mapping": null,
  "base_model_name_or_path": "",
  "bias": "none",
  "fan_in_fan_out": false,
  "inference_mode": true,
  "init_lora_weights": true,
  "layers_pattern": null,
  "layers_to_transform": null,
  "lora_alpha": 16,
  "lora_dropout": 0.0,
  "modules_to_save": null,
  "r": 16,
  "revision": null,
  "target_modules": ["q_proj", "v_proj", "k_proj", "out_proj", "fc1", "fc2"],
  "task_type": null
}
EOF
}

setup_lora() {
  local dir="$1"
  local display_name="$2"
  local description="$3"
  local trigger_words="$4"
  local strength="${5:-1.0}"

  if [ ! -d "$dir" ]; then
    echo "SKIP: $dir (directory not found)"
    return
  fi

  # Check for safetensors file
  local weights=""
  for f in "adapter_model.safetensors" "pytorch_lora_weights.safetensors"; do
    if [ -f "$dir/$f" ] && [ "$(stat -c%s "$dir/$f" 2>/dev/null || echo 0)" -gt 10000 ]; then
      weights="$f"
      break
    fi
  done

  if [ -z "$weights" ]; then
    echo "SKIP: $dir (no safetensors file found or file too small)"
    return
  fi

  # Rename pytorch_lora_weights.safetensors to adapter_model.safetensors for consistency
  if [ "$weights" = "pytorch_lora_weights.safetensors" ] && [ ! -f "$dir/adapter_model.safetensors" ]; then
    mv "$dir/pytorch_lora_weights.safetensors" "$dir/adapter_model.safetensors"
    echo "RENAMED: pytorch_lora_weights.safetensors -> adapter_model.safetensors"
  fi

  # Create adapter_config.json if missing
  if [ ! -f "$dir/adapter_config.json" ]; then
    peft_config > "$dir/adapter_config.json"
    echo "CREATED: adapter_config.json"
  fi

  # Create meta.json if missing
  if [ ! -f "$dir/meta.json" ]; then
    cat > "$dir/meta.json" <<EOF
{
  "display_name": "$display_name",
  "description": "$description",
  "trigger_words": "$trigger_words",
  "recommended_strength": $strength
}
EOF
    echo "CREATED: meta.json"
  fi

  local size
  size=$(du -h "$dir/adapter_model.safetensors" 2>/dev/null | cut -f1 || echo "?")
  echo "OK: $(basename "$dir") ($display_name, $size)"
}

echo "=== ACE-Step LoRA Setup ==="
echo "Base directory: $LORA_BASE"
echo ""

setup_lora "$LORA_BASE/80s-citypop" \
  "80's Citypop" \
  "80's City Pop style trained on the Heart Cocktail soundtrack. Retro-futuristic synth-pop with Japanese city pop influences." \
  "Citypop, retro-futuristic, 80s-inspired, synth-pop" \
  "1.0"

setup_lora "$LORA_BASE/eurobeat" \
  "Eurobeat" \
  "High-energy Eurobeat style with synthesizer, electronic beats, racing anthems. Best with shorter songs (~90s)." \
  "Eurobeat, synthesizer, electronic, high energy, fast bpm, racing, anthem, adrenaline, pulsating, intense" \
  "1.0"

setup_lora "$LORA_BASE/techno-rain" \
  "Techno Rain" \
  "Techno and trance inspired by rain. Atmospheric electronic music with driving beats." \
  "" \
  "1.0"

setup_lora "$LORA_BASE/epic-music" \
  "Epic Music" \
  "Epic orchestral music with strings, drums, trumpets. Adventurous, journey, conflict, marching, chanting. Best at granularity scale 20-25." \
  "EPIC" \
  "1.0"

setup_lora "$LORA_BASE/8-bit" \
  "8-Bit" \
  "8-bit/chiptune music style. Retro video game sounds, SNES-era vibes, boss battle energy." \
  "" \
  "1.0"

echo ""
echo "=== Done ==="
echo "To download the LoRA files, visit these Civitai pages (login required):"
echo "  80s Citypop: https://civitai.com/models/1646967"
echo "  Eurobeat:    https://civitai.com/models/1663041"
echo "  Techno Rain: https://civitai.com/models/2432934"
echo "  Epic Music:  https://civitai.com/models/1962774"
echo "  8-Bit:       https://civitai.com/models/2611058"
echo ""
echo "Save the .safetensors files into the corresponding directories under $LORA_BASE/"
echo "Then re-run this script to generate adapter configs."
