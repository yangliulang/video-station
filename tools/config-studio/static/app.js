const $ = (id) => document.getElementById(id);

/**
 * 文本域随内容增高（有上限，超出后出现纵向滚动条）。
 * @param {HTMLTextAreaElement} el
 * @param {{ minHeightPx?: number, maxHeightPx?: number, rootDetails?: HTMLDetailsElement }} opts
 */
function wireTextareaAutoGrow(el, opts = {}) {
  if (!el || el.tagName !== "TEXTAREA") return;
  const minH = opts.minHeightPx != null ? opts.minHeightPx : 80;
  const maxH =
    opts.maxHeightPx != null
      ? opts.maxHeightPx
      : Math.max(480, Math.floor(window.innerHeight * 0.72));
  const run = () => {
    if (!el.isConnected) return;
    el.style.overflowY = "hidden";
    el.style.height = "auto";
    const sh = el.scrollHeight;
    const h = Math.min(Math.max(sh, minH), maxH);
    el.style.height = h + "px";
    el.style.overflowY = sh > maxH ? "auto" : "hidden";
  };
  el.addEventListener("input", run);
  el.addEventListener("focus", run);
  if (opts.rootDetails) {
    opts.rootDetails.addEventListener("toggle", () => {
      if (opts.rootDetails.open) requestAnimationFrame(run);
    });
  }
  let resizeTimer = 0;
  const onWinResize = () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(run, 120);
  };
  window.addEventListener("resize", onWinResize);
  requestAnimationFrame(() => requestAnimationFrame(run));
}

let currentPath = "";
let cfg = null;
let selectedSceneIdx = 0;

function updatePreviewPlaceholder() {
  const ph = $("previewPlaceholder");
  const v = $("player");
  if (!ph) return;
  const has =
    v &&
    v.getAttribute("src") &&
    String(v.getAttribute("src")).trim() !== "";
  ph.style.display = has ? "none" : "block";
}

/** 「渲染当前模版」旁：当前编辑的是第几镜 */
function updateRenderSceneHint() {
  const el = $("renderSceneHint");
  const btn = $("btnRenderTemplate");
  if (!el) return;
  if (!cfg || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    el.textContent =
      cfg && Array.isArray(cfg.scenes) && cfg.scenes.length === 0
        ? "当前模版暂无分镜（scenes 为空）。"
        : "请先加载含分镜的模版；渲染以磁盘上的模版为准。";
    if (btn) btn.title = "";
    return;
  }
  const i = Math.max(0, Math.min(selectedSceneIdx, cfg.scenes.length - 1));
  const n = i + 1;
  const total = cfg.scenes.length;
  const line = `当前编辑：分镜 ${n} / 共 ${total} 镜（左侧「当前编辑」与之一致；未保存请先「应用分镜并编辑」）。`;
  el.textContent = line;
  if (btn) {
    btn.title =
      "按磁盘上的模版文件跑全流程；与左侧「当前编辑」对应为第 " +
      n +
      " 镜（共 " +
      total +
      " 镜）。";
  }
}

function setPlayerSrc(relPath, bustCache) {
  const v = $("player");
  if (!v) return;
  if (!relPath || !String(relPath).trim()) {
    v.removeAttribute("src");
    updatePreviewPlaceholder();
    return;
  }
  let url =
    "/api/preview?path=" + encodeURIComponent(String(relPath).trim());
  if (bustCache) url += "&_=" + Date.now();
  v.src = url;
  updatePreviewPlaceholder();
}

/** 从内存 cfg.output_name 同步输入框并尝试加载预览。 */
function syncPreviewFromCfg(bustCache) {
  const inp = $("previewPath");
  if (!inp) return;
  const on =
    cfg && cfg.output_name != null ? String(cfg.output_name).trim() : "";
  inp.value = on;
  setPlayerSrc(on, bustCache);
}

let renderPollTimer = null;

function stopRenderPoll() {
  if (renderPollTimer) {
    clearInterval(renderPollTimer);
    renderPollTimer = null;
  }
}

function setRenderUiBusy(busy) {
  const ids = ["btnRenderTemplate", "btnStripContinueRenderFull"];
  for (const id of ids) {
    const b = $(id);
    if (b) b.disabled = !!busy;
  }
  const st = $("renderStatus");
  if (st && busy) st.textContent = "渲染进行中…";
}

async function pollRenderJob(jobId) {
  const box = $("renderLogBox");
  const st = $("renderStatus");
  let pollBusy = false;
  const tick = async () => {
    if (pollBusy) return;
    pollBusy = true;
    try {
      const j = await api("/api/jobs/" + encodeURIComponent(jobId));
      const lines = Array.isArray(j.log) ? j.log : [];
      if (box) {
        box.hidden = false;
        box.textContent = lines.join("\n");
        box.scrollTop = box.scrollHeight;
      }
      if (j.status === "done" || j.status === "error") {
        stopRenderPoll();
        setRenderUiBusy(false);
        const code = j.exit_code != null ? j.exit_code : "?";
        const tail = "\n---\n退出码: " + code;
        if (box) box.textContent = lines.join("\n") + tail;
        if (st) {
          st.textContent =
            j.status === "done" && j.exit_code === 0
              ? "渲染完成"
              : "渲染结束（有错误或非零退出码）";
        }
        if (j.status === "done" && j.exit_code === 0) {
          syncPreviewFromCfg(true);
        }
      }
    } catch (e) {
      stopRenderPoll();
      setRenderUiBusy(false);
      if (st) st.textContent = "轮询失败";
      if (box) {
        box.hidden = false;
        box.textContent += "\n" + (e && e.message ? e.message : e);
      }
    } finally {
      pollBusy = false;
    }
  };
  await tick();
  renderPollTimer = setInterval(tick, 800);
}

/** 删除所有分镜上的 render_continue，使全镜参与管线（不再跳过任一分镜）。 */
function stripRenderContinueFromAllScenes() {
  if (!cfg || !Array.isArray(cfg.scenes)) return;
  for (const sc of cfg.scenes) {
    if (sc && typeof sc === "object") delete sc.render_continue;
  }
}

/** 提交当前磁盘模版的全流程渲染任务（不弹确认）。 */
async function executeFullPipelineRender() {
  stopRenderPoll();
  const box = $("renderLogBox");
  const st = $("renderStatus");
  if (box) {
    box.hidden = false;
    box.textContent = "启动渲染…";
  }
  if (st) st.textContent = "提交渲染任务…";
  setRenderUiBusy(true);
  try {
    const res = await api("/api/render", {
      method: "POST",
      body: JSON.stringify({ template: currentPath, mode: "full" }),
    });
    const jobId = res && res.job_id ? res.job_id : null;
    if (!jobId) throw new Error("未返回 job_id");
    if (st) st.textContent = "渲染进行中…";
    await pollRenderJob(jobId);
  } catch (e) {
    stopRenderPoll();
    setRenderUiBusy(false);
    if (st) st.textContent = "无法启动渲染";
    if (box) {
      box.hidden = false;
      box.textContent = e && e.message ? e.message : String(e);
    }
  }
}

async function runRenderTemplate() {
  if (!currentPath || !String(currentPath).trim()) {
    alert("请先加载模版");
    return;
  }
  const pathLabel = String(currentPath).trim();
  const msg = `将按磁盘上的模版文件执行全流程渲染，耗时可能较长。\n\n模版：${pathLabel}\n\n未写入的编辑请先「应用分镜并编辑」。\n\n确定继续？`;
  if (!window.confirm(msg)) return;
  await executeFullPipelineRender();
}

/**
 * 去掉所有分镜的 render_continue 并写入模版，再全流程渲染（全镜参与管线）。
 * 与左侧「仅当前镜」保存逻辑不同：不会重新给其它镜写 render_continue。
 */
