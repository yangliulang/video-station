# 口播视频包装模版（recap-template）

复刻 `cat`（2026-06-10 Anthropic Fable/Mythos 期）的整套包装：左侧玻璃面板、右侧数据卡/来源卡、全屏过渡场景、切片接缝插卡、边框光带、Z 轴呼吸摆动、入场/内容音效。

`index.html` 即上一期的完整成品，**作为参考实现直接在它上面改**——所有版式、动画、音效管线都已就绪，每期只需要"换内容、对时间"。

## 一期视频的操作流程

```bash
# 1. 从 batch 素材目录建项目（复制模版 + video.mp4 + 计算拼接点）
node scripts/new-project.mjs ~/Desktop/video-work/material/longcat_batch/<日期_主题>

# 2. 转写口播，拿到逐字时间戳
#    ⚠ 不要用 `npx hyperframes transcribe` 转中文——它不合并跨 token 的多字节字符，
#    输出全是 U+FFFD 乱码（换模型也没用）。直接走 whisper-cli + 合并脚本：
cd ../projects/<日期_主题>
ffmpeg -y -i video.mp4 -ar 16000 -ac 1 audio16k.wav
whisper-cli -m ~/.cache/hyperframes/whisper/models/ggml-medium.bin \
  -l zh -ojf -of whisper-full audio16k.wav
python3 ../../recap-template/scripts/tokens-to-transcript.py whisper-full.json transcript.json
rm audio16k.wav

# 3. 按下面的清单改 index.html

# 4. 验证
npx hyperframes lint .
npx hyperframes inspect .
npx hyperframes preview .     # http://localhost:<port> 人工过一遍

# 5. 导出
npx hyperframes render . --quality high -o renders/<名字>.mp4
```

## index.html 修改清单（自上而下）

每一项都以现有内容为例子，替换文案和时间即可；不需要的场景整段删掉（连同对应的 JS 调用）。

### 1. 源视频与人声
- `<video id="source-video">` / `<audio id="source-audio">`：`data-duration` 改成新视频总时长（`ffprobe` 或 seams.md 里的总时长）。

### 2. 音效（SFX 块，紧跟在 source-audio 后面）
- whoosh（卡片入场，轨 4）：每个浮层面板/侧卡出现时刻一条，时间 = 场景 `data-start + 0.05` 或侧卡的 `data-cue`。
- tick（内容行出现，轨 5）：每个带 `data-cue` 的内容行一条，时间同 cue。
- 3 种 whoosh、4 种 tick 轮换使用，相邻不重复。

### 3. 浮层场景（track 2，class="clip scene"）
每段口播一个 `section`，里面是：
- `.lcol` 玻璃面板：kicker + rows/steps/stats/lead/tagline 任选组合，每行 `data-cue` 对准 transcript 里对应词的时间。
- 右侧 `.paper`（白色来源卡）或 `.datacard`（深色数据卡），有 `data-cue`。
- 场景 `data-start` 尽量贴第一条 cue（提前 ≤1s），避免空面板干等。

### 4. 全屏过渡场景（track 2，class="clip scene takeover"）
讲解性长段落用的大场景（如安全闸门、重型机械）。每期按口播内容重写或删掉，机制（kicker `tk-pos`、底部 `tk-tagline`、glow）保留。

### 5. 接缝插卡（track 3，class="clip scene takeover ins"）
- 打开 `seams.md`，每个拼接点一张插卡：`data-start = 拼接点 - 1.4`，`data-duration = 3.3`。
- 文案根据拼接点前后的口播上下文写一句"承上启下"的大字。
- manifest 时间和成片可能有零点几秒偏差，用 seams.md 末尾的 ffmpeg 命令校验。

### 6. JS 时间表（底部 `<script>`）
- `revealScene(id, start, duration)`：与每个浮层场景的 `data-start/data-duration` 完全一致。
- `insert(id, start, duration)`：与每张插卡一致。
- takeover 专属时间线（如有）同步改。
- `COMP_END`：改成新视频总时长（驱动边框光带）。

## 不要动的部分

- CSS 设计系统（面板、卡片、光带、takeover 样式）
- JS 辅助函数：`revealScene` / `swingIn` / `idleSway` / `insert` / `takeover` / `cueIn`
- 轨道分配：0 视频 / 1 人声 / 2 浮层与全屏 / 3 插卡 / 4-6 音效
- `assets/sfx/`

## 调试中确认的坑

- **中文转写**：`hyperframes transcribe` 的逐词输出对中文会产生乱码（whisper BPE token 在多字节
  UTF-8 字符中间切断，CLI 不做字节合并），且只给段级时间戳。用上面的 whisper-cli 流程，
  `scripts/tokens-to-transcript.py` 会按字节流拼合 token，产出逐字 `transcript.json`。
- **音效必须有 `id`**：`<audio>` 元素没有 `id` 时渲染器找不到媒体，**渲染出来是静音**
  （lint 会报 `media_missing_id`）。模版里的 sfx 全部带 `id="sfxNN"`。
- **预览定位**：Studio 地址栏 hash 里的 `t=<秒>` 只在页面加载时生效，改完 hash 要 reload 才会 seek。

## 已知的 lint 基线警告（可忽略）

- `audio_src_not_found: video.mp4`：模版目录本来就不放源视频（建项目时由 `new-project.mjs` 拷入），只在模版目录里 lint 才会报。

- `composition_file_too_large` / `timeline_track_too_dense`：单文件方案的固有提示
- `font_family_without_font_face`：PingFang SC 在 macOS 渲染正常
- 装饰光晕的 `container_overflow`：光晕本来就会被裁切
