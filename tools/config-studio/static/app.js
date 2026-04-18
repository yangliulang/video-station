const $ = (id) => document.getElementById(id);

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

function setPlayerSrc(relPath) {
  const v = $("player");
  if (!v) return;
  if (!relPath || !String(relPath).trim()) {
    v.removeAttribute("src");
    updatePreviewPlaceholder();
    return;
  }
  v.src =
    "/api/preview?path=" + encodeURIComponent(String(relPath).trim());
  updatePreviewPlaceholder();
}

/** 从内存 cfg.output_name 同步输入框并尝试加载预览。 */
function syncPreviewFromCfg() {
  const inp = $("previewPath");
  if (!inp) return;
  const on =
    cfg && cfg.output_name != null ? String(cfg.output_name).trim() : "";
  inp.value = on;
  setPlayerSrc(on);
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
  const prev =
    typeof cfg.scenes[i] === "object" && cfg.scenes[i] !== null
      ? { ...cfg.scenes[i] }
      : {};
  const o = prev;
  o.text = row.querySelector(".scene-text")?.value ?? "";
  const gapEl = row.querySelector(".scene-gap");
  const gap =
    gapEl && gapEl.value !== "" ? parseFloat(gapEl.value) : undefined;
  const rc = row.querySelector(".scene-rc")?.checked;
  const brRaw = row.querySelector(".scene-bridge-json")?.value?.trim();
  if (gap !== undefined && !Number.isNaN(gap)) o.gap_after_sec = gap;
  else delete o.gap_after_sec;
  if (rc) o.render_continue = true;
  else delete o.render_continue;
  if (brRaw) {
    try {
      o.bridge_after = JSON.parse(brRaw);
    } catch (e) {
      throw new Error("bridge_after JSON 无效：" + (e && e.message));
    }
  } else {
    delete o.bridge_after;
  }
  cfg.scenes[i] = o;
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

function ensureSceneHotwords(scene) {
  if (!scene || typeof scene !== "object") return;
  if (!Array.isArray(scene.hotwords)) scene.hotwords = [];
}

function hotwordDisplayPhrase(hw) {
  if (!hw || typeof hw !== "object") return "";
  const sm = hw.subtitle_match != null ? String(hw.subtitle_match) : "";
  const tx = hw.text != null ? String(hw.text) : "";
  return (sm.trim() || tx.trim()).trim();
}

function selectHotwordInTextarea(ta, phrase) {
  const body = ta.value || "";
  const p = String(phrase || "").trim();
  if (!p) return;
  const idx = body.indexOf(p);
  if (idx < 0) return;
  ta.focus();
  ta.setSelectionRange(idx, idx + p.length);
}

function buildHotwordStrip(scene, ta) {
  const list = Array.isArray(scene.hotwords) ? scene.hotwords : [];
  if (list.length === 0) return null;
  const strip = document.createElement("div");
  strip.className = "scene-hw-strip";
  strip.setAttribute("role", "group");
  strip.setAttribute(
    "aria-label",
    "本分镜热词示意，点击可在口播中选中对应片段"
  );
  const lab = document.createElement("span");
  lab.className = "scene-hw-strip-label";
  lab.textContent = "热词";
  strip.appendChild(lab);
  list.forEach((hw) => {
    const phrase = hotwordDisplayPhrase(hw);
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "scene-hw-chip";
    const display = phrase || "(空)";
    chip.textContent =
      display.length > 22 ? display.slice(0, 22) + "…" : display;
    chip.title = phrase
      ? "点击选中口播中该片段"
      : "subtitle_match / text 为空";
    chip.addEventListener("click", (e) => {
      e.preventDefault();
      if (phrase) selectHotwordInTextarea(ta, phrase);
    });
    strip.appendChild(chip);
  });
  return strip;
}

let hwEditSceneIdx = -1;
let hwEditHotwordIdx = -1;

function syncSceneTextFromRow(sceneIdx, rowEl) {
  if (!cfg || !cfg.scenes[sceneIdx] || !rowEl) return;
  const ta = rowEl.querySelector(".scene-text");
  if (ta) cfg.scenes[sceneIdx].text = ta.value ?? "";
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
  hwEditSceneIdx = sceneIdx;
  hwEditHotwordIdx = j;
  const item = hotwords[j];
  const title = $("hwDlgTitle");
  const jsonTa = $("hwDlgJson");
  const dlg = $("hwDlg");
  if (title) title.textContent = "分镜 #" + (sceneIdx + 1) + " · hotwords[" + j + "]";
  if (jsonTa) jsonTa.value = JSON.stringify(item, null, 2);
  if (dlg && typeof dlg.showModal === "function") dlg.showModal();
  else alert("当前浏览器不支持 dialog，请换用 Chrome / Edge / Safari 较新版本。");
}

function saveHotwordDialog() {
  if (hwEditSceneIdx < 0 || hwEditHotwordIdx < 0) return;
  const jsonTa = $("hwDlgJson");
  let parsed;
  try {
    parsed = JSON.parse(jsonTa ? jsonTa.value : "{}");
  } catch (e) {
    alert("JSON 无效：" + (e && e.message));
    return;
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    alert("热词条须为 JSON 对象");
    return;
  }
  const sc = cfg.scenes[hwEditSceneIdx];
  if (!sc) return;
  if (!Array.isArray(sc.hotwords)) sc.hotwords = [];
  sc.hotwords[hwEditHotwordIdx] = parsed;
  const dlg = $("hwDlg");
  if (dlg) dlg.close();
  renderSingleSceneEditor();
  populateSceneSelect();
}

function deleteHotwordDialog() {
  if (hwEditSceneIdx < 0 || hwEditHotwordIdx < 0) return;
  if (
    !confirm(
      "确定从本分镜的 hotwords[] 中删除这一条？（需再点「保存到文件」写入磁盘）"
    )
  ) {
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
  const dlg = $("hwDlg");
  if (dlg) dlg.close();
  renderSingleSceneEditor();
  populateSceneSelect();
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
    "先在口播框中选中与热词 text/subtitle_match 一致的短语，再点此编辑该 hotwords[] 项";
  bHw.textContent = "编辑热词";
  head.appendChild(bHw);
  const ta = document.createElement("textarea");
  ta.className = "scene-text";
  ta.value = sc.text != null ? String(sc.text) : "";
  const textWrap = document.createElement("div");
  textWrap.className = "scene-text-wrap";
  const hwStrip = buildHotwordStrip(sc, ta);
  if (hwStrip) textWrap.appendChild(hwStrip);
  textWrap.appendChild(ta);
  const row3 = document.createElement("div");
  row3.className = "row3";
  const labGap = document.createElement("label");
  labGap.textContent = "gap_after_sec ";
  const inpGap = document.createElement("input");
  inpGap.type = "number";
  inpGap.className = "scene-gap";
  inpGap.step = "0.01";
  if (sc.gap_after_sec !== undefined && sc.gap_after_sec !== null) {
    inpGap.value = String(sc.gap_after_sec);
  }
  labGap.appendChild(inpGap);
  const labRc = document.createElement("label");
  const cb = document.createElement("input");
  cb.type = "checkbox";
  cb.className = "scene-rc";
  cb.checked = !!sc.render_continue;
  labRc.appendChild(cb);
  labRc.appendChild(
    document.createTextNode(" render_continue（跳过本镜渲染）")
  );
  row3.appendChild(labGap);
  row3.appendChild(labRc);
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
  return row;
}

function renderSingleSceneEditor() {
  const panel = $("sceneEditor");
  if (!panel) return;
  if (!cfg || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    panel.innerHTML =
      '<p class="hint">该模版暂无 <code>scenes</code> 或为空。</p>';
    return;
  }
  if (selectedSceneIdx < 0 || selectedSceneIdx >= cfg.scenes.length) {
    selectedSceneIdx = 0;
  }
  const sc = cfg.scenes[selectedSceneIdx];
  panel.innerHTML = "";
  panel.appendChild(buildSceneRow(sc, selectedSceneIdx));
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

async function save() {
  if (!currentPath) {
    alert("请先加载模版");
    return;
  }
  try {
    collectCurrentSceneFromEditor();
    applyRenderContinueForSelection();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  await api("/api/config", {
    method: "PUT",
    body: JSON.stringify({ path: currentPath, config: cfg }),
  });
  populateSceneSelect();
  syncPreviewFromCfg();
  alert("已保存：" + currentPath);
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
    });
  }
  const hwCancel = $("hwDlgCancel");
  if (hwCancel && hwDlg) hwCancel.addEventListener("click", () => hwDlg.close());
  const hwSave = $("hwDlgSave");
  if (hwSave) hwSave.addEventListener("click", () => saveHotwordDialog());
  const hwDel = $("hwDlgDelete");
  if (hwDel) hwDel.addEventListener("click", () => deleteHotwordDialog());
  const btnPrev = $("btnPreviewRefresh");
  if (btnPrev) {
    btnPrev.addEventListener("click", () => {
      const p = $("previewPath");
      setPlayerSrc(p ? p.value : "");
    });
  }
}

init();
