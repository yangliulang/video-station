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

function formToConfig() {
  if (!cfg) cfg = {};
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
  formToConfig();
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
}

init();
