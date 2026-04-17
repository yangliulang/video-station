# Config Studio（阶段 A + B）

本地 Web 控制台：选择 `scene/` 下 JSON5 模版、改常用根级参数、**分镜列表增删改排序与 `bridge_after` JSON**、保存、一键跑 `render_from_template` 或 `pipeline_07`、预览 `output/` 成片。

## 阶段 B（分镜）

- 列表展示所有 `scenes[]`：口播正文、`gap_after_sec`、`render_continue`、可选 `bridge_after`（JSON 文本框）。
- **↑ / ↓** 调整顺序，**删除** 去掉该镜；**末尾新增**、**复制最后一镜** 快速加镜。
- 保存时写入完整 `scenes`；`bridge_after` 须为合法 JSON。

## 阶段 C（模版库与扩展表单）

- **另存为新模版**：`POST /api/duplicate` 字节复制当前已加载路径到 `scene/新文件.json5`（可选覆盖），再自动加载新文件。
- **表单**：`subtitles`（含 bridge 字幕样式）、`disclaimer`、`global_brand`、根级 `preview`、根级 `minimax`（含 cache.enabled）。
- **JSON 扩展块**：`hotwords_defaults`、`hooks_defaults`、`scene_title_defaults`、`default_assets` — 文本框内为 JSON 对象，留空则保存时不写该键。
- **完整 JSON**：可编辑，**应用 JSON** 用标准 `JSON.parse` 覆盖内存配置并刷新表单；管线文件仍以 **保存** 写盘为准。

## 运行

在 **`video-work` 根目录**：

```bash
pip install -r tools/config-studio/requirements.txt
python3 tools/config-studio/server.py
```

浏览器打开：<http://127.0.0.1:8765>

## 注意

- **保存**使用 `json5` 序列化，会**去掉原文件中的注释**；请用 Git 管理或保留母版副本。
- **仅 pipeline_07** 需已存在 `scene/.<stem>.minimax.pipeline.json`（先跑过全流程或 pipeline_06）。
- 渲染子进程工作目录为 `video-work`，与你在终端手动执行脚本一致。

## API（可选）

- `GET /api/templates` — 列出 `scene/*.json5`
- `GET /api/config?path=scene/xxx.json5`
- `PUT /api/config` — body `{ "path", "config" }`
- `POST /api/render` — `{ "template": "scene/xxx.json5", "mode": "full" | "pipeline07" }`
- `GET /api/jobs/{id}` — 日志与退出码
- `GET /api/preview?path=相对 output/` — 返回 mp4 流

Git 分支：**`feature/config-studio-phase-a`**（在 **`video-work/` 仓库**根目录执行 `git branch`；本目录才是管线与子模块的 Git 根，不是上层 `workspace-yangsilang`）。
