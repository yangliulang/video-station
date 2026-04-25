#!/usr/bin/env bash
# 与 tools/web-studio/server.py 里 ECS 调用的 generate_infinitetalk.py 参数一致，便于在 GPU 机上直接试跑。
# 依赖：已在 INFINITETALK_ROOT 下部署 InfiniteTalk，且存在 generate_infinitetalk.py 与 weights。
#
# 用法：
#   export INFINITETALK_ROOT=/root/InfiniteTalk   # 默认即此
#   ./run_infinitetalk_render.sh /path/to/input.json [/path/to/output_stem_no_suffix]
#
# input.json 示例（路径填 ECS 上的绝对路径）：
#   {
#     "prompt": "A person speaking to camera with subtle, natural lip movement; mouth not wide open; photorealistic skin and teeth.",
#     "cond_video": "/root/InfiniteTalk/uploads/run1/face.jpg",
#     "cond_audio": { "person1": "/root/InfiniteTalk/uploads/run1/audio_input.wav" }
#   }
#
# 常用环境变量（可选）：
#   INFINITETALK_PYTHON   默认 python3
#   INFINITETALK_CKPT_DIR 默认 $INFINITETALK_ROOT/weights/Wan2.1-I2V-14B-480P
#   INFINITETALK_WAV2VEC_DIR 默认 .../chinese-wav2vec2-base
#   INFINITETALK_WEIGHT_FILE 默认 .../InfiniteTalk/single/infinitetalk.safetensors
#   INF_SIZE=infinitetalk-480|infinitetalk-720
#   INF_MODE=streaming|clip
#   INF_SAMPLE_STEPS  INF_MAX_FRAME_NUM  INF_MOTION_FRAME  INF_NUM_PERSISTENT
#   INF_OFFLOAD_MODEL=true|false  INF_USE_TEACACHE=1  INF_USE_APG=1  INF_SCENE_SEG=1
#   以及 INF_SAMPLE_SHIFT、INF_TEXT_GUIDE、INF_AUDIO_GUIDE、INF_BASE_SEED 等（见下方）

set -euo pipefail

INF_ROOT="${INFINITETALK_ROOT:-/root/InfiniteTalk}"
PY="${INFINITETALK_PYTHON:-${PYTHON:-python3}}"
SCRIPT="${INF_ROOT}/generate_infinitetalk.py"
CKPT="${INFINITETALK_CKPT_DIR:-${INF_ROOT}/weights/Wan2.1-I2V-14B-480P}"
W2V="${INFINITETALK_WAV2VEC_DIR:-${INF_ROOT}/weights/chinese-wav2vec2-base}"
ITW="${INFINITETALK_WEIGHT_FILE:-${INF_ROOT}/weights/InfiniteTalk/single/infinitetalk.safetensors}"

INPUT_JSON="${1:?第一个参数：input.json 绝对路径}"
SAVE_STEM="${2:-${INF_ROOT}/outputs/web-studio/manual_$(date +%Y%m%d_%H%M%S)}"

SIZE="${INF_SIZE:-infinitetalk-480}"
MODE="${INF_MODE:-streaming}"
SAMPLE_STEPS="${INF_SAMPLE_STEPS:-20}"
MAX_FRAMES="${INF_MAX_FRAME_NUM:-300}"
MOTION="${INF_MOTION_FRAME:-9}"
NPERS="${INF_NUM_PERSISTENT:-0}"

if [[ ! -f "$SCRIPT" ]]; then
  echo "缺少 $SCRIPT ，请设置 INFINITETALK_ROOT 或部署 InfiniteTalk。" >&2
  exit 1
fi
if [[ ! -f "$INPUT_JSON" ]]; then
  echo "找不到 input.json: $INPUT_JSON" >&2
  exit 1
fi

mkdir -p "$(dirname "$SAVE_STEM")"

cmd=(
  "$PY" "$SCRIPT"
  --ckpt_dir "$CKPT"
  --wav2vec_dir "$W2V"
  --infinitetalk_dir "$ITW"
  --input_json "$INPUT_JSON"
  --size "$SIZE"
  --sample_steps "$SAMPLE_STEPS"
  --mode "$MODE"
  --motion_frame "$MOTION"
  --max_frame_num "$MAX_FRAMES"
  --num_persistent_param_in_dit "$NPERS"
  --save_file "$SAVE_STEM"
)

append_if_set() {
  local flag="$1" varname="$2"
  local v="${!varname:-}"
  [[ -n "${v}" ]] || return 0
  cmd+=("$flag" "$v")
}

append_if_set --sample_shift INF_SAMPLE_SHIFT
append_if_set --sample_text_guide_scale INF_TEXT_GUIDE
append_if_set --sample_audio_guide_scale INF_AUDIO_GUIDE
append_if_set --base_seed INF_BASE_SEED
append_if_set --teacache_thresh INF_TEACACHE_THRESH
append_if_set --apg_momentum INF_APG_MOMENTUM
append_if_set --apg_norm_threshold INF_APG_NORM
append_if_set --color_correction_strength INF_COLOR_CORR
append_if_set --quant INF_QUANT
append_if_set --quant_dir INF_QUANT_DIR
append_if_set --lora_dir INF_LORA_DIR
append_if_set --lora_scale INF_LORA_SCALE

if [[ -n "${INF_OFFLOAD_MODEL:-}" ]]; then
  cmd+=(--offload_model "$INF_OFFLOAD_MODEL")
fi
if [[ "${INF_USE_TEACACHE:-}" == "1" || "${INF_USE_TEACACHE:-}" == "true" ]]; then
  cmd+=(--use_teacache)
fi
if [[ "${INF_USE_APG:-}" == "1" || "${INF_USE_APG:-}" == "true" ]]; then
  cmd+=(--use_apg)
fi
if [[ "${INF_SCENE_SEG:-}" == "1" || "${INF_SCENE_SEG:-}" == "true" ]]; then
  cmd+=(--scene_seg)
fi

echo "+ cd $(printf %q "$INF_ROOT") && $(printf '%q ' "${cmd[@]}")" >&2
cd "$INF_ROOT"
exec "${cmd[@]}"