async function runStripContinueAndFullRender() {
  if (!currentPath || !String(currentPath).trim() || !cfg) {
    alert("请先加载模版");
    return;
  }
  const pathLabel = String(currentPath).trim();
  const msg =
    "将在写入磁盘前删除所有分镜中的 render_continue（全镜参与管线，不再跳过任一分镜），\n" +
    "并把当前编辑区内容一并保存，然后启动全流程渲染。\n\n" +
    "模版：" +
    pathLabel +
    "\n\n耗时可能较长。确定继续？";
  if (!window.confirm(msg)) return;
  try {
    collectCurrentSceneFromEditor();
    stripRenderContinueFromAllScenes();
    await persistTemplate({
      silent: true,
      applyRenderContinueSelection: false,
    });
    renderSingleSceneEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  await executeFullPipelineRender();
}

async function api(path, opt = {}) {
  const r = await fetch(path, {
    headers: { "Content-Type": "application/json", ...opt.headers },
    ...opt,
  });
  if (!r.ok) {
    const t = await r.text();
    throw new Error(t || r.statusText);
  }
  const ct = r.headers.get("content-type") || "";
  if (ct.includes("application/json")) return r.json();
  return r.text();
}

/**
 * 仅当前选中的分镜参与渲染：其余分镜一律 render_continue=true（跳过本镜渲染）。
 * 当前选中分镜不写该键（与管线「未写则渲染」一致）。
 */
function applyRenderContinueForSelection() {
  if (!cfg || !Array.isArray(cfg.scenes)) return;
  const n = cfg.scenes.length;
  for (let i = 0; i < n; i++) {
    const sc = cfg.scenes[i];
    if (!sc || typeof sc !== "object") continue;
    if (i === selectedSceneIdx) {
      delete sc.render_continue;
    } else {
      sc.render_continue = true;
    }
  }
}

function collectCurrentSceneFromEditor() {
  if (!cfg || !Array.isArray(cfg.scenes)) return;
  const row = document.querySelector("#sceneEditor .scene-row");
  if (!row) return;
  const i = selectedSceneIdx;
  if (i < 0 || i >= cfg.scenes.length) return;
  const o = cfg.scenes[i];
  if (!o || typeof o !== "object") return;
  /** 就地写入，勿 `cfg.scenes[i] = { ... }` 浅拷贝替换整镜，否则会丢掉或未带上 `hotwords[]` 等嵌套数据。 */
  o.text = row.querySelector(".scene-text")?.value ?? "";
  const gapEl = row.querySelector(".scene-gap");
  const gap =
    gapEl && gapEl.value !== "" ? parseFloat(gapEl.value) : undefined;
  const brRaw = row.querySelector(".scene-bridge-json")?.value?.trim();
  if (gap !== undefined && !Number.isNaN(gap)) o.gap_after_sec = gap;
  else delete o.gap_after_sec;
  if (brRaw) {
    try {
      o.bridge_after = JSON.parse(brRaw);
    } catch (e) {
      throw new Error("bridge_after JSON 无效：" + (e && e.message));
    }
  } else {
    delete o.bridge_after;
  }
}

/** 与 scripts/common/hook_markers.py 中正文标记一致 */
const HOOK_ID_IN_TEXT_RE = /<hook\s+id\s*=\s*['"]([^'"]+)['"]/gi;

function escapeRegExp(s) {
  return String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function collectHookIdsFromText(text) {
  const out = [];
  const seen = new Set();
  let m;
  const re = new RegExp(HOOK_ID_IN_TEXT_RE.source, "gi");
  while ((m = re.exec(String(text || "")))) {
    const id = m[1].trim();
    if (id && !seen.has(id)) {
      seen.add(id);
      out.push(id);
    }
  }
  return out;
}

function nextHookIdForSceneText(text, sc) {
  const used = new Set(collectHookIdsFromText(text));
  const ho = sc && sc.hooks && typeof sc.hooks === "object" ? sc.hooks : {};
  Object.keys(ho).forEach((k) => used.add(k));
  let n = 1;
  while (used.has(`hook_${n}`)) n += 1;
  return `hook_${n}`;
}

function getMergedHookCfg(sceneIdx, hid) {
  const rd =
    cfg &&
    cfg.hooks_defaults &&
    typeof cfg.hooks_defaults === "object"
      ? cfg.hooks_defaults[hid]
      : null;
  const sc = cfg.scenes[sceneIdx];
  const sh =
    sc && sc.hooks && typeof sc.hooks === "object" ? sc.hooks[hid] : null;
  const a = rd && typeof rd === "object" ? { ...rd } : {};
  const b = sh && typeof sh === "object" ? { ...sh } : {};
  return { ...a, ...b };
}

function removeHookMarkersForId(text, id) {
  const esc = escapeRegExp(id);
  const re = new RegExp(
    `<hook\\s+id\\s*=\\s*['"]${esc}['"]\\s*>[\\s\\S]*?<\\/hook\\s*>`,
    "gi"
  );
  return String(text || "").replace(re, "");
}

/** 与 scripts/common/hook_markers.strip_hook_markers 一致：去掉全部 &lt;hook&gt; 块 */
function stripAllHookMarkersFromText(text) {
  return String(text || "").replace(
    /<hook\s+id\s*=\s*['"][^'"]+['"]\s*>[\s\S]*?<\/hook\s*>/gi,
    ""
  );
}

async function clearSceneHotwordsConfirm(sceneIdx) {
  alert(
    "提醒：将删除本分镜 hotwords[] 中的全部条目，并立即保存到模版文件。\n口播正文不会改动。"
  );
  if (!confirm("最后确认：确定一键清除本分镜全部热词吗？")) {
    return;
  }
  if (!cfg || sceneIdx < 0 || sceneIdx >= cfg.scenes.length) return;
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const sc = cfg.scenes[sceneIdx];
  delete sc.hotwords;
  const hwDlg = $("hwDlg");
  if (hwDlg && hwDlg.open) hwDlg.close();
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  renderSingleSceneEditor();
}

async function clearSceneHooksConfirm(sceneIdx) {
  alert(
    "提醒：将删除本分镜 hooks 配置，并从口播正文中移除全部 <hook>…</hook> 标记，随后保存到模版。"
  );
  if (!confirm("最后确认：确定一键清除本分镜全部钩子吗？")) {
    return;
  }
  if (!cfg || sceneIdx < 0 || sceneIdx >= cfg.scenes.length) return;
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const sc = cfg.scenes[sceneIdx];
  sc.text = stripAllHookMarkersFromText(
    sc.text != null ? String(sc.text) : ""
  );
  delete sc.hooks;
  const hmDlg = $("hookMgrDlg");
  const hiDlg = $("hookInsertDlg");
  if (hmDlg && hmDlg.open) hmDlg.close();
  if (hiDlg && hiDlg.open) hiDlg.close();
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  renderSingleSceneEditor();
}

/** 取正文中某 id 对应的首个 &lt;hook&gt;…&lt;/hook&gt; 内层文案（无则空串） */
function extractHookInnerById(text, id) {
  const esc = escapeRegExp(id);
  const re = new RegExp(
    `<hook\\s+id\\s*=\\s*['"]${esc}['"]\\s*>([\\s\\S]*?)<\\/hook\\s*>`,
    "i"
  );
  const m = re.exec(String(text || ""));
  return m ? m[1] : "";
}

function formatHookMgrOptionLabel(id, innerRaw) {
  const oneLine = String(innerRaw || "")
    .replace(/\s+/g, " ")
    .trim();
  if (!oneLine) {
    return id + " — （正文无此 hook 标记或钩内为空）";
  }
  const max = 56;
  const short =
    oneLine.length > max ? oneLine.slice(0, max) + "…" : oneLine;
  return id + " — " + short;
}

let hookInsertTa = null;
let hookInsertSceneIdx = -1;
let hookMgrSceneIdx = -1;

function getHookInsertKind() {
  const el = document.querySelector('input[name="hookInsertKind"]:checked');
  return el && el.value === "text" ? "text" : "media";
}

/** 根据扩展名写入 hooks 的 video 或 image 键 */
function hookMediaFieldKeyFromPath(p) {
  const s = String(p || "")
    .trim()
    .toLowerCase();
  if (!s) return "video";
  if (/\.(png|jpe?g|gif|webp|bmp|tif|tiff)$/.test(s)) return "image";
  return "video";
}

function syncHookInsertKindUI() {
  const kind = getHookInsertKind();
  const isText = kind === "text";
  const rowMedia = $("hookInsertRowMedia");
  const lbl = $("hookInsertInnerLbl");
  const hintT = $("hookInsertHintText");
  const hintM = $("hookInsertHintMedia");
  if (rowMedia) rowMedia.hidden = isText;
  if (lbl) {
    lbl.textContent = isText
      ? "叠层文案（必填；写入钩内，成片 drawtext）"
      : "钩内展示文案（可选；叠层画面以素材为准）";
  }
  if (hintT) hintT.hidden = !isText;
  if (hintM) hintM.hidden = isText;
}

/** 合并后的 hooks 配置推断管理窗「文案 / 素材」 */
function inferHookMgrKind(m) {
  if (!m || typeof m !== "object") return "media";
  const vk = (x) => x != null && String(x).trim() !== "";
  if (vk(m.video) || vk(m.path) || vk(m.image) || vk(m.img)) return "media";
  return "text";
}

function getHookMgrKind() {
  const el = document.querySelector('input[name="hookMgrKind"]:checked');
  return el && el.value === "text" ? "text" : "media";
}

function syncHookMgrKindUI() {
  const kind = getHookMgrKind();
  const bt = $("hookMgrBlockText");
  const bm = $("hookMgrBlockMedia");
  if (bt) bt.hidden = kind !== "text";
  if (bm) bm.hidden = kind !== "media";
}

function syncHookMgrMsModeUI() {
  const mode =
    document.querySelector('input[name="hookMgrMsMode"]:checked')?.value ||
    "scale";
  const rs = $("hookMgrRowMsScale");
  const rw = $("hookMgrRowMsWh");
  if (rs) rs.hidden = mode !== "scale";
  if (rw) rw.hidden = mode !== "wh";
}

function openHookInsertDialog(ta, sceneIdx) {
  if (!cfg || !ta || sceneIdx < 0) return;
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  hookInsertTa = ta;
  hookInsertSceneIdx = sceneIdx;
  const sc = cfg.scenes[sceneIdx];
  const idInp = $("hookInsertId");
  const innerInp = $("hookInsertInner");
  const mediaR = document.querySelector(
    'input[name="hookInsertKind"][value="media"]'
  );
  if (mediaR) mediaR.checked = true;
  const vidInp = $("hookInsertVideo");
  const scaleInp = $("hookInsertScale");
  if (vidInp) vidInp.value = "";
  if (scaleInp) scaleInp.value = "";
  if (idInp) idInp.value = nextHookIdForSceneText(ta.value, sc);
  const ss = ta.selectionStart;
  const se = ta.selectionEnd;
  if (innerInp) innerInp.value = ss !== se ? ta.value.slice(ss, se) : "";
  syncHookInsertKindUI();
  const dlg = $("hookInsertDlg");
  if (dlg && typeof dlg.showModal === "function") dlg.showModal();
  else alert("当前浏览器不支持 dialog。");
}

async function commitHookInsert() {
  const ta = hookInsertTa;
  const sceneIdx = hookInsertSceneIdx;
  const dlg = $("hookInsertDlg");
  if (!ta || sceneIdx < 0 || !cfg) {
    if (dlg) dlg.close();
    return;
  }
  const kind = getHookInsertKind();
  const id = ($("hookInsertId") && $("hookInsertId").value || "").trim();
  if (!/^[_a-zA-Z][_a-zA-Z0-9]*$/.test(id)) {
    alert("钩子 id 须为字母、数字或下划线，且不以数字开头。");
    return;
  }
  let inner = ($("hookInsertInner") && $("hookInsertInner").value) || "";
  if (/<\/hook/i.test(inner)) {
    alert("钩内文案不能包含 </hook。");
    return;
  }
  if (kind === "text" && !String(inner).trim()) {
    alert("纯文案叠层须填写叠层文案；若只需叠素材请选「图/视频素材」。");
    return;
  }
  const ss = ta.selectionStart;
  const se = ta.selectionEnd;
  const tag = `<hook id='${id}'>${inner}</hook>`;
  const v = ta.value;
  ta.value = v.slice(0, ss) + tag + v.slice(se);
  const pos = ss + tag.length;
  ta.setSelectionRange(pos, pos);
  ta.dispatchEvent(new Event("input", { bubbles: true }));
  const sc = cfg.scenes[sceneIdx];
  if (!sc.hooks || typeof sc.hooks !== "object") sc.hooks = {};
  if (!sc.hooks[id]) {
    if (kind === "text") {
      sc.hooks[id] = {};
    } else {
      const pathRaw =
        ($("hookInsertVideo") && $("hookInsertVideo").value || "").trim();
      /** 钩子素材路径：整段可编辑，不与热词「素材根」拼接 */
      const pathFinal = pathRaw;
      const scaleRaw =
        ($("hookInsertScale") && $("hookInsertScale").value) || "";
      const scale = scaleRaw === "" ? 100 : parseFloat(scaleRaw);
      const mediaKey = hookMediaFieldKeyFromPath(pathFinal);
      const o = {
        media_size: {
          scale: Number.isNaN(scale) ? 100 : scale,
        },
      };
      if (pathFinal) {
        o[mediaKey] = pathFinal;
      } else {
        o.video = "";
      }
      sc.hooks[id] = o;
    }
  }
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  if (dlg) dlg.close();
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
  }
}

function fillHookMgrForm(sceneIdx, hid) {
  const clearIds = [
    "hookMgrVideo",
    "hookMgrScale",
    "hookMgrLowVol",
    "hookMgrText",
    "hookMgrDurationSec",
    "hookMgrFontSize",
    "hookMgrY",
    "hookMgrMsW",
    "hookMgrMsH",
  ];
  if (!hid) {
    clearIds.forEach((id) => {
      const el = $(id);
      if (el) el.value = "";
    });
    const mx = $("hookMgrMixin");
    const cl = $("hookMgrClearHw");
    const mv = $("hookMgrMuteVideo");
    const kb = $("hookMgrKeepBgm");
    if (mx) mx.checked = false;
    if (cl) cl.checked = false;
    if (mv) mv.checked = false;
    if (kb) kb.checked = false;
    const mediaR = document.querySelector(
      'input[name="hookMgrKind"][value="media"]'
    );
    if (mediaR) mediaR.checked = true;
    const scaleM = document.querySelector(
      'input[name="hookMgrMsMode"][value="scale"]'
    );
    if (scaleM) scaleM.checked = true;
    syncHookMgrKindUI();
    syncHookMgrMsModeUI();
    return;
  }
  const m = getMergedHookCfg(sceneIdx, hid);
  const kind = inferHookMgrKind(m);
  const kindEl = document.querySelector(
    `input[name="hookMgrKind"][value="${kind}"]`
  );
  if (kindEl) kindEl.checked = true;

  const tt = $("hookMgrText");
  if (tt) tt.value = m.text != null ? String(m.text) : "";
  const du = $("hookMgrDurationSec");
  if (du) {
    const d = m.duration_sec;
    du.value =
      d != null && d !== "" && !Number.isNaN(Number(d)) ? String(d) : "";
  }
  const fs = $("hookMgrFontSize");
  if (fs) {
    const x = m.font_size;
    fs.value =
      x != null && x !== "" && !Number.isNaN(Number(x)) ? String(x) : "";
  }
  const yy = $("hookMgrY");
  if (yy) yy.value = m.y != null ? String(m.y) : "";

  const ms = m.media_size && typeof m.media_size === "object" ? m.media_size : {};
  const pw = ms.width;
  const ph = ms.height;
  const hasW = pw != null && !Number.isNaN(Number(pw)) && Number(pw) > 0;
  const hasH = ph != null && !Number.isNaN(Number(ph)) && Number(ph) > 0;
  if (hasW || hasH) {
    const whM = document.querySelector(
      'input[name="hookMgrMsMode"][value="wh"]'
    );
    if (whM) whM.checked = true;
    const mw = $("hookMgrMsW");
    const mh = $("hookMgrMsH");
    if (mw) mw.value = hasW ? String(pw) : "";
    if (mh) mh.value = hasH ? String(ph) : "";
    const sc = $("hookMgrScale");
    if (sc) sc.value = "";
  } else {
    const scM = document.querySelector(
      'input[name="hookMgrMsMode"][value="scale"]'
    );
    if (scM) scM.checked = true;
    const mw = $("hookMgrMsW");
    const mh = $("hookMgrMsH");
    if (mw) mw.value = "";
    if (mh) mh.value = "";
    const sc = $("hookMgrScale");
    if (sc)
      sc.value =
        ms.scale != null && !Number.isNaN(Number(ms.scale))
          ? String(ms.scale)
          : "";
  }

  const v = $("hookMgrVideo");
  const lv = $("hookMgrLowVol");
  const mx = $("hookMgrMixin");
  const cl = $("hookMgrClearHw");
  const mv = $("hookMgrMuteVideo");
  const kb = $("hookMgrKeepBgm");
  if (v) {
    const vs =
      m.video != null && String(m.video).trim() !== ""
        ? String(m.video)
        : "";
    const is =
      m.image != null && String(m.image).trim() !== ""
        ? String(m.image)
        : m.img != null && String(m.img).trim() !== ""
          ? String(m.img)
          : "";
    const pk =
      m.path != null && String(m.path).trim() !== ""
        ? String(m.path)
        : "";
    const full = (vs || is || pk).trim();
    v.value = full;
  }
  if (lv) {
    const x = m.low_volume;
    lv.value =
      x != null && !Number.isNaN(Number(x)) ? String(x) : "";
  }
  if (mx) mx.checked = !!m.is_mixin_timeline;
  if (cl) cl.checked = !!m.is_clear_before_hotwords;
  if (mv) mv.checked = !!m.mute_video;
  if (kb) kb.checked = m.is_mute_bgm === false;

  syncHookMgrKindUI();
  syncHookMgrMsModeUI();
}

function openHookManageDialog(sceneIdx) {
  if (!cfg || sceneIdx < 0) return;
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  hookMgrSceneIdx = sceneIdx;
  const sc = cfg.scenes[sceneIdx];
  const text = sc.text != null ? String(sc.text) : "";
  const fromText = collectHookIdsFromText(text);
  const fromObj =
    sc.hooks && typeof sc.hooks === "object" ? Object.keys(sc.hooks) : [];
  const all = new Set([...fromText, ...fromObj]);
  const ids = [...all].sort();
  const sel = $("hookMgrSelect");
  if (!sel) return;
  sel.innerHTML = "";
  if (ids.length === 0) {
    const o = document.createElement("option");
    o.value = "";
    o.textContent = "（正文中暂无 hook 标记，请先插入）";
    sel.appendChild(o);
    fillHookMgrForm(sceneIdx, "");
  } else {
    ids.forEach((id) => {
      const o = document.createElement("option");
      o.value = id;
      o.textContent = formatHookMgrOptionLabel(
        id,
        extractHookInnerById(text, id)
      );
      sel.appendChild(o);
    });
    sel.value = ids[0];
    fillHookMgrForm(sceneIdx, ids[0]);
  }
  sel.onchange = () => {
    const hid = sel.value;
    if (hid) fillHookMgrForm(sceneIdx, hid);
  };
  const dlg = $("hookMgrDlg");
  if (dlg && typeof dlg.showModal === "function") dlg.showModal();
  else alert("当前浏览器不支持 dialog。");
}

async function commitHookMgrSave() {
  const sceneIdx = hookMgrSceneIdx;
  const sel = $("hookMgrSelect");
  if (!cfg || sceneIdx < 0 || !sel || !sel.value) {
    alert("请选择要保存的钩子 id。");
    return;
  }
  const hid = sel.value;
  const sc = cfg.scenes[sceneIdx];
  if (!sc.hooks || typeof sc.hooks !== "object") sc.hooks = {};

  if (getHookMgrKind() === "text") {
    const o = {};
    const tx = ($("hookMgrText") && $("hookMgrText").value || "").trim();
    if (tx) o.text = tx;
    const ds = ($("hookMgrDurationSec") && $("hookMgrDurationSec").value || "").trim();
    if (ds !== "") {
      const x = parseFloat(ds);
      if (!Number.isNaN(x)) o.duration_sec = x;
    }
    const fs = ($("hookMgrFontSize") && $("hookMgrFontSize").value || "").trim();
    if (fs !== "") {
      const x = parseInt(fs, 10);
      if (!Number.isNaN(x)) o.font_size = x;
    }
    const yv = ($("hookMgrY") && $("hookMgrY").value || "").trim();
    if (yv) o.y = yv;
    if ($("hookMgrClearHw") && $("hookMgrClearHw").checked) {
      o.is_clear_before_hotwords = true;
    }
    sc.hooks[hid] = o;
  } else {
    const msMode =
      document.querySelector('input[name="hookMgrMsMode"]:checked')?.value ||
      "scale";
    const o = {};
    if (msMode === "wh") {
      const wRaw = ($("hookMgrMsW") && $("hookMgrMsW").value || "").trim();
      const hRaw = ($("hookMgrMsH") && $("hookMgrMsH").value || "").trim();
      const w = parseFloat(wRaw);
      const h = parseFloat(hRaw);
      o.media_size = {};
      if (!Number.isNaN(w) && w > 0) o.media_size.width = w;
      if (!Number.isNaN(h) && h > 0) o.media_size.height = h;
      if (
        o.media_size.width == null &&
        o.media_size.height == null
      ) {
        const scaleRaw = ($("hookMgrScale") && $("hookMgrScale").value) || "";
        const scale = scaleRaw === "" ? 100 : parseFloat(scaleRaw);
        o.media_size = {
          scale: Number.isNaN(scale) ? 100 : scale,
        };
      }
    } else {
      const scaleRaw = ($("hookMgrScale") && $("hookMgrScale").value) || "";
      const scale = scaleRaw === "" ? 100 : parseFloat(scaleRaw);
      o.media_size = {
        scale: Number.isNaN(scale) ? 100 : scale,
      };
    }
    const pathRaw = (($("hookMgrVideo") && $("hookMgrVideo").value) || "").trim();
    /** 钩子路径：以输入框为准整段保存，不与热词素材根拼接 */
    const pathFinal = pathRaw;
    if (pathFinal) {
      o[hookMediaFieldKeyFromPath(pathFinal)] = pathFinal;
    } else {
      o.video = "";
    }
    const lvRaw = ($("hookMgrLowVol") && $("hookMgrLowVol").value) || "";
    if (lvRaw.trim() !== "") {
      const lv = parseFloat(lvRaw);
      if (!Number.isNaN(lv)) o.low_volume = lv;
    }
    if ($("hookMgrMuteVideo") && $("hookMgrMuteVideo").checked) {
      o.mute_video = true;
    }
    if ($("hookMgrMixin") && $("hookMgrMixin").checked) {
      o.is_mixin_timeline = true;
    }
    if ($("hookMgrKeepBgm") && $("hookMgrKeepBgm").checked) {
      o.is_mute_bgm = false;
    }
    if ($("hookMgrClearHw") && $("hookMgrClearHw").checked) {
      o.is_clear_before_hotwords = true;
    }
    sc.hooks[hid] = o;
  }
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const dlg = $("hookMgrDlg");
  if (dlg) dlg.close();
}

async function commitHookDelete() {
  const sceneIdx = hookMgrSceneIdx;
  const sel = $("hookMgrSelect");
  if (!cfg || sceneIdx < 0 || !sel || !sel.value) return;
  const hid = sel.value;
  if (
    !confirm(
      "确定从正文移除 &lt;hook id='" +
        hid +
        "'&gt;…&lt;/hook&gt; 并删除本分镜 hooks." +
        hid +
        " ？"
    )
  ) {
    return;
  }
  const sc = cfg.scenes[sceneIdx];
  sc.text = removeHookMarkersForId(sc.text != null ? String(sc.text) : "", hid);
  if (sc.hooks && typeof sc.hooks === "object") {
    delete sc.hooks[hid];
  }
  const dlg = $("hookMgrDlg");
  if (dlg) dlg.close();
  /** 必须先重绘口播框：否则 persist 里的 collect 会用旧 textarea 覆盖已去钩的 sc.text */
  renderSingleSceneEditor();
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }
}

