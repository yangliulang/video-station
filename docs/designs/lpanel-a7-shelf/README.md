# A7 · 书架格口播（shelf）

定稿视觉：**V1 幽灵字** + **V5 笔触线**（`data-shelf-variant="ghost-brush"`）。

## 状态

- [x] 交互设计稿：`design-mockup.html`
- [x] 沉淀预设：`recap-template/presets/tzfilm-v3/`（`left-panel-template.html` + `index.html` CSS/JS）
- [ ] 接入具体项目章节（FDE 等）：复制 A7 块到 `.inner`，跑 `sync-cue-sfx.mjs` 写 `data-cue`

## 预览设计稿

```bash
python3 -m http.server 8791 --directory docs/designs/lpanel-a7-shelf
# http://127.0.0.1:8791/design-mockup.html
```

## 接入项目（后续）

1. 从 `left-panel-template.html` 复制 `data-lpanel="shelf"` 块到口播章 `.inner`
2. 改 `.lp-shelf-hit` 文案（每格 2–6 字）与 `data-cue`
3. 若换主播/书架景别，用参考图重标四格 `data-pos` 百分比（见 `PRESET.md`）
4. `node recap-template/scripts/sync-cue-sfx.mjs projects/<stem>`
