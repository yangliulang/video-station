# Config Studio

本地 Web 控制台：选择 `scene/` 下 JSON5 **模版**，在 **分镜** 下拉框中选中某一镜，仅在下方展示该镜的编辑项（口播、gap、`render_continue`、`bridge_after`、热词示意与编辑），**保存到文件**写回整份配置。

## 运行

在 **`video-work` 根目录**：

```bash
pip install -r tools/config-studio/requirements.txt
python3 tools/config-studio/server.py
```

浏览器打开：<http://127.0.0.1:8765>

## 注意

- **保存**使用 `json5.dumps(..., quote_keys=True)` 写出，**对象键一律带双引号**，并**去掉原文件中的注释**；请用 Git 管理或保留母版副本。
- 服务端仍提供 `GET/PUT /api/config` 等接口；前端仅使用模版列表、读取与保存。

Git 分支见仓库 `video-work` 当前分支。