function normHw(s) {
  return String(s || "")
    .replace(/\s+/g, "")
    .toLowerCase();
}

function findHotwordIndex(hotwords, selected) {
  if (!selected || !Array.isArray(hotwords)) return -1;
  const s = selected.trim();
  if (!s) return -1;
  const n = normHw(s);
  for (let j = 0; j < hotwords.length; j++) {
    const hw = hotwords[j];
    if (!hw || typeof hw !== "object") continue;
    const sm = String(hw.subtitle_match != null ? hw.subtitle_match : "");
    const tx = String(hw.text != null ? hw.text : "");
    if (s === sm.trim() || s === tx.trim()) return j;
    if (n && (n === normHw(sm) || n === normHw(tx))) return j;
  }
  return -1;
}

function makeTemplateHotword(phrase) {
  const t = String(phrase || "").trim();
  return {
    text: t,
    subtitle_match: t,
    duration_sec: 0.78,
    sfx_max_duration_sec: 0.32,
  };
}

/** 与热词编辑表单字段一致；其余键走「其他字段」JSON。参见 docs/pipeline_scene_template.usage.md §17。 */
const HW_KNOWN_KEYS = new Set([
  "text",
  "subtitle_match",
  "duration_sec",
  "offset_sec",
  "subtitle_match_occurrence",
  "timing_mode",
  "layout",
  "enter_preset",
  "enter_duration_sec",
  "font_size",
  "uniform_font_size",
  "font_color",
  "ink_color",
  "border_w",
  "paper_slip",
  "paper_fill_alpha",
  "paper_rotation_deg_max",
  "randomize_visual",
  "sfx",
  "sfx_gain_db",
  "sfx_max_duration_sec",
  "media",
  "media_fill_canvas",
  "media_placement",
  "center_media_max_w_px",
  "center_media_max_h_px",
  "t_in_sec",
  "t_out_sec",
  "x",
  "y",
  "media_group",
]);

