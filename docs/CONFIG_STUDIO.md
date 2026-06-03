# Web Studio 操作说明

**Web Studio**（目录名 `gui/web-studio`，原 Config Studio）是 `video-work` 自带的**本地 Web 控制台**，用于在浏览器里打开 `scene/` 下的 JSON5 **模版**、编辑**当前分镜**的口播与部分字段，并把结果**写回磁盘**；右侧可填**成片预览路径**并触发**全流程渲染**任务（由本机已配置的管线执行）。

- 访问地址：<http://127.0.0.1:8765>（默认端口，见 `gui/web-studio/server.py`）
- 更完整的模版字段语义见：[pipeline_scene_template.usage.md](./pipeline_scene_template.usage.md)

---

## 1. 页面布局

| 区域 | 说明 |
|------|------|
| **顶栏** | 标题与简短说明；主题为视频/分镜相关图标。 |
| **左栏** | 自上而下：**配置模版** → **分镜** → **编辑分镜**。 |
| **右栏** | **成片预览**：预览路径、渲染按钮、日志与 `<video>` 播放器。 |

窄屏下左、右栏会上下堆叠。

---

## 2. 配置模版

1. 在 **scene 模版** 下拉里选择 `scene/` 中的 JSON5 文件（如 `scene/石油.json5`）。
2. 点击 **加载**，将磁盘上的模版读入内存并刷新分镜列表与编辑区。

**注意：** 通过本工具 **保存** 时，服务端使用标准库 `json.dumps` 写回文件，**原 JSON5 文件中的注释会丢失**。请用 Git 管理或保留带注释的母版副本。保存后所有键均为双引号格式。

---

## 3. 分镜（仅选择与说明）

- **当前编辑**：下拉框选择要编辑的第几镜；**下方「编辑分镜」只展示这一镜**的内容。
- 说明文案会提示：未选中的分镜在**随后保存到模版**时，会按「仅当前镜参与本趟管线」的策略自动处理（与管线字段 `render_continue` 一致，见 §6）。

此处**不再**放置「应用分镜并编辑」按钮；保存入口在 **§4** 编辑区底部。

---

## 4. 编辑分镜

### 4.1 分镜头部

左侧为 **分镜 #N** 标题；右侧同一行、**整体右对齐**依次为：编辑热词、一键清除热词/钩子、插入钩子、管理 hooks（窄屏时按钮组可自动换行，仍靠右）。

| 控件 | 作用 |
|------|------|
| **分镜 #N** | 当前镜序号；尾镜会标注「尾镜」。 |
| **编辑热词** | 打开热词编辑器，维护本分镜 `hotwords[]`（与管线校验规则一致）。 |
| **一键清除热词** | 先提示再确认，清空本分镜 `hotwords[]` 并保存模版。 |
| **一键清除钩子** | 先提示再确认，删除本分镜 `hooks` 配置并去掉口播正文中全部 `<hook>…</hook>` 标记，然后保存。 |
| **在光标处插入钩子…** | 打开插入钩子对话框（纯文案叠层或图/视频素材等）。 |
| **管理 hooks 配置…** | 打开钩子管理器，编辑 `scenes[].hooks` 中与正文 id 对应的条目。 |

### 4.2 口播正文

大块文本框为当前镜 **`text`**（口播稿），支持 `<hook id='…'>…</hook>` 标记。文本框会**随内容高度自动撑开**（过长时框内滚动）。

### 4.3 与下一镜间隔与片尾衔接片

| 控件 | 对应字段 | 说明 |
|------|-----------|------|
| **与下一分镜间隔（秒）** `gap_after_sec` | `gap_after_sec` | 本镜口播结束后的间隔：至下一镜，或至本镜 `bridge_after` 过渡（有有效过渡素材时最后一镜也会用到）；标签与数字输入**同一行**显示。 |
| **bridge_after（JSON）** | `bridge_after` | 可折叠；写在**当前镜**即在该**镜片尾**接过渡视频（**最后一镜也可**）。**JSON 文本框**同样随内容自动增高。 |

### 4.4 保存到模版

