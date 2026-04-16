# `scripts/` 说明

- **`render_from_template.py`**（本目录根）：对口播模版一键执行 MiniMax 复刻 + T2A + `render/pipeline_07_render_video.py` 成片。
- **`common/`**：`load_json_config.py`（JSON/JSON5）、`paths.py` 等共用代码。
- **`library/`**：Mixkit 音效库下载与整理（`pipeline_01`～`03`）。
- **`topic/`**：`pipeline_04_scaffold_topic.py` 主题起盘。
- **`minimax/`**：`pipeline_05` / `06`、`minimax_voice_cache.py`。
- **`render/`**：`pipeline_07_render_video.py`、`render_cache.py`。
- **`smoke/`**：从模板派生冒烟配置（`pipeline_08`）。

更完整的命令与流程见仓库根目录 `README.md`。
