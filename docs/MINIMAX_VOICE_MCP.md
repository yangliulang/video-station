# MiniMax 音色复刻（HTTP 封装）

官方 MCP 说明：<https://platform.minimaxi.com/docs/mcp>

本仓库在 `scripts/minimax/pipeline_05_minimax_voice.py` 中封装了与「快速复刻」相关的接口，便于本地脚本调用（不依赖 MCP 运行时）。

## 鉴权

优先级：**已设置的环境变量** > **本地文件**。

1. 环境变量 **`MINIMAX_API_KEY`**（或 `MINIMAX_API_TOKEN`）：Bearer Token。
2. 若未设置，脚本会读取 **`video-work/account/minimax.env`**（一行 `MINIMAX_API_KEY=...`，值可带引号）。可复制 `account/minimax.env.example` 为 `minimax.env`。
3. 可选 **`MINIMAX_ENV_FILE`**：指定其它 env 文件路径（相对路径相对 video-work 根目录）。
4. 可选 **`MINIMAX_API_BASE`**：默认 `https://api.minimaxi.com`；也可写在 `minimax.env` 中。

成片管线另需 **`MINIMAX_TTS_VOICE_ID`**（可写入 `minimax.env`，与 `pipeline_05` 的 `load_minimax_env_from_file` 白名单一致），或写在场景 `minimax.voice_id`、或传 `--voice-id`。

`account/minimax.env` 已列入 **`.gitignore`**，请勿把密钥提交到 Git。

## 命令行

在 `video-work/` 目录下：

```bash
# 若已配置 account/minimax.env，可不 export

# 1) 上传待复刻主音频 → 终端打印 file_id（整数）
python3 scripts/minimax/pipeline_05_minimax_voice.py upload /path/to/sample.wav

# 2) 快速复刻：脚本内已固定 file_id / voice_id / clone_prompt 等，只需传试听文案
python3 scripts/minimax/pipeline_05_minimax_voice.py clone '你好，我是杨六郎，测试下是否可以'

# 可选：完整自定义请求体
python3 scripts/minimax/pipeline_05_minimax_voice.py clone --from-json /path/to/body.json
```

默认参数（口播风格 A：正常口速播报风格）见 **`account/minimax.env`** 中的 **`MINIMAX_CLONE_FILE_ID`** / **`MINIMAX_CLONE_PROMPT_AUDIO`** / **`MINIMAX_CLONE_PROMPT_TEXT`**（与 `pipeline_05_minimax_voice.py` 中 `voice_clone` 请求一致）。**`voice_id`** 每次自动生成：`yangyong-YYYY-MMM-DD-####`（英文月份缩写 + 日 + 四位随机数），避免与平台已有 ID 冲突；若要固定名称可设 **`MINIMAX_CLONE_VOICE_ID`**。

若遇 `SSL: CERTIFICATE_VERIFY_FAILED`，可临时：`MINIMAX_SSL_INSECURE=1 python3 scripts/minimax/pipeline_05_minimax_voice.py clone '…'`。

成功时打印完整 JSON（含 `demo_audio`），`base_resp.status_code != 0` 时退出码为 1。有 `demo_audio` 时默认下载到 **`minimax/voice/minimax_clone_<voice_id>.mp3`**；自定义：`-o path.mp3`；不下载：`--no-save`。

## 在 Python 中 import

```python
from pathlib import Path
import sys
sys.path.insert(0, str(Path("scripts").resolve()))
from pipeline_05_minimax_voice import upload_voice_clone_file, voice_clone, voice_clone_body_for_demo

out = voice_clone(voice_clone_body_for_demo("你好，我是杨六郎"))
```

## 请求体示例（仅在使用 `--from-json` 时需要）

将 `file_id` / `prompt_audio` 换成你实际上传返回的整数；`voice_id` 需符合平台规则且未冲突。

```json
{
  "file_id": 123456789012345,
  "voice_id": "your-voice-id",
  "clone_prompt": {
    "prompt_audio": 123456789012346,
    "prompt_text": "与示例音频一致的短句，句末有标点。"
  },
  "text": "试听用长文案或省略……",
  "model": "speech-2.8-hd",
  "need_noise_reduction": false,
  "need_volume_normalization": false,
  "aigc_watermark": false
}
```

## 与成片管线衔接

### 一键：分镜 T2A → 渲染

脚本 **`scripts/minimax/pipeline_06_minimax_tts_render.py`** **不调用** `voice_clone`；须先在 MiniMax 侧创建音色，再提供 `voice_id`（`account/minimax.env` 的 **`MINIMAX_TTS_VOICE_ID`**，或场景 `minimax.voice_id`，或 `--voice-id`，优先级依次降低）。随后：

1. 对每一镜用 `tts_text` 或 `text` 调 **`t2a_v2`**，将 MP3 存到 `minimax/voice/<配置名>_s000.mp3`…；  
2. 把各镜 `audio` 指向上述文件，写出中间配置 `scene/.<stem>.minimax.pipeline.json`；  
3. 调用 **`pipeline_07_render_video.py`** 出成片。

```bash
cd video-work
# 若证书报错可加 MINIMAX_SSL_INSECURE=1
python3 scripts/minimax/pipeline_06_minimax_tts_render.py scene/pipeline_yangyong_minimax_test.json5
```

也可仅通过环境变量：`MINIMAX_TTS_VOICE_ID=... python3 scripts/minimax/pipeline_06_minimax_tts_render.py ...`（与 `minimax.voice_id` 等价，CLI `--voice-id` 覆盖二者）。

仅生成音频与中间 JSON、不渲染：`--skip-render`。

### 增量缓存（T2A）

与成片 `render.cache` 类似，编排脚本默认启用 **`minimax` 侧 T2A 缓存**（实现见 `scripts/minimax/minimax_voice_cache.py`）：

- **T2A**：每镜旁白 + `voice_id` + `model` 未变，且对应 MP3 与旁路 `*.mp3.minimax.meta.json` 一致时，**不调用** `t2a_v2`。

（若仍用 `pipeline_05_minimax_voice.py clone` 做本地快速复刻，复刻参数与 `minimax/voice/.minimax_cache/clone/` 逻辑仍由 `pipeline_05` / `minimax_voice_cache` 维护，与 `pipeline_06` 无关。）

关闭缓存：`--no-minimax-cache` 或环境变量 **`MINIMAX_VOICE_CACHE=0`**。根配置可选：

```json
"minimax": {
  "cache": { "enabled": true, "dir": "minimax/voice/.minimax_cache" }
}
```

语义或指纹公式变更时，维护者 bump `minimax_voice_cache.MINIMAX_VOICE_CACHE_STAMP` 使旧缓存失效。

### 手动衔接

复刻成功后，也可用 T2A（`/v1/t2a_v2`）按 `voice_id` 生成分镜音频，再写入 `audio`；见 `pipeline_07_render_video.py` 对预录 `audio` 的说明。`pipeline_05_minimax_voice.t2a_v2_to_mp3` 已封装同步 T2A 写 MP3。

## 安全提示

若 API Key 曾出现在聊天、截图或公开仓库中，请在 MiniMax 控制台**轮换/作废**该密钥并换新。