- 底部 **应用分镜并编辑**（绿色，**右对齐**）用于将**当前镜**的编辑结果写回已加载的模版文件。
- 点击后会先 **弹出确认**，说明将写入口播、间隔、`bridge_after` 等；确认后执行保存。
- 保存成功后，**未在界面中选中的分镜**会按策略写入 **`render_continue`**，使管线在「单镜试跑」场景下只处理当前镜（见 §6）。**全镜成片（仅拼接已有调试片段）**请使用 §5.2 的 **全镜拼接成片**；需要整条管线重跑仍用 **渲染第 N 镜** 并在模版中自行调整 `render_continue` 等。

---

## 5. 成片预览（右栏）

### 5.1 预览路径与刷新

- **预览路径**：相对项目 **`output/`** 的成片路径；默认可与根字段 `output_name` 同步（加载模版后会刷新）。
- **刷新预览**：按路径更新右侧 `<video>` 的片源（若文件存在）。

### 5.2 渲染与全镜拼接

渲染与拼接任务读取的成片路径均来自**磁盘上已保存的模版**中的 `output_name`；若在左侧改了口播但未点 **应用分镜并编辑**，路径解析不会反映未保存内容。

| 按钮 | 行为 |
|------|------|
| **渲染第 N 镜（全流程）** | 按钮文案随左侧「当前编辑」变化（如「渲染第 3 镜（全流程）」）。按**当前磁盘上的模版**提交全流程渲染任务（与 CLI 管线一致，模式为 full）；管线实际参与哪几镜仍由模版中的 `render_continue` 等决定。开始前会确认。 |
| **全镜拼接成片** | 不修改模版。要求根级 `output_name` 同目录的 `_studio_debug/` 下**齐全** `scene_001.mp4` … `scene_NNN.mp4`（`NNN` 为模版分镜总数），按编号升序用 ffmpeg concat（`-c copy`）写入根级成片路径，**覆盖**主成片；不得多编号、不得缺号。各文件通常来自单镜试跑成功后的调试拷贝。 |

两者在任务进行中都会禁用右侧相关按钮，并在下方展示日志轮询结果。

---

## 6. `render_continue` 与编辑/保存的关系

- 管线含义：某分镜上 **`render_continue: true`** 时，可**跳过**该分镜的配音/叠字等步骤（详见 `load_json_config.scene_skips_render_continue` 与 `pipeline_07` 说明）。
- 在 Web Studio 中：每次通过 **应用分镜并编辑** 保存时，会对**未选中的分镜**写入 `render_continue`，对**当前选中的分镜**去掉该字段，从而实现「界面里只编一镜、管线默认只渲这一镜」。
- 界面**不再提供**单独的 `render_continue` 复选框，以免与上述自动逻辑重复。
- **全镜拼接成片**不改变 `render_continue`；之后若再次 **应用分镜并编辑**，仍按当前选中镜应用上述规则。
- **LongCat 口播底片**：根级 `background.media` 为 `material/longcat_batch/<批次>/longcat_stitched.mp4` 时，**全镜与单镜**按拼接轴 **`sNNN` 起点** 定位片段；**镜内**按「源口播时长（`voice/*_sNNN`）≈ 远端口型 mp4 + 留白」与成片正文口播时长做线性拉伸对齐（日志行 `口型对齐：…`）。字幕仍按成片时间线。若拉伸比偏离 1.0 较多，请用同一套 `voice` 音频重新批量 LongCat 后再全镜渲染。

---

## 7. 弹窗简述

- **热词编辑**：分类型（文字条 / 单条素材 / 多格素材）、时间窗、素材路径；纯文案时在「字幕行内高亮」可填 **染色方式**（`ink_progress`）与 **染色扫过上限**（`ink_progress_duration_sec`）。另有「其他字段」JSON；保存或删除会写回模版。
- **插入钩子**：选择叠层类型、钩子 id、钩内文案或素材路径等；确认后可写入正文与 `hooks`。
- **hooks 配置**：按钩子 id 选择条目，编辑纯文案或图/视频参数；支持从正文移除并删除配置等操作。

字段标签在界面中尽量带**中文说明 + 英文字段名**（`<code>`），与管线注释一致。

---

## 8. 运行与依赖

在 **`video-work/` 根目录**：

```bash
pip install -r gui/web-studio/requirements.txt
python3 gui/web-studio/server.py
```

修改 `server.py` 后需重启进程。API 说明见工具内页脚（如 `GET/PUT /api/config`、`POST /api/render` 等）。

---

## 9. 相关文件