function hotwordExtraFromItem(item) {
  const extra = {};
  if (!item || typeof item !== "object") return extra;
  for (const [k, val] of Object.entries(item)) {
    if (HW_KNOWN_KEYS.has(k)) continue;
    extra[k] = val;
  }
  return extra;
}

function getHwKindFromUI() {
  const r = document.querySelector('#hwDlgForm input[name="hwKind"]:checked');
  return r && r.value ? r.value : "text";
}

function inferHotwordKind(item) {
  if (!item || typeof item !== "object") return "text";
  const mg = item.media_group;
  if (Array.isArray(mg) && mg.length > 0) {
    const any = mg.some((x) => {
      if (typeof x === "string") return String(x).trim() !== "";
      if (x && typeof x === "object") {
        return !!String(x.path || x.media || x.image || x.video || "").trim();
      }
      return false;
    });
    if (any) return "media_group";
  }
  if (item.media && String(item.media).trim()) return "media";
  if (item.image && String(item.image).trim()) return "media";
  if (item.video && String(item.video).trim()) return "media";
  return "text";
}

function updateHwKindContextHint(kind) {
  const el = $("hwKindContextHint");
  if (!el) return;
  const lines = {
    text:
      "当前：文字条 — 仅编辑「文案 + 布局与样式」；下方不显示画中素材与素材目录。",
    media:
      "当前：单条画中素材 — 仅编辑 media 路径与画中选项；不显示文字条布局与多格列表。",
    media_group:
      "当前：多格素材 — 仅编辑 media_group 各格；不显示单条 media 与文字条布局。",
  };
  el.textContent = lines[kind] || "";
}

function setHwKindUI(kind) {
  document.querySelectorAll('#hwDlgForm input[name="hwKind"]').forEach((r) => {
    r.checked = r.value === kind;
  });
  document.querySelectorAll("#hwDlgForm .hw-panel[data-hwf-mode]").forEach((panel) => {
    const m = panel.getAttribute("data-hwf-mode");
    const show =
      m === "text" || m === "text_layout"
        ? kind === "text"
        : m === kind;
    panel.hidden = !show;
    panel.classList.toggle("hw-panel--hidden", !show);
  });
  const matFs = $("hwMaterialBaseFs");
  if (matFs) {
    const showMat = kind === "media" || kind === "media_group";
    matFs.hidden = !showMat;
    matFs.classList.toggle("hw-panel--hidden", !showMat);
  }
  updateHwKindContextHint(kind);
  refreshHotwordSfxFieldsetVisibility();
}

function wireHwKindRadios() {
  document.querySelectorAll('#hwDlgForm input[name="hwKind"]').forEach((r) => {
    r.addEventListener("change", () => {
      if (r.checked) setHwKindUI(r.value);
    });
  });
}

function collectMediaGroupFromUI() {
  const list = $("hwMediaGroupList");
  if (!list) return [];
  const base = getMaterialBaseFromUi();
  const out = [];
  list.querySelectorAll(".hw-mg-row").forEach((row) => {
    const rawPath = row.querySelector(".hw-mg-path")?.value?.trim() ?? "";
    const sm = row.querySelector(".hw-mg-sm")?.value?.trim() ?? "";
    const path = materialJoin(base, rawPath);
    if (!path) return;
    const o = { path };
    if (sm) o.subtitle_match = sm;
    out.push(o);
  });
  return out;
}

