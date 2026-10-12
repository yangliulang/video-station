# video-work 生产流程演示文稿

## 文件

| 文件 | 说明 |
|------|------|
| `video-work-production-workflow.pptx` | PowerPoint 演示稿（11 页） |
| `video-work-production-workflow.html` | 浏览器幻灯片（←/→ 翻页，可打印 PDF） |
| `generate_pipeline_ppt.py` | 重新生成 `.pptx` 的脚本 |

## 重新生成 PPT

```bash
pip install python-pptx
python3 docs/presentations/generate_pipeline_ppt.py
```

## 内容结构

1. 封面 + 全流程总览  
2. **起稿** — `trending-topic-scene-script` · `oral-script-style`  
3. **审稿** — `spoken-script-review` · `chige-topic-logic-check` · `scene-material-search`  
4. **确认定稿**  
5. **GUI 加载模版** — Web Studio  
6. **远程 TTS 口播** — MiniMax · `voice/*_sNNN.mp3`  
7. **LongCat 对口型** — 参考图 + 批量渲染 + 拼接底片  
8. **底片 + 钩子** — `background.media` · hooks/hotwords  
9. **全流程渲染成片** — `output/.../video.mp4`  
10. Skill 速查 · 检查清单  

详细 GUI 操作见 [CONFIG_STUDIO.md](../CONFIG_STUDIO.md)。
