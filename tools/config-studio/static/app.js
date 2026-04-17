const $ = (id) => document.getElementById(id);

let currentPath = "";
let cfg = null;

/** 深度合并对象；数组与标量由 patch 覆盖整项。 */
function deepMerge(base, patch) {
  const b =
    base && typeof base === "object" && !Array.isArray(base) ? base : {};
  const out = { ...b };
  if (!patch || typeof patch !== "object" || Array.isArray(patch)) return out;
  for (const k of Object.keys(patch)) {
    const v = patch[k];
    const cur = out[k];
    if (
      v &&
      typeof v === "object" &&
      !Array.isArray(v) &&
      cur &&
      typeof cur === "object" &&
      !Array.isArray(cur)
    ) {
      out[k] = deepMerge(cur, v);
    } else {
      out[k] = v;
    }
  }
  return out;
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

function collectScenesFromDom() {
  if (!cfg) return;
  const rows = document.querySelectorAll("#sceneList .scene-row");
  const next = [];
  rows.forEach((row, idx) => {
    const prev =
      cfg.scenes &&
      idx < cfg.scenes.length &&
      typeof cfg.scenes[idx] === "object" &&
      cfg.scenes[idx] !== null
        ? { ...cfg.scenes[idx] }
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
    next.push(o);
  });
  cfg.scenes = next;
}

/** 与管线 normalize_hotword_match_text 同思路：去空白、小写，便于选中与配置略有空格差时仍能匹配。 */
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

/** 与 scene/pipeline_scene_template.json5 中单条热词常见字段一致（可再在弹窗中增删键）。 */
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

/** 用于示意与匹配：优先 subtitle_match，否则 text。 */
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

function attachHotwordStripSync(strip, ta, list) {
  function syncChipActive() {
    const s0 = ta.selectionStart;
    const s1 = ta.selectionEnd;
    const a = Math.min(s0, s1);
    const b = Math.max(s0, s1);
    const sel = (ta.value || "").slice(a, b).trim();
    strip.querySelectorAll(".scene-hw-chip").forEach((ch, hi) => {
      const phrase = hotwordDisplayPhrase(list[hi]);
      const match =
        !!phrase &&
        !!sel &&
        (sel === phrase.trim() || normHw(sel) === normHw(phrase));
      ch.classList.toggle("scene-hw-chip--active", match);
    });
  }
  ["select", "keyup", "mouseup", "click", "input"].forEach((ev) => {
    ta.addEventListener(ev, syncChipActive);
  });
  syncChipActive();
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
  ta.classList.add("scene-text--has-hw");
  attachHotwordStripSync(strip, ta, list);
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
  syncRawJsonFromCfg();
  renderScenes();
}

function renderScenes() {
  if (!cfg) return;
  if (!Array.isArray(cfg.scenes)) cfg.scenes = [];
  const box = $("sceneList");
  if (!box) return;
  box.innerHTML = "";
  cfg.scenes.forEach((sc, i) => {
    const row = document.createElement("div");
    row.className = "scene-row";
    row.dataset.index = String(i);
    const isLast = i === cfg.scenes.length - 1;
    const head = document.createElement("div");
    head.className = "scene-head";
    head.innerHTML = `<strong>分镜 #${i + 1}${
      isLast ? "（尾镜）" : ""
    }</strong>`;
    const bUp = document.createElement("button");
    bUp.type = "button";
    bUp.className = "btn-mini btn-up";
    bUp.textContent = "↑";
    bUp.disabled = i === 0;
    const bDn = document.createElement("button");
    bDn.type = "button";
    bDn.className = "btn-mini btn-down";
    bDn.textContent = "↓";
    bDn.disabled = isLast;
    const bDel = document.createElement("button");
    bDel.type = "button";
    bDel.className = "btn-mini btn-del";
    bDel.textContent = "删除";
    const bHw = document.createElement("button");
    bHw.type = "button";
    bHw.className = "btn-mini btn-hw";
    bHw.title =
      "先在口播框中选中与热词 text/subtitle_match 一致的短语，再点此编辑该 hotwords[] 项";
    bHw.textContent = "编辑热词";
    head.appendChild(bUp);
    head.appendChild(bDn);
    head.appendChild(bDel);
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
    box.appendChild(row);
    bUp.addEventListener("click", () => moveScene(i, -1));
    bDn.addEventListener("click", () => moveScene(i, 1));
    bDel.addEventListener("click", () => deleteScene(i));
    bHw.addEventListener("click", () => openHotwordEditorFromRow(i, row));
  });
}

function moveScene(i, dir) {
  try {
    collectScenesFromDom();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const j = i + dir;
  if (!cfg || !cfg.scenes || j < 0 || j >= cfg.scenes.length) return;
  const t = cfg.scenes[i];
  cfg.scenes[i] = cfg.scenes[j];
  cfg.scenes[j] = t;
  renderScenes();
}

function deleteScene(i) {
  try {
    collectScenesFromDom();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  if (!cfg || !cfg.scenes) return;
  if (!confirm("确定删除分镜 #" + (i + 1) + "？")) return;
  cfg.scenes.splice(i, 1);
  renderScenes();
}

function addScene() {
  try {
    collectScenesFromDom();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  if (!cfg) return;
  cfg.scenes = cfg.scenes || [];
  cfg.scenes.push({ text: "新分镜口播文案", gap_after_sec: 0.18 });
  renderScenes();
}

function dupLastScene() {
  try {
    collectScenesFromDom();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  if (!cfg || !cfg.scenes || !cfg.scenes.length) {
    alert("没有可分镜");
    return;
  }
  const last = cfg.scenes[cfg.scenes.length - 1];
  cfg.scenes.push(JSON.parse(JSON.stringify(last)));
  renderScenes();
}

function mergeJsonObjTextarea(id, key) {
  const el = $(id);
  if (!el) return;
  const t = el.value.trim();
  if (!t) {
    delete cfg[key];
    return;
  }
  let v;
  try {
    v = JSON.parse(t);
  } catch (e) {
    throw new Error(key + ": " + (e && e.message));
  }
  if (v === null || typeof v !== "object" || Array.isArray(v)) {
    throw new Error(key + " 须为 JSON 对象");
  }
  cfg[key] = v;
}

function formToConfig() {
  if (!cfg) cfg = {};
  collectScenesFromDom();
  cfg.output_name = $("output_name").value.trim();
  cfg.render_debug = $("render_debug").checked;
  cfg.local_tts_debug = $("local_tts_debug").checked;
  cfg.canvas = cfg.canvas || {};
  cfg.canvas.width = parseInt($("canvas_w").value, 10) || 1280;
  cfg.canvas.height = parseInt($("canvas_h").value, 10) || 720;
  cfg.canvas.fps = parseInt($("canvas_fps").value, 10) || 30;
  cfg.scene_transition = cfg.scene_transition || {};
  cfg.scene_transition.crossfade_seconds = parseFloat($("xfade").value) || 0;
  cfg.scene_transition.inter_scene_gap_seconds = parseFloat($("gap").value) || 0;
  cfg.render = cfg.render || {};
  cfg.render.workers = parseInt($("rw").value, 10) || 2;
  cfg.render.cache = cfg.render.cache || {};
  cfg.render.cache.enabled = $("rc_en").checked;
  cfg.bgm = cfg.bgm || {};
  cfg.bgm.enabled = $("bgm_en").checked;
  cfg.bgm.global = cfg.bgm.global || {};
  cfg.bgm.global.path = $("bgm_path").value.trim();
  const gdb = $("bgm_gain").value;
  cfg.bgm.global.gain_db = gdb === "" ? -12 : parseFloat(gdb);
  cfg.tts = cfg.tts || {};
  const te = $("tts_eng").value.trim();
  if (te) cfg.tts.engine = te;
  else delete cfg.tts.engine;
  if (cfg.tts && Object.keys(cfg.tts).length === 0) delete cfg.tts;

  cfg.subtitles = Object.assign({}, cfg.subtitles || {}, {
    font_name: $("st_fn").value.trim(),
    font_size: parseInt($("st_fs").value, 10) || 48,
    margin_v: parseInt($("st_mv").value, 10) || 20,
    side_margin: parseInt($("st_sm").value, 10) || 96,
    italic: $("st_it").checked,
    strip_punctuation: $("st_sp").checked,
    min_display_units: parseFloat($("st_mu").value) || 10,
    bridge_font_name: $("st_bfn").value.trim(),
    bridge_font_size: parseInt($("st_bfs").value, 10) || 40,
    bridge_margin_v: parseInt($("st_bmv").value, 10) || 110,
    bridge_italic: $("st_bit").checked,
    bridge_underline: $("st_bu").checked,
  });

  cfg.disclaimer = Object.assign({}, cfg.disclaimer || {}, {
    enabled: $("dis_en").checked,
    text: $("dis_tx").value,
    font_size: parseInt($("dis_fs").value, 10) || 16,
  });

  const gbop = $("gb_op").value.trim();
  cfg.global_brand = Object.assign({}, cfg.global_brand || {}, {
    enabled: $("gb_en").checked,
    image: $("gb_img").value.trim(),
    scale: parseFloat($("gb_sc").value) || 0.1,
    opacity: gbop === "" ? 1 : parseFloat(gbop),
    margin_h: parseInt($("gb_mh").value, 10) || 20,
    margin_v: parseInt($("gb_mv").value, 10) || 22,
  });

  cfg.preview = Object.assign({}, cfg.preview || {}, {
    enabled: $("pv_en").checked,
    image: $("pv_img").value.trim(),
    first_frame: $("pv_ff").checked,
    last_frame: $("pv_lf").checked,
    embed_in_mp4: $("pv_em").checked,
    filename_suffix: $("pv_suf").value.trim() || "_poster",
  });

  cfg.minimax = Object.assign({}, cfg.minimax || {}, {
    model: $("mm_mo").value.trim(),
    speed: parseFloat($("mm_sp").value) || 1,
    emotion: $("mm_em").value.trim() || "happy",
    cache: Object.assign({}, (cfg.minimax && cfg.minimax.cache) || {}, {
      enabled: $("mm_ce").checked,
    }),
  });

  mergeJsonObjTextarea("j_hw", "hotwords_defaults");
  mergeJsonObjTextarea("j_hk", "hooks_defaults");
  mergeJsonObjTextarea("j_st", "scene_title_defaults");
  mergeJsonObjTextarea("j_da", "default_assets");

  return cfg;
}

function fillJsonTa(id, obj) {
  const el = $(id);
  if (!el) return;
  if (obj && typeof obj === "object" && !Array.isArray(obj)) {
    el.value = JSON.stringify(obj, null, 2);
  } else {
    el.value = "";
  }
}

function configToForm(c) {
  $("output_name").value = c.output_name || "";
  $("render_debug").checked = !!c.render_debug;
  $("local_tts_debug").checked = !!c.local_tts_debug;
  const cv = c.canvas || {};
  $("canvas_w").value = cv.width ?? "";
  $("canvas_h").value = cv.height ?? "";
  $("canvas_fps").value = cv.fps ?? "";
  const st = c.scene_transition || {};
  $("xfade").value = st.crossfade_seconds ?? "";
  $("gap").value = st.inter_scene_gap_seconds ?? "";
  const rw = c.render || {};
  $("rw").value = rw.workers ?? "";
  $("rc_en").checked = rw.cache ? !!rw.cache.enabled : true;
  const bgm = c.bgm || {};
  $("bgm_en").checked = bgm.enabled !== false;
  $("bgm_path").value = (bgm.global && bgm.global.path) || "";
  $("bgm_gain").value =
    bgm.global && bgm.global.gain_db !== undefined ? bgm.global.gain_db : "";
  $("tts_eng").value = (c.tts && c.tts.engine) || "";

  const sub = c.subtitles || {};
  $("st_fn").value = sub.font_name || "";
  $("st_fs").value = sub.font_size ?? "";
  $("st_mv").value = sub.margin_v ?? "";
  $("st_sm").value = sub.side_margin ?? "";
  $("st_it").checked = !!sub.italic;
  $("st_sp").checked = sub.strip_punctuation !== false;
  $("st_mu").value = sub.min_display_units ?? "";
  $("st_bfn").value = sub.bridge_font_name || "";
  $("st_bfs").value = sub.bridge_font_size ?? "";
  $("st_bmv").value = sub.bridge_margin_v ?? "";
  $("st_bit").checked = !!sub.bridge_italic;
  $("st_bu").checked = !!sub.bridge_underline;

  const dis = c.disclaimer || {};
  $("dis_en").checked = dis.enabled !== false;
  $("dis_tx").value = dis.text || "";
  $("dis_fs").value = dis.font_size ?? "";

  const gb = c.global_brand || {};
  $("gb_en").checked = gb.enabled !== false;
  $("gb_img").value = gb.image || "";
  $("gb_sc").value = gb.scale ?? "";
  $("gb_op").value = gb.opacity ?? "";
  $("gb_mh").value = gb.margin_h ?? "";
  $("gb_mv").value = gb.margin_v ?? "";

  const pv = c.preview || {};
  $("pv_en").checked = pv.enabled !== false;
  $("pv_img").value = pv.image || "";
  $("pv_ff").checked = pv.first_frame !== false;
  $("pv_lf").checked = pv.last_frame !== false;
  $("pv_em").checked = !!pv.embed_in_mp4;
  $("pv_suf").value = pv.filename_suffix || "";

  const mm = c.minimax || {};
  $("mm_mo").value = mm.model || "";
  $("mm_sp").value = mm.speed ?? "";
  $("mm_em").value = mm.emotion || "";
  const mmc = mm.cache || {};
  $("mm_ce").checked = mmc.enabled !== false;

  fillJsonTa("j_hw", c.hotwords_defaults);
  fillJsonTa("j_hk", c.hooks_defaults);
  fillJsonTa("j_st", c.scene_title_defaults);
  fillJsonTa("j_da", c.default_assets);
}

function syncRawJsonFromCfg() {
  if ($("rawJson") && cfg) {
    $("rawJson").value = JSON.stringify(cfg, null, 2);
  }
}

async function refreshPresets() {
  const { presets } = await api("/api/presets");
  const sel = $("presetSelect");
  if (!sel) return;
  const prev = sel.value;
  sel.innerHTML = "";
  const ph = document.createElement("option");
  ph.value = "";
  ph.textContent = "— 选择 —";
  sel.appendChild(ph);
  for (const p of presets) {
    const o = document.createElement("option");
    o.value = p.name;
    o.textContent = p.name + " (" + p.bytes + " B)";
    sel.appendChild(o);
  }
  if (prev && [...sel.options].some((opt) => opt.value === prev)) {
    sel.value = prev;
  }
}

async function refreshTemplates() {
  const { templates } = await api("/api/templates");
  const sel = $("tplSelect");
  sel.innerHTML = "";
  for (const t of templates) {
    const o = document.createElement("option");
    o.value = t.path;
    o.textContent = t.path;
    sel.appendChild(o);
  }
}

async function loadTemplate() {
  const path = $("tplSelect").value;
  if (!path) return;
  const data = await api("/api/config?path=" + encodeURIComponent(path));
  currentPath = data.path;
  cfg = data.config;
  configToForm(cfg);
  renderScenes();
  syncRawJsonFromCfg();
  const on = (cfg && cfg.output_name) || "";
  $("previewPath").value = on;
  setPlayerSrc(on);
}

function setPlayerSrc(outputRelative) {
  const v = $("player");
  if (!outputRelative || !outputRelative.trim()) {
    v.removeAttribute("src");
    return;
  }
  const url =
    "/api/preview?path=" + encodeURIComponent(outputRelative.trim());
  v.src = url;
}

async function save() {
  if (!currentPath) {
    alert("请先加载模版");
    return;
  }
  try {
    formToConfig();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  await api("/api/config", {
    method: "PUT",
    body: JSON.stringify({ path: currentPath, config: cfg }),
  });
  syncRawJsonFromCfg();
  alert("已保存：" + currentPath);
}

let pollTimer = null;

async function pollJob(jobId) {
  const box = $("logBox");
  const tick = async () => {
    try {
      const j = await api("/api/jobs/" + jobId);
      box.textContent = (j.log || []).join("\n");
      box.scrollTop = box.scrollHeight;
      if (j.status === "done" || j.status === "error") {
        clearInterval(pollTimer);
        pollTimer = null;
        box.textContent +=
          "\n---\n退出码: " +
          (j.exit_code != null ? j.exit_code : "?") +
          (j.status === "error" ? " (error)" : "");
      }
    } catch (e) {
      box.textContent += "\n" + e;
      clearInterval(pollTimer);
    }
  };
  await tick();
  pollTimer = setInterval(tick, 800);
}

async function duplicateTemplate() {
  const target = $("dupTarget").value.trim();
  if (!currentPath) {
    alert("请先加载模版");
    return;
  }
  if (!target) {
    alert("请填写目标路径，如 scene/新选题.json5");
    return;
  }
  try {
    await api("/api/duplicate", {
      method: "POST",
      body: JSON.stringify({
        source_path: currentPath,
        target_path: target,
        overwrite: $("dupOverwrite").checked,
      }),
    });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  await refreshTemplates();
  $("tplSelect").value = target;
  await loadTemplate();
  alert("已复制并加载：" + target);
}

function applyRawJson() {
  let parsed;
  try {
    parsed = JSON.parse($("rawJson").value);
  } catch (e) {
    alert("JSON 解析失败：" + (e && e.message));
    return;
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    alert("根须为 JSON 对象");
    return;
  }
  cfg = parsed;
  configToForm(cfg);
  renderScenes();
  syncRawJsonFromCfg();
}

function fmtRawJson() {
  try {
    const o = JSON.parse($("rawJson").value);
    $("rawJson").value = JSON.stringify(o, null, 2);
  } catch (e) {
    alert("格式化失败：" + (e && e.message));
  }
}

async function runValidate() {
  if (!cfg) {
    alert("请先加载模版");
    return;
  }
  const box = $("valBox");
  try {
    formToConfig();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  try {
    const r = await api("/api/validate", {
      method: "POST",
      body: JSON.stringify({ config: cfg }),
    });
    let t = "";
    if (r.ok) t += "✓ 校验通过\n";
    else t += "✗ 存在问题\n";
    if (r.errors && r.errors.length) {
      t += "\n错误：\n" + r.errors.map((x) => "  - " + x).join("\n");
    }
    if (r.warnings && r.warnings.length) {
      t += "\n提示：\n" + r.warnings.map((x) => "  - " + x).join("\n");
    }
    if (box) box.textContent = t;
  } catch (e) {
    if (box) box.textContent = String(e.message || e);
  }
}

async function runDiffDisk() {
  if (!currentPath) {
    alert("请先加载模版");
    return;
  }
  const box = $("diffBox");
  try {
    formToConfig();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  try {
    const r = await api("/api/diff-disk", {
      method: "POST",
      body: JSON.stringify({ path: currentPath, config: cfg }),
    });
    if (box) {
      box.textContent = r.same
        ? "（与磁盘已保存内容一致，规范化 JSON 后无差异）"
        : r.diff || "";
    }
  } catch (e) {
    if (box) box.textContent = String(e.message || e);
  }
}

async function applyPreset() {
  const name = $("presetSelect") && $("presetSelect").value;
  if (!name) {
    alert("请选择预设");
    return;
  }
  try {
    formToConfig();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  try {
    const patch = await api("/api/preset/" + encodeURIComponent(name));
    cfg = deepMerge(cfg, patch);
    configToForm(cfg);
    renderScenes();
    syncRawJsonFromCfg();
  } catch (e) {
    alert(e.message || e);
  }
}

async function savePreset() {
  const name = ($("presetName") && $("presetName").value.trim()) || "";
  if (!name) {
    alert("请填写预设名（字母数字开头，可含 -/_）");
    return;
  }
  try {
    formToConfig();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  try {
    await api("/api/preset", {
      method: "PUT",
      body: JSON.stringify({ name, config: cfg }),
    });
    if ($("presetName")) $("presetName").value = "";
    await refreshPresets();
    if ($("presetSelect")) $("presetSelect").value = name;
    alert("已保存预设：" + name);
  } catch (e) {
    alert(e.message || e);
  }
}

async function deletePreset() {
  const name = $("presetSelect") && $("presetSelect").value;
  if (!name) {
    alert("请选择要删除的预设");
    return;
  }
  if (!confirm("确定删除预设「" + name + "」？")) return;
  try {
    await api("/api/preset/" + encodeURIComponent(name), { method: "DELETE" });
    await refreshPresets();
  } catch (e) {
    alert(e.message || e);
  }
}

async function runRender(mode) {
  if (!currentPath) {
    alert("请先加载模版");
    return;
  }
  $("logBox").textContent = "启动中…";
  const { job_id } = await api("/api/render", {
    method: "POST",
    body: JSON.stringify({ template: currentPath, mode }),
  });
  await pollJob(job_id);
}

function init() {
  refreshTemplates().catch((e) => alert("加载模版列表失败: " + e));
  refreshPresets().catch((e) => alert("加载预设列表失败: " + e));
  $("btnLoad").addEventListener("click", () =>
    loadTemplate().catch((e) => alert(e.message || e))
  );
  $("btnSave").addEventListener("click", () =>
    save().catch((e) => alert(e.message || e))
  );
  $("btnFull").addEventListener("click", () =>
    runRender("full").catch((e) => alert(e.message || e))
  );
  $("btnP7").addEventListener("click", () =>
    runRender("pipeline07").catch((e) => alert(e.message || e))
  );
  $("btnPreview").addEventListener("click", () =>
    setPlayerSrc($("previewPath").value)
  );
  const addBtn = $("btnSceneAdd");
  const dupBtn = $("btnSceneDup");
  if (addBtn) addBtn.addEventListener("click", addScene);
  if (dupBtn) dupBtn.addEventListener("click", dupLastScene);
  const btnDup = $("btnDup");
  if (btnDup) {
    btnDup.addEventListener("click", () =>
      duplicateTemplate().catch((e) => alert(e.message || e))
    );
  }
  const btnAj = $("btnApplyJson");
  if (btnAj) btnAj.addEventListener("click", applyRawJson);
  const btnFj = $("btnFmtJson");
  if (btnFj) btnFj.addEventListener("click", fmtRawJson);
  const btnV = $("btnValidate");
  if (btnV) btnV.addEventListener("click", () => runValidate().catch((e) => alert(e.message || e)));
  const btnD = $("btnDiffDisk");
  if (btnD) btnD.addEventListener("click", () => runDiffDisk().catch((e) => alert(e.message || e)));
  const btnPa = $("btnPresetApply");
  if (btnPa) btnPa.addEventListener("click", () => applyPreset().catch((e) => alert(e.message || e)));
  const btnPs = $("btnPresetSave");
  if (btnPs) btnPs.addEventListener("click", () => savePreset().catch((e) => alert(e.message || e)));
  const btnPd = $("btnPresetDel");
  if (btnPd) btnPd.addEventListener("click", () => deletePreset().catch((e) => alert(e.message || e)));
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
}

init();