function addMediaGroupRow(path, sm) {
  const list = $("hwMediaGroupList");
  if (!list) return;
  const row = document.createElement("div");
  row.className = "hw-mg-row";
  const inner = document.createElement("div");
  inner.className = "hw-mg-row-inner";

  const labPath = document.createElement("label");
  labPath.className = "hw-fld";
  labPath.innerHTML =
    '<span class="hw-lbl">素材路径 <code>path</code> / <code>media</code></span>';
  const pathRow = document.createElement("div");
  pathRow.className = "hw-media-path-row";
  const inpPath = document.createElement("input");
  inpPath.type = "text";
  inpPath.className = "hw-mg-path";
  inpPath.spellcheck = false;
  inpPath.placeholder = "相对素材根，或完整相对路径";
  inpPath.value = path != null ? String(path) : "";
  const btnBr = document.createElement("button");
  btnBr.type = "button";
  btnBr.className = "btn-mini hw-mg-browse";
  btnBr.textContent = "浏览…";
  const inpFile = document.createElement("input");
  inpFile.type = "file";
  inpFile.className = "hw-mg-file hw-media-file-input";
  inpFile.accept = "image/*,video/*,.webp,.gif,.mkv,.mov";
  inpFile.tabIndex = -1;
  pathRow.appendChild(inpPath);
  pathRow.appendChild(btnBr);
  pathRow.appendChild(inpFile);
  labPath.appendChild(pathRow);

  const labSm = document.createElement("label");
  labSm.className = "hw-fld";
  const spSm = document.createElement("span");
  spSm.className = "hw-lbl";
  spSm.innerHTML = "本格匹配 <code>subtitle_match</code>（可选）";
  const inpSm = document.createElement("input");
  inpSm.type = "text";
  inpSm.className = "hw-mg-sm";
  inpSm.spellcheck = false;
  inpSm.value = sm != null ? String(sm) : "";
  labSm.appendChild(spSm);
  labSm.appendChild(inpSm);

  const btnDel = document.createElement("button");
  btnDel.type = "button";
  btnDel.className = "btn-mini hw-mg-del";
  btnDel.textContent = "删除本格";

  inner.appendChild(labPath);
  inner.appendChild(labSm);
  inner.appendChild(btnDel);
  row.appendChild(inner);
  list.appendChild(row);

  btnBr.addEventListener("click", () => inpFile.click());
  inpFile.addEventListener("change", () => {
    const f = inpFile.files && inpFile.files[0];
    if (!f) return;
    let rel = "";
    if (f.webkitRelativePath && String(f.webkitRelativePath).trim()) {
      rel = String(f.webkitRelativePath).replace(/\\/g, "/");
    } else {
      rel = f.name;
    }
    inpPath.value = rel;
    inpFile.value = "";
  });
  btnDel.addEventListener("click", () => {
    row.remove();
    if (!list.querySelector(".hw-mg-row")) {
      addMediaGroupRow("", "");
    }
  });
}

function renderMediaGroupList(arr, stripBaseOpt) {
  const list = $("hwMediaGroupList");
  if (!list) return;
  list.replaceChildren();
  const raw = Array.isArray(arr) ? arr : [];
  const stripB =
    stripBaseOpt != null ? trimMaterialSlashes(stripBaseOpt) : "";
  if (raw.length === 0) {
    addMediaGroupRow("", "");
    return;
  }
  raw.forEach((el) => {
    if (typeof el === "string" && el.trim()) {
      let p = el.trim();
      if (stripB) p = stripMaterialBasePrefix(p, stripB);
      addMediaGroupRow(p, "");
    } else if (el && typeof el === "object") {
      let p = String(
        el.path || el.media || el.image || el.video || ""
      ).trim();
      const sm = String(el.subtitle_match || "").trim();
      if (stripB) p = stripMaterialBasePrefix(p, stripB);
      if (p) addMediaGroupRow(p, sm);
    }
  });
  if (!list.querySelector(".hw-mg-row")) {
    addMediaGroupRow("", "");
  }
}

function wireMediaGroupAdd() {
  const b = $("hwGroupAdd");
  if (b) {
    b.addEventListener("click", () => addMediaGroupRow("", ""));
  }
}

const CS_MATERIAL_BASE_KEY = "videoWorkCsMaterialBase";

function trimMaterialSlashes(s) {
  return String(s || "")
    .trim()
    .replace(/\\/g, "/")
    .replace(/^\/+|\/+$/g, "");
}

function stripMaterialBasePrefix(full, base) {
  const f = trimMaterialSlashes(full);
  const b = trimMaterialSlashes(base);
  if (!f) return "";
  if (!b) return f;
  const pref = b + "/";
  if (f === b) return "";
  if (f.startsWith(pref)) return f.slice(pref.length);
  return f;
}

/** 根路径 + 相对路径 → 写入模版的相对 video-work 路径；若后者已是完整前缀则原样返回。 */
function materialJoin(base, rel) {
  const b = trimMaterialSlashes(base);
  const r = trimMaterialSlashes(rel);
  if (!r) return "";
  if (!b) return r;
  if (r === b || r.startsWith(b + "/")) return r;
  return b + "/" + r;
}

function getMaterialBaseFromUi() {
  const el = $("hwf_material_base");
  return el && el.value != null ? trimMaterialSlashes(el.value) : "";
}

function wireMaterialBaseField() {
  const el = $("hwf_material_base");
  if (!el) return;
  try {
    const v = localStorage.getItem(CS_MATERIAL_BASE_KEY);
    if (v != null) el.value = v;
  } catch (e) {
    /* ignore */
  }
  const save = () => {
    try {
      localStorage.setItem(CS_MATERIAL_BASE_KEY, String(el.value).trim());
    } catch (e) {
      /* ignore */
    }
  };
  el.addEventListener("change", save);
  el.addEventListener("blur", save);
}

function applyMaterialBaseStripToForm(merged) {
  const base = getMaterialBaseFromUi();
  const m = $("hwf_media");
  if (!m || !merged || typeof merged !== "object") return;
  const med = merged.media;
  if (med != null && String(med).trim()) {
    m.value = stripMaterialBasePrefix(String(med).trim(), base);
  }
}

/**
 * 是否与管线 parse_hotword_sfx_events 首段 `continue` 一致：无 text、画中素材、铺满等 → 不叠热词 sfx。
 * 此时隐藏音效编辑区；保存时剔除 sfx 相关键。
 */
function shouldShowHotwordSfxFieldset() {
  const kind = getHwKindFromUI();
  const textTrim = (($("hwf_text") && $("hwf_text").value) || "").trim();
  if (textTrim) return true;
  if (kind === "text") return true;
  const pl = (($("hwf_media_placement") || {}).value || "").trim().toLowerCase();
  const leftStack =
    pl === "left_stack" || pl === "left" || pl === "stack";
  if (kind === "media") {
    const fill =
      $("hwf_media_fill_canvas") && $("hwf_media_fill_canvas").checked;
    return !(fill && !leftStack);
  }
  if (kind === "media_group") {
    const fill =
      $("hwf_group_media_fill_canvas") &&
      $("hwf_group_media_fill_canvas").checked;
    return !fill;
  }
  return true;
}

function refreshHotwordSfxFieldsetVisibility() {
  const fs = $("hwSfxFieldset");
  if (!fs) return;
  const show = shouldShowHotwordSfxFieldset();
  fs.hidden = !show;
  fs.setAttribute("aria-hidden", show ? "false" : "true");
}

function wireHotwordSfxFieldsetVisibility() {
  const go = () => refreshHotwordSfxFieldsetVisibility();
  const t = $("hwf_text");
  if (t) t.addEventListener("input", go);
  const mfc = $("hwf_media_fill_canvas");
  if (mfc) mfc.addEventListener("change", go);
  const gfc = $("hwf_group_media_fill_canvas");
  if (gfc) gfc.addEventListener("change", go);
  const mpl = $("hwf_media_placement");
  if (mpl) {
    mpl.addEventListener("input", go);
    mpl.addEventListener("change", go);
  }
}

function finalizeHotwordObject(merged, kind) {
  const o = { ...merged };
  delete o.image;
  delete o.video;
  if (kind === "text") {
    delete o.media;
    delete o.media_group;
  } else if (kind === "media") {
    delete o.media_group;
    if (!String(o.media || "").trim()) delete o.media;
    if (!String(o.text || "").trim()) delete o.text;
  } else if (kind === "media_group") {
    delete o.media;
    o.media_group = collectMediaGroupFromUI();
    if (!String(o.text || "").trim()) delete o.text;
  }
  return o;
}

/**
 * 与管线一致：根级 `hotwords_defaults` ∪ 本分镜 `hotwords_defaults`（分镜覆盖根级）。
 * 见 `merge_root_hotwords_defaults_into_scenes` + `merge_hotword_item`。
 */
function getEffectiveHotwordsDefaults(cfg, sceneIdx) {
  const root =
    cfg &&
    cfg.hotwords_defaults &&
    typeof cfg.hotwords_defaults === "object" &&
    !Array.isArray(cfg.hotwords_defaults)
      ? cfg.hotwords_defaults
      : {};
  const sc =
    cfg && cfg.scenes && cfg.scenes[sceneIdx] ? cfg.scenes[sceneIdx] : null;
  const sceneHw =
    sc &&
    sc.hotwords_defaults &&
    typeof sc.hotwords_defaults === "object" &&
    !Array.isArray(sc.hotwords_defaults)
      ? sc.hotwords_defaults
      : {};
  return { ...root, ...sceneHw };
}

function clearHwValidation() {
  const el = $("hwDlgValidation");
  if (!el) return;
  el.hidden = true;
  el.textContent = "";
}

function showHwValidation(errors) {
  const el = $("hwDlgValidation");
  if (!el) return;
  el.hidden = false;
  el.replaceChildren();
  const ul = document.createElement("ul");
  for (let i = 0; i < errors.length; i++) {
    const li = document.createElement("li");
    li.textContent = errors[i];
    ul.appendChild(li);
  }
  el.appendChild(ul);
}

function parseHotwordDlgExtraForValidation() {
  const raw = $("hwDlgJsonExtra");
  const t = raw && raw.value != null ? String(raw.value).trim() : "";
  if (!t) return { ok: true, obj: {} };
  try {
    const o = JSON.parse(t);
    if (typeof o !== "object" || o === null || Array.isArray(o)) {
      return { ok: false, obj: null, err: "须为 JSON 对象" };
    }
    return { ok: true, obj: o };
  } catch (e) {
    return { ok: false, obj: null, err: e && e.message ? String(e.message) : "解析失败" };
  }
}

/**
 * 按「本条类型」校验：text / media / media_group；duration_sec &gt; 0；需对齐时填 subtitle_match。
 */
