# Web Studio

本地 Web 控制台：选择 `scene/` 下 JSON5 **模版**，在 **分镜** 下拉框中选中某一镜，仅在下方展示该镜的编辑项（口播、gap、`bridge_after`（当前镜片尾过渡，**最后一镜也可**）、热词与钩子等）；底部 **应用分镜并编辑** 将当前镜写回磁盘（确认后），并对未选中的分镜自动写入跳过渲染标记（与管线 `render_continue` 一致）。

**单镜试跑调试成片：** 当模版里存在 `render_continue`（仅当前镜参与管线）时，从 Web Studio 点「渲染第 N 镜」走全流程渲染；成功后除写入根级 `output_name` 主成片外，还会把该文件**复制**到与主成片同目录下的 `_studio_debug/scene_NNN.mp4`（`NNN` 为 1-based 分镜号）。同一分镜反复渲染会**覆盖**该文件；换分镜则对应另一文件名。右栏 **全镜拼接成片** 要求 `_studio_debug` 下**齐全** `scene_001` … `scene_NNN`（与分镜总数一致），再按编号升序用 ffmpeg concat（`-c copy`）写入根级 `output_name`（覆盖主成片）；须本机有 `ffmpeg`。

**完整界面操作说明（布局、渲染按钮、`render_continue` 行为、弹窗等）见：** [`docs/CONFIG_STUDIO.md`](../../docs/CONFIG_STUDIO.md)

## 运行

在 **`video-work` 根目录**：

```bash
pip install -r gui/web-studio/requirements.txt
./gui/web-studio/start.sh
```

或前台调试（Ctrl+C 停止）：

```bash
./gui/web-studio/start.sh --foreground
```

浏览器打开：<http://127.0.0.1:8765>

停止本机服务（默认结束监听 **8765** 的进程；非该端口可用 `./gui/web-studio/stop.sh 端口` 或环境变量 `WEB_STUDIO_PORT`）：

```bash
./gui/web-studio/stop.sh
```

**说明：** 请勿依赖 Cursor Agent 后台任务启动服务——Agent 会话结束后子进程可能被系统回收。请在本机「终端」执行 `./gui/web-studio/start.sh`，或 `--foreground` 保持窗口不关。

开发态已内置页面热刷新：当 `gui/web-studio/server.py` 或 `gui/web-studio/static/` 下代码文件发生变化时，浏览器页面会自动刷新。

## 注意

- **保存**使用标准库 `json.dumps` 写出（**所有键均双引号**，含嵌套对象），并**去掉原文件中的注释**；请用 Git 管理或保留母版副本。修改 `server.py` 后需**重启** `python3 gui/web-studio/server.py`。
- 服务端仍提供 `GET/PUT /api/config` 等接口；前端仅使用模版列表、读取与保存。

Git 分支见仓库 `video-work` 当前分支。
