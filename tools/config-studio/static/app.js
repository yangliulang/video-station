const $ = (id) => document.getElementById(id);

let currentPath = "";
let cfg = null;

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
  rows.forEach((row) => {
    const text = row.querySelector(".scene-text")?.value ?? "";
    const gapEl = row.querySelector(".scene-gap");
    const gap =
      gapEl && gapEl.value !== "" ? parseFloat(gapEl.value) : undefined;
    const rc = row.querySelector(".scene-rc")?.checked;
    const brRaw = row.querySelector(".scene-bridge-json")?.value?.trim();
    const o = { text };
    if (gap !== undefined && !Number.isNaN(gap)) o.gap_after_sec = gap;
    if (rc) o.render_continue = true;
    if (brRaw) {
      try {
        o.bridge_after = JSON.parse(brRaw);
      } catch (e) {
        throw new Error("bridge_after JSON 无效：" + (e && e.message));
      }
    }
    next.push(o);
  });
  cfg.scenes = next;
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
    head.appendChild(bUp);
    head.appendChild(bDn);
    head.appendChild(bDel);
    const ta = document.createElement("textarea");
    ta.className = "scene-text";
    ta.value = sc.text != null ? String(sc.text) : "";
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
    row.appendChild(ta);
    row.appendChild(row3);
    row.appendChild(det);
    box.appendChild(row);
    bUp.addEventListener("click", () => moveScene(i, -1));
    bDn.addEventListener("click", () => moveScene(i, 1));
    bDel.addEventListener("click", () => deleteScene(i));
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
  return cfg;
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
  $("rawJson").value = JSON.stringify(cfg, null, 2);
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
  $("rawJson").value = JSON.stringify(cfg, null, 2);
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
}

init();