function validateHotwordForm(kindOpt) {
  const errors = [];
  const kind = kindOpt != null ? kindOpt : getHwKindFromUI();
  const pr = parseHotwordDlgExtraForValidation();
  if (!pr.ok) {
    errors.push(
      "「其他字段」JSON 无效，请先修正：" + (pr.err || "无法解析")
    );
    return { ok: false, errors };
  }
  const text = ($("hwf_text") && $("hwf_text").value) || "";
  const sm = ($("hwf_subtitle_match") && $("hwf_subtitle_match").value) || "";
  const media = ($("hwf_media") && $("hwf_media").value) || "";
  const durRaw = ($("hwf_duration_sec") && $("hwf_duration_sec").value) || "";
  const textTrim = String(text).trim();
  const smTrim = String(sm).trim();
  const mediaTrim = String(media).trim();
  const durStr = String(durRaw).trim();
  if (durStr === "") {
    errors.push(
      "请填写「显示时长 duration_sec」（秒），须为大于 0 的数字。"
    );
  } else {
    const d = parseFloat(durStr);
    if (Number.isNaN(d) || d <= 0) {
      errors.push("「显示时长 duration_sec」须为大于 0 的数字。");
    }
  }
  if (kind === "text") {
    if (!textTrim) {
      errors.push("文字条模式下请填写「显示文案 text」。");
    }
    if (textTrim && !smTrim) {
      errors.push(
        "请填写「口播/字幕匹配串 subtitle_match」（可与正文一致）。"
      );
    }
  } else if (kind === "media") {
    const effective = materialJoin(getMaterialBaseFromUi(), mediaTrim);
    if (!trimMaterialSlashes(effective)) {
      errors.push("单条素材模式下请填写「素材路径 media」（或与素材根拼接后非空）。");
    }
    if (!smTrim) {
      errors.push(
        "请填写「口播/字幕匹配串 subtitle_match」（可与素材对齐）。"
      );
    }
  } else if (kind === "media_group") {
    const base = getMaterialBaseFromUi();
    const list = $("hwMediaGroupList");
    let n = 0;
    if (list) {
      list.querySelectorAll(".hw-mg-row").forEach((row) => {
        const raw = row.querySelector(".hw-mg-path")?.value?.trim() ?? "";
        if (trimMaterialSlashes(materialJoin(base, raw))) n += 1;
      });
    }
    if (n === 0) {
      errors.push("多格素材请至少添加一格并填写有效「素材路径」。");
    }
    if (!smTrim) {
      errors.push(
        "请填写「口播/字幕匹配串 subtitle_match」（用于整组时间对齐）。"
      );
    }
  }
  return { ok: errors.length === 0, errors };
}

/** 热词 / 钩子等：文本框 + 浏览 + 隐藏 file，与选区逻辑一致 */
function wireMediaPathPicker(textId, browseId, pickerId) {
  const pick = $(pickerId);
  const btn = $(browseId);
  const text = $(textId);
  if (btn && pick) {
    btn.addEventListener("click", () => pick.click());
  }
  if (pick && text) {
    pick.addEventListener("change", () => {
      const f = pick.files && pick.files[0];
      if (!f) return;
      let rel = "";
      if (f.webkitRelativePath && String(f.webkitRelativePath).trim()) {
        rel = String(f.webkitRelativePath).replace(/\\/g, "/");
      } else {
        rel = f.name;
      }
      text.value = rel;
      pick.value = "";
    });
  }
}

function wireHotwordMediaFilePicker() {
  wireMediaPathPicker("hwf_media", "hwf_media_browse", "hwf_media_picker");
}

function wireHookMediaFilePickers() {
  wireMediaPathPicker(
    "hookInsertVideo",
    "hookInsertMediaBrowse",
    "hookInsertMediaPicker"
  );
  wireMediaPathPicker("hookMgrVideo", "hookMgrMediaBrowse", "hookMgrMediaPicker");
}

function hwfElMatchesKind(el, kind) {
  const panel = el.closest("[data-hwf-mode]");
  if (!panel) return true;
  const m = panel.getAttribute("data-hwf-mode");
  if (m === "text" || m === "text_layout") {
    return kind === "text";
  }
  return m === kind;
}

function fillHotwordForm(item) {
  const form = $("hwDlgForm");
  if (!form) return;
  form.querySelectorAll("[data-hwf]").forEach((el) => {
    const key = el.dataset.hwf;
    if (!key) return;
    const v = item[key];
    if (el.type === "checkbox") {
      el.checked = v === true || v === "true" || v === 1;
      return;
    }
    if (el.tagName === "SELECT") {
      el.value =
        v != null && v !== undefined && String(v).trim() !== ""
          ? String(v).trim()
          : "";
      return;
    }
    if (el.dataset.hwfType === "number") {
      if (v != null && v !== "" && !Number.isNaN(Number(v))) {
        el.value = String(v);
      } else {
        el.value = "";
      }
      return;
    }
    if (key === "text") {
      el.value = v != null ? String(v) : "";
      return;
    }
    el.value = v != null ? String(v) : "";
  });
}

function collectHotwordForm(prevItem, kindOpt) {
  const kind = kindOpt != null ? kindOpt : getHwKindFromUI();
  const out = {};
  const form = $("hwDlgForm");
  if (!form) return out;
  form.querySelectorAll("[data-hwf]").forEach((el) => {
    const key = el.dataset.hwf;
    if (!key) return;
    if (!hwfElMatchesKind(el, kind)) {
      return;
    }
    if (el.type === "checkbox") {
      const wasIn =
        prevItem != null &&
        Object.prototype.hasOwnProperty.call(prevItem, key);
      if (el.checked) {
        out[key] = true;
      } else if (wasIn) {
        out[key] = false;
      }
      return;
    }
    if (el.tagName === "SELECT") {
      const sv = String(el.value).trim();
      if (sv !== "") out[key] = sv;
      return;
    }
    if (key === "text") {
      out[key] = el.value;
      return;
    }
    if (el.dataset.hwfType === "number") {
      const s = String(el.value).trim();
      if (s === "") return;
      const n = parseFloat(s);
      if (!Number.isNaN(n)) out[key] = n;
      return;
    }
    const s = String(el.value).trim();
    if (s === "") return;
    out[key] = s;
  });
  return out;
}

function ensureSceneHotwords(scene) {
  if (!scene || typeof scene !== "object") return;
  if (!Array.isArray(scene.hotwords)) scene.hotwords = [];
}

/** 分镜条热词 chip 文案：一律按「热词」本身显示（subtitle_match → text），不用媒体路径/多格文件名。 */
function hotwordDisplayPhrase(hw) {
  if (!hw || typeof hw !== "object") return "";
  const sm = hw.subtitle_match != null ? String(hw.subtitle_match) : "";
  const tx = hw.text != null ? String(hw.text) : "";
  return (sm.trim() || tx.trim()).trim();
}

function buildHotwordStrip(scene, ta, sceneIdx, rowEl) {
  const list = Array.isArray(scene.hotwords) ? scene.hotwords : [];
  if (list.length === 0) return null;
  const strip = document.createElement("div");
  strip.className = "scene-hw-strip";
  strip.setAttribute("role", "group");
  strip.setAttribute(
    "aria-label",
    "本分镜热词列表，点击某项打开编辑；口播内选中匹配片段也会弹出编辑"
  );
  const lab = document.createElement("span");
  lab.className = "scene-hw-strip-label";
  lab.textContent = "热词";
  strip.appendChild(lab);
  list.forEach((hw, j) => {
    const phrase = hotwordDisplayPhrase(hw);
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "scene-hw-chip";
    const display = phrase || "(空)";
    chip.textContent =
      display.length > 22 ? display.slice(0, 22) + "…" : display;
    chip.title = phrase
      ? "点击编辑该条热词"
      : "subtitle_match / text / 素材 为空，点击编辑";
    chip.addEventListener("click", (e) => {
      e.preventDefault();
      syncSceneTextFromRow(sceneIdx, rowEl);
      showHotwordModal(sceneIdx, j);
    });
    strip.appendChild(chip);
  });
  return strip;
}

let hwEditSceneIdx = -1;
let hwEditHotwordIdx = -1;
/** 选区检测延后执行，避免 Safari / 触摸下选区尚未提交；并合并 mouseup 与 select 的连击。 */
let hwSelectOpenTimer = null;

function syncSceneTextFromRow(sceneIdx, rowEl) {
  if (!cfg || !cfg.scenes[sceneIdx] || !rowEl) return;
  const ta = rowEl.querySelector(".scene-text");
  if (ta) cfg.scenes[sceneIdx].text = ta.value ?? "";
}

function showHotwordModal(sceneIdx, j) {
  const scene = cfg.scenes[sceneIdx];
  if (!scene || !Array.isArray(scene.hotwords)) return;
  const hotwords = scene.hotwords;
  if (j < 0 || j >= hotwords.length) return;
  const item = hotwords[j];
  hwEditSceneIdx = sceneIdx;
  hwEditHotwordIdx = j;
  const title = $("hwDlgTitle");
  const dlg = $("hwDlg");
  if (title) title.textContent = "分镜 #" + (sceneIdx + 1) + " · hotwords[" + j + "]";
  clearHwValidation();
  const def = cfg ? getEffectiveHotwordsDefaults(cfg, sceneIdx) : {};
  const merged = { ...def, ...item };
  const kind = inferHotwordKind(merged);
  setHwKindUI(kind);
  fillHotwordForm(merged);
  applyMaterialBaseStripToForm(merged);
  renderMediaGroupList(merged.media_group, getMaterialBaseFromUi());
  refreshHotwordSfxFieldsetVisibility();
  const ex = $("hwDlgJsonExtra");
  if (ex) {
    const eo = hotwordExtraFromItem(item);
    ex.value = Object.keys(eo).length ? JSON.stringify(eo, null, 2) : "{}";
  }
  if (dlg && typeof dlg.showModal === "function") dlg.showModal();
  else alert("当前浏览器不支持 dialog，请换用 Chrome / Edge / Safari 较新版本。");
}

