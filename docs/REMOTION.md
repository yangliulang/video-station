# Remotion 剪辑（已迁移）

Remotion Expert 包装（tzfilm-v7）已独立到 sibling 仓库：

**`/Users/yangyong/Desktop/RemationCat`**

本仓库（video-work）只负责：

- `scene/*.json5` 口播分镜配置
- MiniMax / GPT-SoVITS TTS、FFmpeg 成片 → `output/`
- Web Studio 脚本编辑

Remotion 工作流见 RemationCat 的 [README](../RemationCat/README.md)：

```bash
cd ../RemationCat/projects/<stem>/remotion-edit
npm run preset:sync && npm run sync:public && npm run dev
```

`sync:public` 默认从本仓库的 `output/` 读取 pipeline 产物（`VIDEO_WORK_ROOT` 指向此处）。
