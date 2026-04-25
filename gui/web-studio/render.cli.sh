cd /root/InfiniteTalk
source ~/miniconda3/etc/profile.d/conda.sh
conda activate multitalk

UPLOAD_ID="7d547164-3b7e-41dd-9757-1c5daed7c2dc"
JOB_DIR="/root/InfiniteTalk/web-studio/uploads/${UPLOAD_ID}"
FACE_FILE="${JOB_DIR}/face.jpg"
AUDIO_FILE="${JOB_DIR}/audio_input.wav"

# 基础校验
[ -f "$FACE_FILE" ] || { echo "缺少 face 文件: $FACE_FILE"; exit 1; }
[ -f "$AUDIO_FILE" ] || { echo "缺少 audio 文件: $AUDIO_FILE"; exit 1; }
[ -f /root/InfiniteTalk/weights/InfiniteTalk/single/infinitetalk.safetensors ] || { echo "缺少 infinitetalk.safetensors"; exit 1; }

# 生成 input.json（绝对路径）
cat > /tmp/inf_last_input.json <<EOF
{
  "prompt": "A person speaking to camera with subtle, natural lip movement; mouth not wide open; photorealistic skin and teeth.",
  "cond_video": "$FACE_FILE",
  "cond_audio": {
    "person1": "$AUDIO_FILE"
  }
}
EOF

OUT_STEM="/root/InfiniteTalk/web-studio/outputs/cli_smoke_${UPLOAD_ID}_$(date +%Y%m%d_%H%M%S)"

PYTHONUNBUFFERED=1 python -u generate_infinitetalk.py \
  --task infinitetalk-14B \
  --ckpt_dir /root/InfiniteTalk/weights/Wan2.1-I2V-14B-480P \
  --wav2vec_dir /root/InfiniteTalk/weights/chinese-wav2vec2-base \
  --infinitetalk_dir /root/InfiniteTalk/weights/InfiniteTalk/single/infinitetalk.safetensors \
  --input_json /tmp/inf_last_input.json \
  --size infinitetalk-480 \
  --mode clip \
  --sample_steps 8 \
  --motion_frame 9 \
  --frame_num 80 \
  --max_frame_num 80 \
  --num_persistent_param_in_dit 0 \
  --offload_model true \
  --save_file "$OUT_STEM" \
  2>&1 | tee /tmp/inf_last_run.log

echo "输出前缀: $OUT_STEM"
echo "日志文件: /tmp/inf_last_run.log"
ls -lh "${OUT_STEM}.mp4" 2>/dev/null || true
tail -n 80 /tmp/inf_last_run.log