function scheduleMaybeOpenHotwordFromSelection(sceneIdx, rowEl) {
  if (hwSelectOpenTimer) clearTimeout(hwSelectOpenTimer);
  hwSelectOpenTimer = setTimeout(() => {
    hwSelectOpenTimer = null;
    maybeOpenHotwordEditorFromTextSelection(sceneIdx, rowEl);
  }, 30);
}

/**
 * 口播框内选中非空片段时（与「编辑热词」一致）：
 * - 选区与某条热词的 text / subtitle_match 匹配 → 打开该条；
 * - 否则 → 用选区新建一条热词并打开编辑。
 */
function maybeOpenHotwordEditorFromTextSelection(sceneIdx, rowEl) {
  if (!cfg || !rowEl) return;
  const dlg = $("hwDlg");
  if (dlg && dlg.open) return;
  syncSceneTextFromRow(sceneIdx, rowEl);
  const ta = rowEl.querySelector(".scene-text");
  if (!ta) return;
  const selected = (ta.value || "")
    .slice(ta.selectionStart, ta.selectionEnd)
    .trim();
  if (!selected) return;
  const scene = cfg.scenes[sceneIdx];
  if (!scene) return;

  ensureSceneHotwords(scene);
  const hotwords = scene.hotwords;
  let j = findHotwordIndex(hotwords, selected);
  if (j < 0) {
    hotwords.push(makeTemplateHotword(selected));
    j = hotwords.length - 1;
  }
  showHotwordModal(sceneIdx, j);
}

function openHotwordEditorFromRow(sceneIdx, rowEl) {
  if (!cfg || !rowEl) return;
  syncSceneTextFromRow(sceneIdx, rowEl);
  const ta = rowEl.querySelector(".scene-text");
  if (!ta) return;
  const selected = (ta.value || "")
    .slice(ta.selectionStart, ta.selectionEnd)
    .trim();
  const scene = cfg.scenes[sceneIdx];
  ensureSceneHotwords(scene);
  const hotwords = scene.hotwords;
  let j = findHotwordIndex(hotwords, selected);
  if (j < 0) {
    if (selected) {
      hotwords.push(makeTemplateHotword(selected));
      j = hotwords.length - 1;
    } else if (hotwords.length === 0) {
      hotwords.push(makeTemplateHotword(""));
      j = 0;
    } else {
      j = hotwords.length - 1;
    }
  }
  showHotwordModal(sceneIdx, j);
}

async function saveHotwordDialog() {
  if (hwEditSceneIdx < 0 || hwEditHotwordIdx < 0) return;
  const kind = getHwKindFromUI();
  const check = validateHotwordForm(kind);
  if (!check.ok) {
    showHwValidation(check.errors);
    return;
  }
  clearHwValidation();
  let extraObj = {};
  try {
    const raw = $("hwDlgJsonExtra");
    const t = raw && raw.value != null ? String(raw.value).trim() : "";
    extraObj = t ? JSON.parse(t) : {};
  } catch (e) {
    alert("其他字段 JSON 无效：" + (e && e.message));
    return;
  }
  if (
    typeof extraObj !== "object" ||
    extraObj === null ||
    Array.isArray(extraObj)
  ) {
    alert("其他字段须为 JSON 对象");
    return;
  }
  delete extraObj.media;
  delete extraObj.media_group;
  delete extraObj.image;
  delete extraObj.video;
  const sc = cfg.scenes[hwEditSceneIdx];
  if (!sc) return;
  if (!Array.isArray(sc.hotwords)) sc.hotwords = [];
  const prevHw = sc.hotwords[hwEditHotwordIdx];
  const parsed = {
    ...extraObj,
    ...collectHotwordForm(prevHw, kind),
  };
  if (kind === "media" && parsed.media != null) {
    const rel = String(parsed.media).trim();
    if (rel) {
      parsed.media = materialJoin(getMaterialBaseFromUi(), rel);
    } else {
      delete parsed.media;
    }
  }
  try {
    localStorage.setItem(CS_MATERIAL_BASE_KEY, getMaterialBaseFromUi());
  } catch (e) {
    /* ignore */
  }
  if (!shouldShowHotwordSfxFieldset()) {
    delete parsed.sfx;
    delete parsed.sfx_gain_db;
    delete parsed.sfx_max_duration_sec;
  }
  sc.hotwords[hwEditHotwordIdx] = finalizeHotwordObject(parsed, kind);
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const dlg = $("hwDlg");
  if (dlg) dlg.close();
  renderSingleSceneEditor();
}

async function deleteHotwordDialog() {
  if (hwEditSceneIdx < 0 || hwEditHotwordIdx < 0) return;
  if (!confirm("确定从本分镜的 hotwords[] 中删除这一条？将立即写入模版文件。")) {
    return;
  }
  const sc = cfg.scenes[hwEditSceneIdx];
  if (!sc || !Array.isArray(sc.hotwords)) return;
  const j = hwEditHotwordIdx;
  if (j < 0 || j >= sc.hotwords.length) return;
  sc.hotwords.splice(j, 1);
  if (sc.hotwords.length === 0) {
    delete sc.hotwords;
  }
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const dlg = $("hwDlg");
  if (dlg) dlg.close();
  renderSingleSceneEditor();
}

/**
 * 单分镜编辑区 DOM（无排序/删除，仅当前选中分镜）。
 */
function buildSceneRow(sc, i) {
  const row = document.createElement("div");
  row.className = "scene-row";
  row.dataset.index = String(i);
  const isLast = cfg.scenes && i === cfg.scenes.length - 1;
  const head = document.createElement("div");
  head.className = "scene-head";
  head.innerHTML = `<strong>分镜 #${i + 1}${
    isLast ? "（尾镜）" : ""
  }</strong>`;
  const bHw = document.createElement("button");
  bHw.type = "button";
  bHw.className = "btn-mini btn-hw";
  bHw.title =
    "口播框内选中与某条热词一致的片段会自动弹出编辑；也可点此新建或编辑 hotwords[]";
  bHw.textContent = "编辑热词";
  head.appendChild(bHw);
  const bClrHw = document.createElement("button");
  bClrHw.type = "button";
  bClrHw.className = "btn-mini btn-danger btn-scene-clear";
  bClrHw.title = "删除本分镜 hotwords[] 全部条目（先提醒、再确认）";
  bClrHw.textContent = "一键清除热词";
  bClrHw.addEventListener("click", () =>
    clearSceneHotwordsConfirm(i).catch((e) => alert(e.message || e))
  );
  head.appendChild(bClrHw);
  const bClrHook = document.createElement("button");
  bClrHook.type = "button";
  bClrHook.className = "btn-mini btn-danger btn-scene-clear";
  bClrHook.title =
    "删除本分镜 hooks 配置并去掉口播中全部 hook 标记（先提醒、再确认）";
  bClrHook.textContent = "一键清除钩子";
  bClrHook.addEventListener("click", () =>
    clearSceneHooksConfirm(i).catch((e) => alert(e.message || e))
  );
  head.appendChild(bClrHook);
  const ta = document.createElement("textarea");
  ta.className = "scene-text";
  ta.value = sc.text != null ? String(sc.text) : "";
  const textWrap = document.createElement("div");
  textWrap.className = "scene-text-wrap";
  const hwStrip = buildHotwordStrip(sc, ta, i, row);
  if (hwStrip) textWrap.appendChild(hwStrip);
  const hookBar = document.createElement("div");
  hookBar.className = "scene-hook-bar";
  const btnHookIns = document.createElement("button");
  btnHookIns.type = "button";
  btnHookIns.className = "btn-mini";
  btnHookIns.textContent = "在光标处插入钩子…";
  btnHookIns.addEventListener("click", () => openHookInsertDialog(ta, i));
  const btnHookMgr = document.createElement("button");
  btnHookMgr.type = "button";
  btnHookMgr.className = "btn-mini";
  btnHookMgr.textContent = "管理 hooks 配置…";
  btnHookMgr.addEventListener("click", () => openHookManageDialog(i));
  hookBar.appendChild(btnHookIns);
  hookBar.appendChild(btnHookMgr);
  textWrap.appendChild(hookBar);
  textWrap.appendChild(ta);
  const row3 = document.createElement("div");
  row3.className = "row3 scene-meta-row";
  const labGap = document.createElement("label");
  labGap.className = "scene-ctrl scene-ctrl--stack";
  const gapLbl = document.createElement("span");
  gapLbl.className = "hw-lbl";
  gapLbl.innerHTML = "与下一分镜间隔（秒） <code>gap_after_sec</code>";
  labGap.appendChild(gapLbl);
  const inpGap = document.createElement("input");
  inpGap.type = "number";
  inpGap.className = "scene-gap";
  inpGap.step = "0.01";
  if (sc.gap_after_sec !== undefined && sc.gap_after_sec !== null) {
    inpGap.value = String(sc.gap_after_sec);
  }
  labGap.appendChild(inpGap);
  row3.appendChild(labGap);
  const det = document.createElement("details");
  det.className = "scene-bridge";
  const bridgeObj = sc.bridge_after;
  let brStr = "";
  if (bridgeObj && typeof bridgeObj === "object") {
    brStr = JSON.stringify(bridgeObj, null, 2);
    det.open = true;
  }
  const sum = document.createElement("summary");
  sum.textContent = "bridge_after（JSON，非尾镜）";
  const taBr = document.createElement("textarea");
  taBr.className = "scene-bridge-json";
  taBr.placeholder = '{ "video": "path.mp4", ... }';
  taBr.value = brStr;
  det.appendChild(sum);
  det.appendChild(taBr);
  row.appendChild(head);
  row.appendChild(textWrap);
  row.appendChild(row3);
  row.appendChild(det);
  bHw.addEventListener("click", () => openHotwordEditorFromRow(i, row));
  const onSelTryOpen = () => scheduleMaybeOpenHotwordFromSelection(i, row);
  ta.addEventListener("mouseup", onSelTryOpen);
  ta.addEventListener("keyup", onSelTryOpen);
  ta.addEventListener("select", onSelTryOpen);
  ta.addEventListener("touchend", onSelTryOpen, { passive: true });
  return row;
}