| 路径 | 说明 |
|------|------|
| `gui/web-studio/server.py` | 本地 HTTP 服务与 API |
| `gui/web-studio/static/index.html` | 页面结构 |
| `gui/web-studio/static/app.js` | 前端逻辑 |
| `gui/web-studio/static/styles.css` | 样式 |
| `gui/web-studio/README.md` | 简短入口说明（与本篇互补） |


---

## 10. 更新日志

### 2026-04-27: `bridge_after` 语义与文档对齐

- **成片管线**（`scripts/render/pipeline_07_render_video.py`）：`bridge_after` 绑定在**配置所在分镜的片尾**，不再要求「必须是倒数第二镜」；**最后一镜**写 `bridge_after` 时，过渡接在全片末尾。字幕时间线、BGM 静音窗、`gap_after_sec` / `pause_before_sec` 与中间镜一致参与计算（最后一镜无过渡时口播后间隔仍为 0）。
- **TTS 管线**（`scripts/minimax/pipeline_06_minimax_tts_render.py`）：过渡口播 T2A 对**任意分镜**（含最后一镜）上的 `bridge_after` 生效。
- **Web Studio**：侧栏文案已改为「该镜片尾过渡」（见 `gui/web-studio/static/app.js`）。
- **热词 `sfx`**：路径须指向仓库内真实文件（项目根或音效库）；缺失时 stderr 警告并跳过（见 `docs/pipeline_scene_template.usage.md` §13.7、§17.1）。
- **纯文案热词 · KTV 染色**：`ink_progress`（`karaoke` / `smooth` 等）与可选 `ink_progress_duration_sec`；染色从 **`subtitles.font_color`**（过渡字幕为 **`bridge_font_color`**）过渡到 **`ink_color`**（ASS `\\t` 逐字）。见 `apply_subtitle_text_hotword_highlights`、usage §17.1。Web Studio 热词弹窗「字幕行内高亮」区已提供下拉与秒数输入。

### 2026-04-20: 用户体验与功能完整性提升

#### 界面与交互优化
- **标题汉化**: 主标题从英文 "Video Web Studio"（此前为 Video Config Studio）改为中文 "视频剪辑"
- **卡片折叠状态持久化**: 面板折叠/展开状态保存到 `localStorage`, 支持记忆功能
  - 使用键名前缀: `"configStudio.cardCollapsed:"`
- **细节导航功能**: 点击分段链接(如 `① 素材路径`, `② 时长与铺满`, `③ 画幅 media_size`)自动展开对应模块并平滑滚动定位

#### bridge_after 功能增强
- **表单解析功能**: 添加 `BRIDGE_FORM_KEYS` 常量集合, 包含所有桥接相关的键名
- **数字输入处理**: 实现 `parseOptionalNumberFromInput` 函数处理可选的数字输入
- **配置对象构建**: 实现 `buildBridgeAfterFromRow` 函数从表单行构建桥接配置对象

#### 输入框改进
- **位置输入框说明**: 从抽象的 "ffmpeg 表达式" 改为直观的像素输入说明
  - 水平位置: "如 120(左边距 120px) 或 (w-text_w)/2"
  - 垂直位置: "如 240(上边距 240px) 或 (h-text_h)*0.62"
- **支持直接像素输入**: 用户可以直接输入像素值, 而不仅仅是 FFmpeg 表达式

#### 样式与视觉效果
- **桥接面板样式优化**:
  - 添加边框: `border: 1px solid #30363d`
  - 增强背景: `background: rgba(13, 17, 23, 0.5)`
  - 改进圆角: `border-radius: 10px`
- **BGM 面板样式优化**: 与桥接面板保持一致的视觉风格

#### 记忆功能
- **模板路径记忆**: `CS_LAST_TEMPLATE_PATH_KEY = "configStudio.lastTemplatePath"`
- **场景索引记忆**: `CS_LAST_SCENE_INDEX_PREFIX = "configStudio.lastSceneIdx:"`
- **面板状态记忆**: `CS_SCENE_PANEL_OPEN_PREFIX = "configStudio.scenePanelOpen:"`

#### 代码结构与维护性
- **常量定义优化**: 统一管理本地存储键名前缀
- **函数组织改进**: 增强代码模块化和可复用性
- **版本更新**:
  - `styles.css`: 版本 `v80` → `v87`
  - `app.js`: 版本 `v107` → `v115`
