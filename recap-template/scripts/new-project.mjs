#!/usr/bin/env node
// 从 longcat_batch 的一期素材目录创建新的口播包装项目。
//
// 用法:
//   node scripts/new-project.mjs <batch目录> [输出目录]
//
// 例:
//   node scripts/new-project.mjs \
//     ~/Desktop/video-work/material/longcat_batch/2026-06-12_some-topic
//
// 做的事:
//   1. 在 video-work/projects/<stem>/ 创建项目（或用你指定的输出目录）
//   2. 复制模版 index.html 和 assets/（音效）
//   3. 复制 longcat_stitched.mp4 -> video.mp4
//   4. 读 manifest.json 计算所有切片拼接点，写入 seams.md
//
// 之后照着 README.md 的清单改内容即可。

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const TEMPLATE_DIR = path.dirname(path.dirname(fileURLToPath(import.meta.url)));

function fail(msg) {
  console.error("✗ " + msg);
  process.exit(1);
}

const batchDir = process.argv[2] && path.resolve(process.argv[2]);
if (!batchDir || !fs.existsSync(batchDir)) fail("请传入 batch 素材目录，例如 material/longcat_batch/2026-06-12_xxx");

const manifestPath = path.join(batchDir, "manifest.json");
if (!fs.existsSync(manifestPath)) fail("找不到 " + manifestPath);
const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
const stem = manifest.stem || path.basename(batchDir);

const outDir = process.argv[3]
  ? path.resolve(process.argv[3])
  : path.resolve(TEMPLATE_DIR, "..", "projects", stem);

if (fs.existsSync(path.join(outDir, "index.html"))) fail("输出目录已存在 index.html，不覆盖: " + outDir);
fs.mkdirSync(outDir, { recursive: true });

// 1. 模版文件
fs.copyFileSync(path.join(TEMPLATE_DIR, "index.html"), path.join(outDir, "index.html"));
fs.cpSync(path.join(TEMPLATE_DIR, "assets"), path.join(outDir, "assets"), { recursive: true });
fs.copyFileSync(path.join(TEMPLATE_DIR, "README.md"), path.join(outDir, "TEMPLATE-README.md"));

// 2. 源视频
const stitched = path.join(batchDir, "longcat_stitched.mp4");
if (fs.existsSync(stitched)) {
  console.log("◆ 复制 longcat_stitched.mp4 -> video.mp4 (可能要几秒)…");
  fs.copyFileSync(stitched, path.join(outDir, "video.mp4"));
} else {
  console.warn("⚠ 没找到 longcat_stitched.mp4，请手动放入 video.mp4");
}

// 3. 拼接点
let t = 0;
const rows = [];
for (let i = 0; i < manifest.items.length; i++) {
  const it = manifest.items[i];
  const dur = (it.audio_duration_sec ?? it.silent_duration_sec ?? 0) + (it.pad_after_sec ?? 0);
  const start = t;
  t += dur;
  rows.push({ id: it.id, kind: it.kind, start, end: t });
}

const fmt = (n) => n.toFixed(2).padStart(8);
let md = `# ${stem} · 切片时间表\n\n来源: ${manifestPath}\n总时长: ${t.toFixed(3)}s\n\n`;
md += "| 片段 | 类型 | 开始 | 结束 |\n|---|---|---|---|\n";
for (const r of rows) md += `| ${r.id} | ${r.kind} | ${r.start.toFixed(2)} | ${r.end.toFixed(2)} |\n`;
md += "\n## 拼接点（需要全屏插卡覆盖）\n\n";
md += "插卡建议: data-start = 拼接点 - 1.4，data-duration ≈ 3.3\n\n";
for (let i = 0; i < rows.length - 1; i++) {
  const seam = rows[i].end;
  md += `- **${seam.toFixed(2)}s** — ${rows[i].id} → ${rows[i + 1].id}（插卡 data-start="${(seam - 1.4).toFixed(1)}" data-duration="3.3"）\n`;
}
md += `\n## 校验拼接点真实位置（manifest 与成片可能有零点几秒偏差）\n
\`\`\`bash
# 在某个拼接点 ±2s 内逐帧看亮度突变（YAVG 跳变即真实接缝）
ffmpeg -ss <seam-2> -t 4 -i video.mp4 -vf "signalstats,metadata=print:key=lavfi.signalstats.YAVG" -f null - 2>&1 | grep YAVG
\`\`\`\n`;

fs.writeFileSync(path.join(outDir, "seams.md"), md);

console.log(`\n◇ 项目已创建: ${outDir}
   - index.html        参考实现（按 TEMPLATE-README.md 清单替换内容）
   - video.mp4         源视频
   - seams.md          切片拼接点 + 插卡时间建议
   - assets/sfx/       音效

下一步:
   1. cd "${outDir}"
   2. npx hyperframes transcribe video.mp4 --language zh   # 生成 transcript.json
   3. 按 TEMPLATE-README.md 的清单改 index.html
   4. npx hyperframes lint . && npx hyperframes inspect .
   5. npx hyperframes preview .
`);