function attachSceneRowTextareaAutoGrow(row) {
  if (!row) return;
  const ta = row.querySelector("textarea.scene-text");
  const taBr = row.querySelector("textarea.scene-bridge-json");
  const det = row.querySelector("details.scene-bridge");
  if (ta) {
    wireTextareaAutoGrow(ta, {
      minHeightPx: 96,
      maxHeightPx: Math.max(520, Math.floor(window.innerHeight * 0.72)),
    });
  }
  if (taBr) {
    wireTextareaAutoGrow(taBr, {
      minHeightPx: 120,
      maxHeightPx: Math.max(400, Math.floor(window.innerHeight * 0.55)),
      rootDetails: det || undefined,
    });
  }
}

function renderSingleSceneEditor() {
  const panel = $("sceneEditor");
  if (!panel) return;
  if (!cfg || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    panel.innerHTML =
      '<p class="hint">该模版暂无 <code>scenes</code> 或为空。</p>';
    updateRenderSceneHint();
    return;
  }
  if (selectedSceneIdx < 0 || selectedSceneIdx >= cfg.scenes.length) {
    selectedSceneIdx = 0;
  }
  const sc = cfg.scenes[selectedSceneIdx];
  panel.innerHTML = "";
  const sceneRow = buildSceneRow(sc, selectedSceneIdx);
  panel.appendChild(sceneRow);
  attachSceneRowTextareaAutoGrow(sceneRow);
  updateRenderSceneHint();
}

function populateSceneSelect() {
  const sel = $("sceneSelect");
  if (!sel) return;
  if (!cfg || !Array.isArray(cfg.scenes)) return;
  const keepIdx = selectedSceneIdx;
  sel.innerHTML = "";
  cfg.scenes.forEach((sc, i) => {
    const o = document.createElement("option");
    o.value = String(i);
    const t = sc.text != null ? String(sc.text) : "";
    const preview = t ? t.slice(0, 36).replace(/\s+/g, " ") : "(空口播)";
    o.textContent =
      "分镜 " + (i + 1) + " · " + preview + (t.length > 36 ? "…" : "");
    sel.appendChild(o);
  });
  if (cfg.scenes.length > 0) {
    selectedSceneIdx = Math.max(
      0,
      Math.min(keepIdx, cfg.scenes.length - 1)
    );
    const v = String(selectedSceneIdx);
    if (sel.options && sel.options.length > 0) {
      sel.value = v;
    }
  }
  updateRenderSceneHint();
}

async function refreshTemplates() {
  const { templates } = await api("/api/templates");
  const sel = $("tplSelect");
  if (!sel) return;
  sel.innerHTML = "";
  for (const t of templates) {
    const o = document.createElement("option");
    o.value = t.path;
    o.textContent = t.path;
    sel.appendChild(o);
  }
}

async function loadTemplate() {
  const tpl = $("tplSelect");
  if (!tpl) {
    alert("页面缺少模版选择框（#tplSelect），请强制刷新缓存后重试。");
    return;
  }
  const path = tpl.value;
  if (!path) return;
  const data = await api("/api/config?path=" + encodeURIComponent(path));
  currentPath = data.path != null ? String(data.path) : path;
  let raw = data.config;
  if (raw == null || typeof raw !== "object" || Array.isArray(raw)) {
    raw = {};
  }
  cfg = raw;
  if (!Array.isArray(cfg.scenes)) cfg.scenes = [];
  selectedSceneIdx = 0;
  applyRenderContinueForSelection();
  populateSceneSelect();
  renderSingleSceneEditor();
  syncPreviewFromCfg();
}

/**
 * 将当前内存中的 cfg 写回模版文件（含 collectCurrentSceneFromEditor；默认再 applyRenderContinueForSelection）。
 * @param {{ silent?: boolean, applyRenderContinueSelection?: boolean }} opts
 *   silent：为 true 时不弹出「已保存」提示。
 *   applyRenderContinueSelection：为 false 时不根据分镜下拉写 render_continue（用于「全镜渲染」前保存）。
 */
async function persistTemplate(opts = {}) {
  const silent = !!opts.silent;
  const applyRc = opts.applyRenderContinueSelection !== false;
  if (!currentPath) {
    throw new Error("请先加载模版");
  }
  collectCurrentSceneFromEditor();
  if (applyRc) applyRenderContinueForSelection();
  await api("/api/config", {
    method: "PUT",
    body: JSON.stringify({ path: currentPath, config: cfg }),
  });
  populateSceneSelect();
  syncPreviewFromCfg();
  if (!silent) {
    alert("已保存：" + currentPath);
  }
}

/** 主界面「应用分镜并编辑」写入磁盘前的确认文案（含 gap、bridge 等分镜字段） */
const CONFIRM_SYNC_SCENE_TEMPLATE =
  "确定将当前分镜的编辑同步到模版文件吗？\n\n" +
  "将写入口播正文、与下一分镜间隔（gap_after_sec）、衔接片 bridge_after（JSON），以及热词/钩子等当前分镜相关项。\n\n" +
  "会覆盖磁盘上的 JSON5；原文件中的注释会丢失。";

async function save() {
  try {
    if (!confirm(CONFIRM_SYNC_SCENE_TEMPLATE)) {
      return;
    }
    await persistTemplate({ silent: false });
  } catch (e) {
    alert(e.message || e);
  }
}

function init() {
  refreshTemplates().catch((e) => alert("加载模版列表失败: " + e));
  const btnLoad = $("btnLoad");
  const btnSave = $("btnSave");
  if (btnLoad) {
    btnLoad.addEventListener("click", () =>
      loadTemplate().catch((e) => alert(e.message || e))
    );
  }
  if (btnSave) {
    btnSave.addEventListener("click", () =>
      save().catch((e) => alert(e.message || e))
    );
  }
  const sceneSel = $("sceneSelect");
  if (sceneSel) {
    sceneSel.addEventListener("change", () => {
      try {
        collectCurrentSceneFromEditor();
      } catch (e) {
        alert(e.message || e);
        return;
      }
      selectedSceneIdx = parseInt(sceneSel.value, 10);
      if (Number.isNaN(selectedSceneIdx)) selectedSceneIdx = 0;
      applyRenderContinueForSelection();
      renderSingleSceneEditor();
    });
  }
  const hwDlg = $("hwDlg");
  if (hwDlg) {
    hwDlg.addEventListener("close", () => {
      hwEditSceneIdx = -1;
      hwEditHotwordIdx = -1;
      clearHwValidation();
    });
  }
  const hwCancel = $("hwDlgCancel");
  if (hwCancel && hwDlg) hwCancel.addEventListener("click", () => hwDlg.close());
  const hwSave = $("hwDlgSave");
  if (hwSave) {
    hwSave.addEventListener("click", () =>
      saveHotwordDialog().catch((e) => alert(e.message || e))
    );
  }
  const hwDel = $("hwDlgDelete");
  if (hwDel) {
    hwDel.addEventListener("click", () =>
      deleteHotwordDialog().catch((e) => alert(e.message || e))
    );
  }
  const btnPrev = $("btnPreviewRefresh");
  if (btnPrev) {
    btnPrev.addEventListener("click", () => {
      const p = $("previewPath");
      setPlayerSrc(p ? p.value : "");
    });
  }
  const btnR = $("btnRenderTemplate");
  if (btnR) btnR.addEventListener("click", () => runRenderTemplate());
  const btnStripR = $("btnStripContinueRenderFull");
  if (btnStripR) {
    btnStripR.addEventListener("click", () =>
      runStripContinueAndFullRender().catch((e) => alert(e.message || e))
    );
  }
  wireHotwordMediaFilePicker();
  wireHookMediaFilePickers();
  wireHwKindRadios();
  wireMediaGroupAdd();
  wireMaterialBaseField();
  wireHotwordSfxFieldsetVisibility();
  const hiC = $("hookInsertCancel");
  const hiS = $("hookInsertSave");
  const hiD = $("hookInsertDlg");
  if (hiC && hiD) hiC.addEventListener("click", () => hiD.close());
  if (hiS) {
    hiS.addEventListener("click", () =>
      commitHookInsert().catch((e) => alert(e.message || e))
    );
  }
  document.querySelectorAll('input[name="hookInsertKind"]').forEach((inp) => {
    inp.addEventListener("change", () => syncHookInsertKindUI());
  });
  document.querySelectorAll('input[name="hookMgrKind"]').forEach((inp) => {
    inp.addEventListener("change", () => syncHookMgrKindUI());
  });
  document.querySelectorAll('input[name="hookMgrMsMode"]').forEach((inp) => {
    inp.addEventListener("change", () => syncHookMgrMsModeUI());
  });
  const hmC = $("hookMgrCancel");
  const hmS = $("hookMgrSave");
  const hmDel = $("hookMgrDelete");
  const hmDlg = $("hookMgrDlg");
  if (hmC && hmDlg) hmC.addEventListener("click", () => hmDlg.close());
  if (hmS) {
    hmS.addEventListener("click", () =>
      commitHookMgrSave().catch((e) => alert(e.message || e))
    );
  }
  if (hmDel) {
    hmDel.addEventListener("click", () =>
      commitHookDelete().catch((e) => alert(e.message || e))
    );
  }
}

init();
