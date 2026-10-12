const $ = (id) => document.getElementById(id);

/** store-local 仅常量：不读 cfg、不 merge 画布；画布缺失时用 DEFAULT_CANVAS。供插入钩子预填。 */
const DEFAULT_HOOK_MEDIA_OVERLAY_CFG = Object.freeze({
  media_fill_canvas: false,
});

const DEFAULT_CANVAS_MEDIA_OVERLAY = Object.freeze({
  width: 1280,
  height: 720,
});

/** 无 cfg 时 media_fill_canvas 等回退 */
function defaultHookMediaOverlayFromCanvas() {
  if (!cfg) {
    return DEFAULT_HOOK_MEDIA_OVERLAY_CFG;
  }
  const canvas = cfg?.canvas;
  return {
    media_fill_canvas: false,
    width: canvas?.width ?? DEFAULT_CANVAS_MEDIA_OVERLAY.width,
    height: canvas?.height ?? DEFAULT_CANVAS_MEDIA_OVERLAY.height,
  };
}

/**
 * 文本域随内容增高（有上限，超出后出现纵向滚动条）。
 * @param {HTMLTextAreaElement} el
 * @param {{ minHeightPx?: number, maxHeightPx?: number, rootDetails?: HTMLDetailsElement, onAfterLayout?: (el: HTMLTextAreaElement) => void }} opts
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
    if (typeof opts.onAfterLayout === "function") opts.onAfterLayout(el);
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
const CS_LAST_TEMPLATE_PATH_KEY = "configStudio.lastTemplatePath";
const CS_LAST_SCENE_INDEX_PREFIX = "configStudio.lastSceneIdx:";
const CS_SCENE_PANEL_OPEN_PREFIX = "configStudio.scenePanelOpen:";
const CS_SOLO_SCENE_RENDER_TOGGLE_KEY = "configStudio.soloSceneRenderToggle";
const CS_RENDER_THROUGH_CURRENT_SCENE_KEY =
  "configStudio.renderThroughCurrentSceneToggle";
const CS_MINIMAX_VOICE_BY_TEMPLATE_KEY = "configStudio.minimaxVoiceIdByTemplate";
/** MiniMax T2A：正文内括号语气词仅官方支持下列模型（与 pipeline 文档一致）。 */
const MINIMAX_PROSODY_TAG_MODELS = new Set([
  "speech-2.8-hd",
  "speech-2.8-turbo",
]);
/** [插入串, 中文说明]，顺序与开放平台语气词列表一致。 */
const MINIMAX_PROSODY_TAGS = [
  ["(laughs)", "笑声"],
  ["(chuckle)", "轻笑"],
  ["(coughs)", "咳嗽"],
  ["(clear-throat)", "清嗓子"],
  ["(groans)", "呻吟"],
  ["(breath)", "正常换气"],
  ["(pant)", "喘气"],
  ["(inhale)", "吸气"],
  ["(exhale)", "呼气"],
  ["(gasps)", "倒吸气"],
  ["(sniffs)", "吸鼻子"],
  ["(sighs)", "叹气"],
  ["(snorts)", "喷鼻息"],
  ["(burps)", "打嗝"],
  ["(lip-smacking)", "咂嘴"],
  ["(humming)", "哼唱"],
  ["(hissing)", "嘶嘶声"],
  ["(emm)", "嗯"],
  ["(whistles)", "口哨"],
  ["(sneezes)", "喷嚏"],
  ["(crying)", "抽泣"],
  ["(applause)", "鼓掌"],
];
const CS_THEME_MODE_KEY = "configStudio.themeMode";
const CS_CARD_RAIL_COLLAPSE_STATE_PREFIX = "configStudio.cardRailCollapsed:";
/** LongCat 批量渲染：刷新后恢复轮询的 job_id（服务端进程重启后可失效，轮询到 404 会清除）。 */
const CS_WS_LC_BATCH_JOB_ID_KEY = "configStudio.wsLcBatchJobId";
/** 最近一次成功的 batch/plan 响应（避免重复请求；与界面 JSON 预区同步）。 */
let wsLcBatchCachedPlan = null;
let wsLcBatchCachedPlanPath = "";
/** WaveSpeed LongCat 参数持久化 key（参考图直链 / 生成参数） */
const CS_WS_INF_STATE_KEY = "configStudio.wsInfState";
/** InfiniteTalk 远程渲染最近一次任务；失败/取消也保留，便于刷新后查看日志和重试判断。 */
const CS_INF_LAST_RENDER_SESSION_KEY = "configStudio.infLastRenderSession";
/** 素材/音效路径行：用户点「清除」后置位，保存时写入 JSON ``null``，渲染侧不再回落根级合并默认。 */
const PATH_ROW_EXPLICIT_OFF = "data-explicit-path-off";

function pathRowSetExplicitOff(row, on) {
  if (!row || !row.classList || !row.classList.contains("hw-media-path-row")) return;
  if (on) row.setAttribute(PATH_ROW_EXPLICIT_OFF, "1");
  else row.removeAttribute(PATH_ROW_EXPLICIT_OFF);
}

function pathRowIsExplicitOff(row) {
  return row != null && row.getAttribute(PATH_ROW_EXPLICIT_OFF) === "1";
}

function wirePathRowClearAndExplicitOff() {
  document.body.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-path-row-clear]");
    if (!btn) return;
    const row = btn.closest(".hw-media-path-row");
    if (!row) return;
    ev.preventDefault();
    row.querySelectorAll("input[type=text]").forEach((inp) => {
      inp.value = "";
    });
    row.querySelectorAll("input[type=file]").forEach((fp) => {
      fp.value = "";
    });
    pathRowSetExplicitOff(row, true);
  });
  document.body.addEventListener(
    "input",
    (ev) => {
      const t = ev.target;
      if (!t || t.tagName !== "INPUT") return;
      const row = t.closest(".hw-media-path-row");
      if (!row || !pathRowIsExplicitOff(row)) return;
      if (t.type === "text" || t.type === "search" || t.type === "url")
        pathRowSetExplicitOff(row, false);
    },
    true
  );
  document.body.addEventListener(
    "change",
    (ev) => {
      const t = ev.target;
      if (!t || t.tagName !== "INPUT" || t.type !== "file") return;
      const row = t.closest(".hw-media-path-row");
      if (!row || !pathRowIsExplicitOff(row)) return;
      pathRowSetExplicitOff(row, false);
    },
    true
  );
}

const DEV_RELOAD_POLL_MS = 1200;
let devReloadTimer = null;
let devReloadToken = "";
let devReloadBusy = false;
let devReloadEnabled = null;
/** 口播预览 blob URL；避免 <audio src=/api/preview> 流式 Range 缓冲耗尽后随机断播 */
let previewAudioBlobUrl = "";
let previewAudioLoadSeq = 0;
let _themeMediaQuery = null;
let _themeMode = "auto";
const THEME_TOGGLE_ICON_PATHS = {
  auto:
    '<rect x="3" y="4" width="18" height="13" rx="2"></rect><path d="M8 20h8"></path><path d="M12 17v3"></path>',
  light:
    '<circle cx="12" cy="12" r="4"></circle><path d="M12 2v2"></path><path d="M12 20v2"></path><path d="M4.93 4.93l1.41 1.41"></path><path d="M17.66 17.66l1.41 1.41"></path><path d="M2 12h2"></path><path d="M20 12h2"></path><path d="M4.93 19.07l1.41-1.41"></path><path d="M17.66 6.34l1.41-1.41"></path>',
  dark:
    '<path d="M21 12.79A9 9 0 1 1 11.21 3c0 4.97 4.03 9 9 9 .27 0 .53-.01.79-.05z"></path>',
};
const _nativeAlert =
  typeof window !== "undefined" && typeof window.alert === "function"
    ? window.alert.bind(window)
    : null;
let _siteDialogUi = null;
let _siteDialogQueue = Promise.resolve();

function getEffectiveTheme(mode) {
  if (mode === "light" || mode === "dark") return mode;
  const preferDark =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches;
  return preferDark ? "dark" : "light";
}

function updateThemeToggleLabel() {
  const btn = $("themeToggleBtn");
  if (!btn) return;
  const effective = getEffectiveTheme(_themeMode);
  const modeText =
    _themeMode === "auto" ? `跟随系统（当前${effective === "dark" ? "深色" : "浅色"}）` : _themeMode === "dark" ? "深色" : "浅色";
  const iconPaths =
    THEME_TOGGLE_ICON_PATHS[_themeMode] || THEME_TOGGLE_ICON_PATHS.auto;
  setButtonIconContent(btn, iconPaths, "主题： " + modeText);
  btn.title = "切换主题：跟随系统 / 浅色 / 深色";
  btn.setAttribute("aria-label", "切换主题，当前：" + modeText);
}

function applyThemeMode(mode, { persist = false } = {}) {
  _themeMode = mode === "light" || mode === "dark" ? mode : "auto";
  const effective = getEffectiveTheme(_themeMode);
  const root = document.documentElement;
  root.setAttribute("data-theme-mode", _themeMode);
  root.setAttribute("data-theme", effective);
  if (persist) {
    try {
      localStorage.setItem(CS_THEME_MODE_KEY, _themeMode);
    } catch (_) {}
  }
  updateThemeToggleLabel();
}

function initThemeToggle() {
  const btn = $("themeToggleBtn");
  if (!btn) return;
  let saved = "auto";
  try {
    const raw = localStorage.getItem(CS_THEME_MODE_KEY) || "";
    if (raw === "light" || raw === "dark" || raw === "auto") saved = raw;
  } catch (_) {}
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    _themeMediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    const onSystemThemeChange = () => {
      if (_themeMode === "auto") applyThemeMode("auto");
    };
    if (typeof _themeMediaQuery.addEventListener === "function") {
      _themeMediaQuery.addEventListener("change", onSystemThemeChange);
    } else if (typeof _themeMediaQuery.addListener === "function") {
      _themeMediaQuery.addListener(onSystemThemeChange);
    }
  }
  applyThemeMode(saved);
  btn.addEventListener("click", () => {
    const next =
      _themeMode === "auto"
        ? (getEffectiveTheme("auto") === "dark" ? "light" : "dark")
        : _themeMode === "light"
          ? "dark"
          : "auto";
    applyThemeMode(next, { persist: true });
  });
}

function _ensureSiteDialogUi() {
  if (_siteDialogUi) return _siteDialogUi;
  const root = document.createElement("dialog");
  root.className = "cs-modal-root";
  root.innerHTML =
    '<div class="cs-modal-backdrop" data-role="backdrop"></div>' +
    '<div class="cs-modal-panel" role="dialog" aria-modal="true" aria-labelledby="csModalTitle">' +
    '  <h3 id="csModalTitle" class="cs-modal-title"></h3>' +
    '  <pre class="cs-modal-message"></pre>' +
    '  <div class="cs-modal-actions">' +
    '    <button type="button" class="btn-mini cs-modal-cancel">取消</button>' +
    '    <button type="button" class="btn-mini cs-modal-alt">仅渲染</button>' +
    '    <button type="button" class="btn-mini primary cs-modal-ok">确定</button>' +
    "  </div>" +
    "</div>";
  document.body.appendChild(root);
  _siteDialogUi = {
    root,
    panel: root.querySelector(".cs-modal-panel"),
    backdrop: root.querySelector('[data-role="backdrop"]'),
    title: root.querySelector(".cs-modal-title"),
    message: root.querySelector(".cs-modal-message"),
    ok: root.querySelector(".cs-modal-ok"),
    cancel: root.querySelector(".cs-modal-cancel"),
    alt: root.querySelector(".cs-modal-alt"),
  };
  return _siteDialogUi;
}

function _siteDialogWaitTransition(root) {
  return new Promise((resolve) => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      root.removeEventListener("transitionend", onEnd);
      resolve();
    };
    const onEnd = (ev) => {
      if (ev.target === root) finish();
    };
    root.addEventListener("transitionend", onEnd);
    setTimeout(finish, 260);
  });
}

function _enqueueSiteDialog(task) {
  const run = _siteDialogQueue.then(task, task);
  _siteDialogQueue = run.catch(() => {});
  return run;
}

function _openSiteDialog({
  title = "提示",
  message = "",
  okText = "确定",
  cancelText = "取消",
  altText = "",
  showCancel = false,
  showAlt = false,
  danger = false,
}) {
  return new Promise((resolve) => {
    const ui = _ensureSiteDialogUi();
    const hasAltText = String(altText || "").trim().length > 0;
    ui.title.textContent = String(title || "提示");
    ui.message.textContent = String(message || "");
    ui.ok.textContent = String(okText || "确定");
    ui.cancel.textContent = String(cancelText || "取消");
    ui.alt.textContent = hasAltText ? String(altText || "") : "";
    ui.cancel.hidden = !showCancel;
    ui.alt.hidden = !(showAlt && hasAltText);
    ui.ok.classList.toggle("btn-danger", !!danger);
    if (typeof ui.root.showModal === "function" && !ui.root.open) {
      try {
        ui.root.showModal();
      } catch (_) {
        // ignore and fallback to non-modal open
      }
    }
    if (!ui.root.open) {
      ui.root.setAttribute("open", "open");
    }
    requestAnimationFrame(() => {
      ui.root.classList.add("is-open");
      ui.panel?.focus?.();
    });

    let closed = false;
    const close = async (result) => {
      if (closed) return;
      closed = true;
      document.removeEventListener("keydown", onKey, true);
      ui.ok.removeEventListener("click", onOk);
      ui.cancel.removeEventListener("click", onCancel);
      ui.alt.removeEventListener("click", onAlt);
      ui.backdrop.removeEventListener("click", onBackdrop);
      ui.root.removeEventListener("cancel", onNativeCancel);
      ui.root.classList.remove("is-open");
      await _siteDialogWaitTransition(ui.root);
      if (ui.root.open) {
        try {
          ui.root.close();
        } catch (_) {
          ui.root.removeAttribute("open");
        }
      }
      resolve(result);
    };
    const onOk = () => void close(true);
    const onCancel = () => void close(false);
    const onAlt = () => void close("alt");
    const onBackdrop = () => void close(false);
    const onNativeCancel = (ev) => {
      ev.preventDefault();
      void close(false);
    };
    const onKey = (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        void close(false);
      }
      if (ev.key === "Enter" && !showCancel) {
        ev.preventDefault();
        void close(true);
      }
    };
    ui.ok.addEventListener("click", onOk);
    ui.cancel.addEventListener("click", onCancel);
    ui.alt.addEventListener("click", onAlt);
    ui.backdrop.addEventListener("click", onBackdrop);
    ui.root.addEventListener("cancel", onNativeCancel);
    document.addEventListener("keydown", onKey, true);
  });
}

function showSiteAlert(message, title = "提示") {
  return _enqueueSiteDialog(() =>
    _openSiteDialog({
      title,
      message: String(message || ""),
      okText: "我知道了",
      showCancel: false,
    }).then(() => undefined)
  );
}

function showSiteConfirm(message, opts = {}) {
  return _enqueueSiteDialog(() =>
    _openSiteDialog({
      title: opts.title || "请确认",
      message: String(message || ""),
      okText: opts.okText || "确定",
      cancelText: opts.cancelText || "取消",
      showCancel: true,
      danger: !!opts.danger,
    }).then((ok) => !!ok)
  );
}

function showSiteChoice(message, opts = {}) {
  return _enqueueSiteDialog(() =>
    _openSiteDialog({
      title: opts.title || "请选择",
      message: String(message || ""),
      okText: opts.okText || "确定",
      altText: opts.altText || "其他选项",
      cancelText: opts.cancelText || "取消",
      showCancel: true,
      showAlt: true,
      danger: !!opts.danger,
    }).then((v) => (v === true ? "ok" : v === "alt" ? "alt" : "cancel"))
  );
}

if (typeof window !== "undefined") {
  window.alert = (message) => {
    void showSiteAlert(message).catch(() => {
      if (_nativeAlert) _nativeAlert(String(message || ""));
    });
  };
}

/** 按钮：内联 SVG（currentColor）+ 文案 */
function setButtonIconContent(btn, pathsInner, label) {
  if (!btn) return;
  btn.textContent = "";
  const ico = document.createElement("span");
  ico.className = "btn-ico";
  ico.setAttribute("aria-hidden", "true");
  ico.innerHTML =
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
    pathsInner +
    "</svg>";
  btn.appendChild(ico);
  btn.appendChild(document.createTextNode(label));
}

/** 界面共用图标 path（24×24，stroke） */
const UI_ICONS = {
  edit:
    '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
  trash:
    '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  hookClear:
    '<circle cx="12" cy="12" r="10"/><line x1="4.93" x2="19.07" y1="4.93" y2="19.07"/>',
  plus:
    '<line x1="12" x2="12" y1="5" y2="19"/><line x1="5" x2="19" y1="12" y2="12"/>',
  plusCircle:
    '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="16"/><line x1="8" x2="16" y1="12" y2="12"/>',
  cog:
    '<circle cx="12" cy="12" r="3"/><path d="M12 1v2m0 18v2M4.22 4.22l1.42 1.42m12.72 12.72 1.42 1.42M1 12h2m18 0h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/>',
  aiSuggest:
    '<path d="M12 3l1.73 5.58L19 11l-5.27 2.42L12 18l-1.73-4.58L5 11l5.27-2.42L12 3z"/><circle cx="19" cy="5" r="1.25"/><circle cx="5" cy="19" r="1"/>',
  load:
    '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
  /** 上传到远端（向上进入托盘） */
  upload:
    '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 14 12 9 7 14"/><line x1="12" x2="12" y1="9" y2="21"/>',
  /** 提交云端渲染（云 + 上行箭头，区别于普通上传） */
  cloudRender:
    '<path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z"/><line x1="12" x2="12" y1="16" y2="11"/><polyline points="9 13 12 10 15 13"/>',
  save:
    '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/>',
  refresh:
    '<path d="M23 4v6h-6"/><path d="M1 20v-6h6"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>',
  play: '<polygon points="5 3 19 12 5 21 5 3"/>',
  layers:
    '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
  folder:
    '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  /** 弧形加载（配合按钮 CSS 旋转） */
  loader: '<path d="M21 12a9 9 0 1 1-6.219-8.56"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  filePlus:
    '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" x2="12" y1="18" y2="12"/><line x1="9" x2="15" y1="15" y2="15"/>',
  x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
  /** 主界面卡片标题（与按钮同 stroke 风格） */
  headingTpl:
    '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="14" y2="17"/><line x1="8" y1="9" x2="12" y2="9"/>',
  headingScenes:
    '<rect x="3" y="4" width="18" height="7" rx="1.5"/><rect x="3" y="13" width="18" height="7" rx="1.5"/>',
  headingEditScene:
    '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
  headingPreview:
    '<rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/>',
  headingSceneTitle:
    '<path d="M4 7h16"/><path d="M4 12h12"/><path d="M4 17h14"/>',
  headingHooksDefaults:
    '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="16"/><line x1="8" x2="16" y1="12" y2="12"/><path d="M9 9l2-2l2 2"/><path d="M15 15l-2 2l-2-2"/>',
  headingHotwordsDefaults:
    '<path d="M4 20h10"/><path d="M6 16l7-13 4 4-7 13H6z"/><path d="M14.5 3.5L18 7"/>',
  headingBackground:
    '<rect x="3" y="3" width="18" height="18" rx="2"/><rect x="7" y="7" width="10" height="10" rx="1.5"/>',
  headingAudioLib:
    '<path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
  headingWsLongcat:
    '<rect x="2" y="5" width="20" height="14" rx="2"/><circle cx="12" cy="12" r="3"/><path d="M8 21h8"/><path d="M12 17v4"/>',
};
const CS_CARD_COLLAPSE_STATE_PREFIX = "configStudio.cardCollapsed:";
/** 主界面 / 弹窗内静态 <details>：1=展开，0=收起（与分镜 panel 记忆一致，与卡片折叠键相反） */
const CS_UI_DETAILS_OPEN_PREFIX = "configStudio.uiDetailsOpen:";

/** 卡片区块标题左侧图标（与 setButtonIconContent 同款 SVG 参数） */
function prependCardHeadingIcon(h2, pathsInner) {
  if (!h2 || !pathsInner) return;
  if (h2.querySelector(".card-heading-ico")) return;
  const wrap = document.createElement("span");
  wrap.className = "card-heading-ico";
  wrap.setAttribute("aria-hidden", "true");
  wrap.innerHTML =
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
    pathsInner +
    "</svg>";
  h2.insertBefore(wrap, h2.firstChild);
}

function applyConfigStudioHeadingIcons() {
  prependCardHeadingIcon($("headingTplSceneEdit"), UI_ICONS.layers);
  prependCardHeadingIcon($("headingConfigTpl"), UI_ICONS.headingTpl);
  prependCardHeadingIcon($("headingHooksDefaults"), UI_ICONS.headingHooksDefaults);
  prependCardHeadingIcon(
    $("headingHotwordsDefaults"),
    UI_ICONS.headingHotwordsDefaults
  );
  prependCardHeadingIcon($("headingBackground"), UI_ICONS.headingBackground);
  prependCardHeadingIcon($("headingScenesPick"), UI_ICONS.headingScenes);
  prependCardHeadingIcon($("headingSceneTitle"), UI_ICONS.headingSceneTitle);
  prependCardHeadingIcon($("headingEditScene"), UI_ICONS.headingEditScene);
  prependCardHeadingIcon($("headingPreview"), UI_ICONS.headingPreview);
  prependCardHeadingIcon($("headingAudioLib"), UI_ICONS.headingAudioLib);
  prependCardHeadingIcon($("headingWsLongcat"), UI_ICONS.headingWsLongcat);
}

/** 主界面各卡片：标题栏右侧折叠/展开 */
function wireCardPanelCollapses() {
  const chevron =
    '<polyline points="6 9 12 15 18 9"/>';
  const storageKeyOf = (bodyId) =>
    bodyId ? CS_CARD_COLLAPSE_STATE_PREFIX + bodyId : "";
  const loadCollapsedState = (bodyId) => {
    const key = storageKeyOf(bodyId);
    if (!key) return null;
    try {
      const raw = localStorage.getItem(key);
      if (raw === "1") return true;
      if (raw === "0") return false;
      return null;
    } catch (e) {
      return null;
    }
  };
  const saveCollapsedState = (bodyId, collapsed) => {
    const key = storageKeyOf(bodyId);
    if (!key) return;
    try {
      localStorage.setItem(key, collapsed ? "1" : "0");
    } catch (e) {
      /* ignore */
    }
  };
  document.querySelectorAll(".card-collapse-btn").forEach((btn) => {
    if (btn.dataset.wiredCollapse) return;
    btn.dataset.wiredCollapse = "1";
    const ico = document.createElement("span");
    ico.className = "card-collapse-ico";
    ico.setAttribute("aria-hidden", "true");
    ico.innerHTML =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      chevron +
      "</svg>";
    btn.appendChild(ico);
    const section = btn.closest(".card");
    const bodyId = btn.getAttribute("aria-controls");
    const body = bodyId ? document.getElementById(bodyId) : null;
    if (!section || !body) return;
    const rememberedCollapsed = loadCollapsedState(bodyId);
    if (section.classList.contains("tpl-scene-edit-shell")) {
      if (rememberedCollapsed !== null) {
        section.classList.toggle("card--collapsed", rememberedCollapsed);
      }
    } else if (rememberedCollapsed !== null) {
      section.classList.toggle("card--collapsed", rememberedCollapsed);
    } else {
      section.classList.add("card--collapsed");
    }
    const syncAria = () => {
      const collapsed = section.classList.contains("card--collapsed");
      btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
      btn.setAttribute("aria-label", collapsed ? "展开此面板" : "折叠此面板");
    };
    syncAria();
    btn.addEventListener("click", () => {
      section.classList.toggle("card--collapsed");
      saveCollapsedState(bodyId, section.classList.contains("card--collapsed"));
      syncAria();
    });
  });
}

function wireAudioRailHorizontalCollapses() {
  const railCardIds = ["audioLibraryCard", "systemFontsCard"];
  const main = document.querySelector("main.layout-studio");
  const storageKeyOf = (cardId) =>
    cardId ? CS_CARD_RAIL_COLLAPSE_STATE_PREFIX + cardId : "";
  const loadState = (cardId) => {
    try {
      const raw = localStorage.getItem(storageKeyOf(cardId));
      if (raw === "1") return true;
      if (raw === "0") return false;
    } catch (e) {
      /* ignore */
    }
    return false;
  };
  const saveState = (cardId, collapsed) => {
    try {
      localStorage.setItem(storageKeyOf(cardId), collapsed ? "1" : "0");
    } catch (e) {
      /* ignore */
    }
  };
  const syncRailWidth = () => {
    if (!main) return;
    const allCollapsed = railCardIds.every((id) => {
      const card = $(id);
      return !!(card && card.classList.contains("card--rail-collapsed"));
    });
    main.classList.toggle("layout-studio--audio-rail-narrow", allCollapsed);
  };
  const syncButton = (card, btn) => {
    const collapsed = card.classList.contains("card--rail-collapsed");
    btn.setAttribute("aria-pressed", collapsed ? "true" : "false");
    btn.setAttribute("aria-label", collapsed ? "横向展开侧栏面板" : "横向收起侧栏面板");
    btn.title = collapsed ? "横向展开侧栏面板" : "横向收起侧栏面板";
  };

  document.querySelectorAll(".card-rail-collapse-btn").forEach((btn) => {
    if (btn.dataset.wiredRailCollapse) return;
    btn.dataset.wiredRailCollapse = "1";
    const cardId = btn.getAttribute("data-rail-collapse-card") || "";
    const card = cardId ? $(cardId) : btn.closest(".card");
    if (!card || !card.id) return;
    const ico = document.createElement("span");
    ico.className = "card-rail-collapse-ico";
    ico.setAttribute("aria-hidden", "true");
    ico.innerHTML =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<rect x="3" y="4" width="18" height="16" rx="2"/>' +
      '<line x1="15" y1="4" x2="15" y2="20"/>' +
      '<polyline points="11 9 8 12 11 15"/>' +
      "</svg>";
    btn.appendChild(ico);
    card.classList.toggle("card--rail-collapsed", loadState(card.id));
    syncButton(card, btn);
    btn.addEventListener("click", () => {
      card.classList.toggle("card--rail-collapsed");
      saveState(card.id, card.classList.contains("card--rail-collapsed"));
      syncButton(card, btn);
      syncRailWidth();
    });
  });
  syncRailWidth();
}

const AUDIO_LIB_MAX_RESULTS = 280;
/** manifest 中视为配乐/长音乐（非短音效）；与生成脚本写入的 kind 一致 */
const AUDIO_LIB_MUSIC_KINDS = new Set(["coverr_music", "music"]);

function wireAudioLibraryBrowser() {
  const listEl = $("audioLibList");
  const inp = $("audioLibSearch");
  const metaEl = $("audioLibMeta");
  const audioEl = $("audioLibPlayer");
  const btnRandomMusic = $("audioLibRandomMusicBtn");
  if (!listEl || !inp || !audioEl) return;

  let manifest = null;
  let loadPromise = null;
  let playingSub = "";
  /** 随心听：曲终自动随机下一首；点列表/试听任意条目则退出 */
  let shuffleListenActive = false;
  let debounceTimer = 0;

  function searchableText(entry) {
    const tags = Array.isArray(entry.tags) ? entry.tags.join(" ") : "";
    return [
      entry.title,
      entry.slug,
      entry.zh_note,
      entry.filename,
      entry.path,
      entry.primary_tag,
      entry.kind,
      tags,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
  }

  async function ensureManifest() {
    if (manifest) return manifest;
    if (!loadPromise) {
      loadPromise = api("/api/audio/manifest")
        .then((data) => {
          manifest = Array.isArray(data) ? data : [];
          return manifest;
        })
        .catch((e) => {
          loadPromise = null;
          throw e;
        });
    }
    return loadPromise;
  }

  function tokens(q) {
    return String(q || "")
      .toLowerCase()
      .trim()
      .split(/\s+/)
      .filter(Boolean);
  }

  function filterEntries(q) {
    const toks = tokens(q);
    if (!manifest || !manifest.length) return [];
    if (!toks.length) return manifest.slice();
    return manifest.filter((e) => {
      const hay = searchableText(e);
      return toks.every((t) => hay.includes(t));
    });
  }

  function repoRelativePath(entry) {
    const sub = String(entry.path || "").replace(/^\/+/, "");
    if (!sub) return "";
    return "audio/" + sub;
  }

  function syncPlayingRow() {
    listEl.querySelectorAll(".audio-lib-row").forEach((row) => {
      const sub = row.dataset.manifestPath || "";
      row.classList.toggle(
        "is-playing",
        Boolean(sub && sub === playingSub && !audioEl.paused)
      );
    });
  }

  /** @param {{ fromRandomMusicQueue?: boolean }} [opts] */
  function playEntry(entry, opts = {}) {
    if (!opts.fromRandomMusicQueue) shuffleListenActive = false;
    const sub = String(entry.path || "").replace(/^\/+/, "");
    if (!sub) return;
    const url = "/api/audio/file?path=" + encodeURIComponent(sub);
    if (playingSub === sub) {
      if (audioEl.paused) void audioEl.play().catch(() => {});
      else audioEl.pause();
    } else {
      playingSub = sub;
      audioEl.src = url;
      void audioEl.play().catch(() => {});
    }
    syncPlayingRow();
  }

  async function copyEntry(entry) {
    const rel = repoRelativePath(entry);
    if (!rel) return;
    try {
      await navigator.clipboard.writeText(rel);
      if (metaEl) metaEl.textContent = "已复制：" + rel;
    } catch (_) {
      if (metaEl) metaEl.textContent = "无法写入剪贴板，路径：" + rel;
    }
  }

  function render() {
    const q = inp.value;
    let rows = filterEntries(q);
    const totalMatched = rows.length;
    const truncated = totalMatched > AUDIO_LIB_MAX_RESULTS;
    rows = rows.slice(0, AUDIO_LIB_MAX_RESULTS);
    if (metaEl && manifest) {
      const qt = q.trim();
      if (!qt) {
        metaEl.textContent =
          manifest.length > AUDIO_LIB_MAX_RESULTS
            ? `共 ${manifest.length} 条，列出前 ${AUDIO_LIB_MAX_RESULTS} 条（输入关键词以筛选）`
            : `共 ${manifest.length} 条`;
      } else if (truncated) {
        metaEl.textContent = `匹配 ${totalMatched} 条（仅显示前 ${AUDIO_LIB_MAX_RESULTS} 条，请缩小关键词）`;
      } else {
        metaEl.textContent = `匹配 ${totalMatched} 条`;
      }
    }
    listEl.innerHTML = "";
    const frag = document.createDocumentFragment();
    for (const e of rows) {
      const sub = String(e.path || "").replace(/^\/+/, "");
      if (!sub) continue;
      const rel = repoRelativePath(e);
      const row = document.createElement("div");
      row.className = "audio-lib-row";
      row.setAttribute("role", "listitem");
      row.tabIndex = 0;
      row.dataset.manifestPath = sub;

      const main = document.createElement("div");
      main.className = "audio-lib-row-main";
      const title = document.createElement("div");
      title.className = "audio-lib-row-title";
      title.textContent = e.zh_note || e.title || e.filename || e.path;
      const subEl = document.createElement("div");
      subEl.className = "audio-lib-row-sub";
      subEl.textContent =
        rel + (e.kind ? " · " + String(e.kind) : "") + (e.primary_tag ? " · " + e.primary_tag : "");
      main.appendChild(title);
      main.appendChild(subEl);

      const actions = document.createElement("div");
      actions.className = "audio-lib-row-actions";

      const btnPlay = document.createElement("button");
      btnPlay.type = "button";
      btnPlay.className = "btn-mini";
      btnPlay.textContent = "试听";
      btnPlay.addEventListener("click", (ev) => {
        ev.stopPropagation();
        playEntry(e);
      });

      const btnCopy = document.createElement("button");
      btnCopy.type = "button";
      btnCopy.className = "btn-mini";
      btnCopy.textContent = "复制路径";
      btnCopy.addEventListener("click", (ev) => {
        ev.stopPropagation();
        void copyEntry(e);
      });

      actions.appendChild(btnPlay);
      actions.appendChild(btnCopy);
      row.appendChild(main);
      row.appendChild(actions);

      row.addEventListener("click", () => playEntry(e));
      row.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          playEntry(e);
        }
      });

      frag.appendChild(row);
    }
    listEl.appendChild(frag);
    syncPlayingRow();
  }

  async function refreshFromManifest() {
    try {
      await ensureManifest();
      render();
    } catch (e) {
      if (metaEl) metaEl.textContent = "加载失败：" + (e.message || e);
    }
  }

  function musicScoreEntries() {
    if (!manifest || !manifest.length) return [];
    return manifest.filter((e) => {
      const k = e && e.kind;
      return typeof k === "string" && AUDIO_LIB_MUSIC_KINDS.has(k);
    });
  }

  /**
   * @param {string | undefined} excludeSubOpt 指定上一首 path（曲终连播时传入，避免与 playingSub 清空竞态）
   */
  async function playRandomMusicTrack(excludeSubOpt) {
    try {
      await ensureManifest();
      const pool = musicScoreEntries();
      if (!pool.length) {
        shuffleListenActive = false;
        if (metaEl) {
          metaEl.textContent =
            "随心听：暂无可用长音乐（manifest 需含 kind 为 coverr_music / music）";
        }
        return;
      }
      shuffleListenActive = true;
      const exclude =
        excludeSubOpt !== undefined && excludeSubOpt !== null
          ? String(excludeSubOpt).replace(/^\/+/, "")
          : String(playingSub || "").replace(/^\/+/, "");
      let choices = pool;
      if (pool.length > 1 && exclude) {
        const filtered = pool.filter((e) => {
          const sub = String(e.path || "").replace(/^\/+/, "");
          return sub && sub !== exclude;
        });
        if (filtered.length) choices = filtered;
      }
      const pick = choices[Math.floor(Math.random() * choices.length)];
      const label =
        (pick.zh_note && String(pick.zh_note).trim()) ||
        (pick.title && String(pick.title).trim()) ||
        pick.filename ||
        pick.path ||
        "配乐";
      if (metaEl) {
        metaEl.textContent =
          `随心听：${label} · ${repoRelativePath(pick)}` +
          (pool.length > 1 ? "（曲终自动随机下一首）" : "");
      }
      playEntry(pick, { fromRandomMusicQueue: true });
    } catch (e) {
      shuffleListenActive = false;
      if (metaEl) metaEl.textContent = "随心听加载失败：" + (e.message || e);
    }
  }

  if (btnRandomMusic) {
    btnRandomMusic.addEventListener("click", () =>
      void playRandomMusicTrack()
    );
  }

  inp.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => void refreshFromManifest(), 200);
  });

  audioEl.addEventListener("playing", syncPlayingRow);
  audioEl.addEventListener("pause", syncPlayingRow);
  audioEl.addEventListener("ended", () => {
    const chainShuffle = shuffleListenActive;
    const endedSub = playingSub;
    playingSub = "";
    syncPlayingRow();
    if (chainShuffle && endedSub) void playRandomMusicTrack(endedSub);
  });

  void refreshFromManifest();
}

const SYSTEM_FONTS_MAX_RESULTS = 200;
const SYSTEM_FONTS_SAMPLE =
  "永和九年 春和景明 AaBb 0123456789";

function wireSystemFontsBrowser() {
  const card = $("systemFontsCard");
  const listEl = $("systemFontsList");
  const inp = $("systemFontsSearch");
  const metaEl = $("systemFontsMeta");
  if (!card || !listEl || !inp) return;

  let catalog = null;
  let loadPromise = null;
  let debounceTimer = 0;
  let loadedOnce = false;
  const injectedFaceIds = new Set();

  function cssFontFamilyId(name) {
    return (
      "ws-font-" +
      String(name)
        .replace(/[^a-zA-Z0-9_-]/g, "_")
        .slice(0, 80)
    );
  }

  function ensureFontFace(item) {
    const id = cssFontFamilyId(item.name);
    if (injectedFaceIds.has(id)) return id;
    const url =
      "/api/fonts/file?family=" + encodeURIComponent(item.name);
    const style = document.createElement("style");
    style.setAttribute("data-ws-font-face", id);
    style.textContent =
      '@font-face{font-family:"' +
      id.replace(/\\/g, "\\\\").replace(/"/g, '\\"') +
      '";src:url("' +
      url +
      '");font-display:swap;}';
    document.head.appendChild(style);
    injectedFaceIds.add(id);
    return id;
  }

  async function ensureCatalog() {
    if (catalog) return catalog;
    if (!loadPromise) {
      loadPromise = api("/api/fonts/catalog")
        .then((data) => {
          catalog = Array.isArray(data && data.items) ? data.items : [];
          if (metaEl && data && typeof data.count === "number") {
            const src =
              data.source === "fc-list"
                ? "fontconfig（fc-list）"
                : "字库目录扫描";
            metaEl.textContent = `共 ${data.count} 个字体族 · ${src}`;
          }
          return catalog;
        })
        .catch((e) => {
          loadPromise = null;
          throw e;
        });
    }
    return loadPromise;
  }

  function tokens(q) {
    return String(q || "")
      .toLowerCase()
      .trim()
      .split(/\s+/)
      .filter(Boolean);
  }

  function filterItems(q) {
    if (!catalog || !catalog.length) return [];
    const toks = tokens(q);
    if (!toks.length) return catalog.slice();
    return catalog.filter((it) => {
      const hay = [it.name, it.file].filter(Boolean).join(" ").toLowerCase();
      return toks.every((t) => hay.includes(t));
    });
  }

  function render() {
    const q = inp.value;
    let rows = filterItems(q);
    const totalMatched = rows.length;
    const truncated = totalMatched > SYSTEM_FONTS_MAX_RESULTS;
    rows = rows.slice(0, SYSTEM_FONTS_MAX_RESULTS);
    if (metaEl && catalog) {
      const qt = q.trim();
      if (!qt) {
        metaEl.textContent =
          catalog.length > SYSTEM_FONTS_MAX_RESULTS
            ? `共 ${catalog.length} 个字体族，列出前 ${SYSTEM_FONTS_MAX_RESULTS} 个（输入关键词筛选）`
            : `共 ${catalog.length} 个字体族`;
      } else if (truncated) {
        metaEl.textContent = `匹配 ${totalMatched} 个（仅显示前 ${SYSTEM_FONTS_MAX_RESULTS} 个，请缩小关键词）`;
      } else {
        metaEl.textContent = `匹配 ${totalMatched} 个字体族`;
      }
    }
    listEl.innerHTML = "";
    const frag = document.createDocumentFragment();
    for (const it of rows) {
      const faceId = ensureFontFace(it);
      const row = document.createElement("div");
      row.className = "system-fonts-row";
      row.setAttribute("role", "listitem");

      const main = document.createElement("div");
      main.className = "system-fonts-row-main";

      const nameEl = document.createElement("div");
      nameEl.className = "system-fonts-row-name";
      nameEl.textContent = it.name;

      const sample = document.createElement("div");
      sample.className = "system-fonts-row-sample";
      sample.textContent = SYSTEM_FONTS_SAMPLE;
      sample.style.fontFamily = `"${faceId}", ${JSON.stringify(String(it.name))}, sans-serif`;

      const pathEl = document.createElement("div");
      pathEl.className = "system-fonts-row-path";
      pathEl.textContent = it.file || "";

      main.appendChild(nameEl);
      main.appendChild(sample);
      if (it.file) main.appendChild(pathEl);

      const actions = document.createElement("div");
      actions.className = "system-fonts-row-actions";
      const btnCopy = document.createElement("button");
      btnCopy.type = "button";
      btnCopy.className = "btn-mini";
      btnCopy.textContent = "复制族名";
      btnCopy.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        try {
          await navigator.clipboard.writeText(it.name);
          if (metaEl) metaEl.textContent = "已复制族名：" + it.name;
        } catch (_) {
          if (metaEl) metaEl.textContent = "无法写入剪贴板，族名：" + it.name;
        }
      });
      actions.appendChild(btnCopy);

      row.appendChild(main);
      row.appendChild(actions);
      frag.appendChild(row);
    }
    listEl.appendChild(frag);
  }

  async function refreshCatalog() {
    try {
      await ensureCatalog();
      render();
    } catch (e) {
      if (metaEl) metaEl.textContent = "加载失败：" + (e.message || e);
    }
  }

  async function loadWhenExpanded() {
    if (loadedOnce) return;
    if (card.classList.contains("card--collapsed")) return;
    loadedOnce = true;
    if (metaEl) metaEl.textContent = "正在加载本机字库…";
    await refreshCatalog();
  }

  inp.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      if (catalog) render();
      else void loadWhenExpanded();
    }, 200);
  });

  const collapseBtn = card.querySelector(".card-collapse-btn");
  if (collapseBtn) {
    collapseBtn.addEventListener("click", () => {
      setTimeout(() => void loadWhenExpanded(), 0);
    });
  }
  const obs = new MutationObserver(() => void loadWhenExpanded());
  obs.observe(card, { attributes: true, attributeFilter: ["class"] });
  void loadWhenExpanded();
}

const WS_INF_MAX_AUDIO_SEC = 600;
/** LongCat Avatar 单次建议上限（秒），与服务端及产品页一致 */
const WS_LONGCAT_MAX_AUDIO_SEC = 120;
const WS_MODEL_UUID_LONGCAT = "wavespeed-ai/longcat-avatar";
/** 云接口仅 LongCat；变量保留以兼容零散引用 */
let wsInfMode = "longcat";

function wsInfIsLongcatMode() {
  return true;
}

function wsInfGetMaxAudioSec() {
  return wsInfIsLongcatMode() ? WS_LONGCAT_MAX_AUDIO_SEC : WS_INF_MAX_AUDIO_SEC;
}

const WS_INF_POLL_MS = 2800;
const WS_INF_MAX_POLLS = 480;
const WS_INF_CALC_DEBOUNCE_MS = 420;
/** WaveSpeed center 计价接口：金额为 micro-USD 整数（÷10⁶ 即官网美元价，如 600480 → $0.60048） */
const WS_INF_PRICE_MICRO_UNIT = 1_000_000;
/** 人民币仅为估算展示（非实时汇价） */
const WS_INF_USD_CNY_RATE = 7.2;

/** 本地上传成功后 WaveSpeed 返回的直链（当前本地选择对应的最近一次成功） */
const wsInfRemote = { audio: "", image: "", mask: "" };
/** 各槽最近一次「上传成功」时的直链；勾选「使用云端直链」时计价 / 提交用 */
const wsInfLastCloudUrl = { audio: "", image: "", mask: "" };
/** 与 wsInfLastCloudUrl.audio 同时刻成功的音频时长（秒），供 LongCat 上限与文档口径 */
let wsInfLastCloudAudioDurationSec = null;
/** 音频时长（秒）：上传接口返回的 duration_sec，与 ffprobe 一致，用于估价对照说明 */
let wsInfAudioDurationSec = null;
/** 并发上传时递增世代，仅采纳与当前选择匹配的响应 */
const wsInfUploadGen = { audio: 0, image: 0, mask: 0 };
const WS_INF_BROWSE_BTN_IDS = {
  audio: "wsInfAudioBrowse",
  image: "wsInfImageBrowse",
  mask: "wsInfMaskBrowse",
};
/** @type {Record<string, ReturnType<typeof setTimeout>>} */
let wsInfBrowseDoneTimers = {};
let wsInfCalcTimer = null;
let wsInfCalcSeq = 0;

function wsInfBrowseButton(slot) {
  const id = WS_INF_BROWSE_BTN_IDS[slot];
  return id ? $(id) : null;
}

function wsInfBrowseDoneClear(slot) {
  const t = wsInfBrowseDoneTimers[slot];
  if (t) {
    clearTimeout(t);
    delete wsInfBrowseDoneTimers[slot];
  }
}

function wsInfBrowseBtnSetState(slot, state) {
  const btn = wsInfBrowseButton(slot);
  if (!btn) return;
  const uploading = state === "uploading";
  btn.classList.toggle("ws-inf-browse-btn--busy", uploading);
  btn.disabled = uploading;
  btn.setAttribute("aria-busy", uploading ? "true" : "false");
  if (state === "idle") {
    setButtonIconContent(btn, UI_ICONS.folder, "浏览…");
  } else if (state === "uploading") {
    setButtonIconContent(btn, UI_ICONS.loader, "上传中…");
  } else if (state === "done") {
    setButtonIconContent(btn, UI_ICONS.check, "完成");
  }
}

function wsInfBrowseBtnScheduleIdle(slot, ms = 2200) {
  wsInfBrowseDoneClear(slot);
  wsInfBrowseDoneTimers[slot] = setTimeout(() => {
    wsInfBrowseBtnSetState(slot, "idle");
    delete wsInfBrowseDoneTimers[slot];
  }, ms);
}

function wsInfUploadSlotMarkDone(slot, done) {
  const el = document.querySelector(`label.ws-inf-upload-slot[data-ws-inf-slot="${slot}"]`);
  if (!el) return;
  el.classList.toggle("ws-inf-upload-slot--done", !!done);
}

function wsInfUseSavedCloudChecked() {
  const cb = $("wsInfUseSavedCloud");
  return !!(cb && cb.checked);
}

function wsInfEchoSet(slot, url) {
  const idMap = {
    audio: "wsInfEchoAudio",
    image: "wsInfEchoImage",
    mask: "wsInfEchoMask",
  };
  const el = $(idMap[slot]);
  if (!el) return;
  const u = String(url || "").trim();
  wsInfPreviewSet(slot, u);
  if (!u) {
    el.textContent = "";
    el.hidden = true;
    el.removeAttribute("title");
    return;
  }
  el.textContent = u;
  el.title = u;
  el.hidden = false;
}

function wsInfPreviewSet(slot, url) {
  const idMap = {
    audio: "wsInfPreviewAudio",
    image: "wsInfPreviewImage",
  };
  const el = $(idMap[slot]);
  if (!el) return;
  const u = String(url || "").trim();
  el.replaceChildren();
  if (!u) {
    el.hidden = true;
    return;
  }

  if (slot === "audio") {
    const media = document.createElement("audio");
    media.controls = true;
    media.preload = "metadata";
    media.src = u;
    media.className = "ws-inf-media-preview__audio";
    el.appendChild(media);
  } else if (slot === "image") {
    const img = document.createElement("img");
    img.src = u;
    img.alt = "参考图预览";
    img.loading = "lazy";
    img.decoding = "async";
    img.className = "ws-inf-media-preview__image";
    el.appendChild(img);
  }
  el.hidden = false;
}

function wsInfRefreshAllEchoes() {
  if (wsInfUseSavedCloudChecked()) {
    wsInfEchoSet("audio", wsInfLastCloudUrl.audio);
    wsInfEchoSet("image", wsInfLastCloudUrl.image);
    if (wsInfIsLongcatMode()) wsInfEchoSet("mask", "");
    else wsInfEchoSet("mask", wsInfLastCloudUrl.mask);
  } else {
    wsInfEchoSet("audio", wsInfRemote.audio);
    wsInfEchoSet("image", wsInfRemote.image);
    wsInfEchoSet("mask", wsInfRemote.mask);
  }
}

function wsInfSetPickersDisabled(disabled) {
  // 即使勾选了「使用云端直链」或从缓存恢复，也保持「浏览…」可点击，
  // 以便随时重新选择本地文件。选中新文件后由 wsInfOnLocalFileChanged
  // 自动取消勾选云端直链。仅做视觉标记，不真正禁用控件。
  const map = [
    ["audio", "wsInfAudioFile"],
    ["image", "wsInfImageFile"],
    ["mask", "wsInfMaskFile"],
  ];
  map.forEach(([slot, fileId]) => {
    const inp = $(fileId);
    const btn = wsInfBrowseButton(slot);
    if (inp) inp.disabled = false;
    if (btn) btn.disabled = false;
  });
}

function wsInfSyncUploadDoneFromState() {
  if (wsInfUseSavedCloudChecked()) {
    const a = !!String(wsInfLastCloudUrl.audio || "").trim();
    const img = !!String(wsInfLastCloudUrl.image || "").trim();
    wsInfUploadSlotMarkDone("audio", a);
    wsInfUploadSlotMarkDone("image", img);
    if (wsInfIsLongcatMode()) wsInfUploadSlotMarkDone("mask", false);
    else
      wsInfUploadSlotMarkDone(
        "mask",
        !!String(wsInfLastCloudUrl.mask || "").trim(),
      );
  } else {
    const aF = $("wsInfAudioFile") && $("wsInfAudioFile").files
      ? $("wsInfAudioFile").files[0]
      : null;
    const iF = $("wsInfImageFile") && $("wsInfImageFile").files
      ? $("wsInfImageFile").files[0]
      : null;
    const mF = $("wsInfMaskFile") && $("wsInfMaskFile").files
      ? $("wsInfMaskFile").files[0]
      : null;
    wsInfUploadSlotMarkDone("audio", !!(aF && wsInfRemote.audio));
    wsInfUploadSlotMarkDone("image", !!(iF && wsInfRemote.image));
    wsInfUploadSlotMarkDone("mask", !!(mF && wsInfRemote.mask));
  }
}

function wsInfOnUseSavedCloudToggle() {
  const cb = $("wsInfUseSavedCloud");
  if (!cb) return;
  if (cb.checked) {
    const a = String(wsInfLastCloudUrl.audio || "").trim();
    const img = String(wsInfLastCloudUrl.image || "").trim();
    if (!a || !img) {
      alert(
        "尚无已缓存的口播音频与参考图直链，请先用本地文件各上传成功一次后再勾选。",
      );
      cb.checked = false;
    }
  }
  wsInfSetPickersDisabled(!!cb.checked);
  wsInfRefreshAllEchoes();
  wsInfSyncUploadDoneFromState();
  scheduleWsInfCalculate();
  wsLcBatchRefreshUi();
}

/** 将当前 WaveSpeed LongCat 参数（参考图直链、生成参数）写入 localStorage */
function wsInfPersistState() {
  try {
    const state = {
      imageUrl: wsInfLastCloudUrl.image || "",
      audioUrl: wsInfLastCloudUrl.audio || "",
      audioDurationSec: wsInfLastCloudAudioDurationSec,
      prompt: String(($("wsInfPrompt") && $("wsInfPrompt").value) || ""),
      resolution: String(($("wsInfResolution") && $("wsInfResolution").value) || ""),
      seed: String(($("wsInfSeed") && $("wsInfSeed").value) || ""),
      preset: String(($("wsInfPreset") && $("wsInfPreset").value) || ""),
    };
    localStorage.setItem(CS_WS_INF_STATE_KEY, JSON.stringify(state));
  } catch (_) {}
}

/** 从 localStorage 还原 WaveSpeed LongCat 参数，刷新后自动恢复参考图直链与生成参数 */
function wsInfRestoreState() {
  let state;
  try {
    const raw = localStorage.getItem(CS_WS_INF_STATE_KEY);
    if (!raw) return;
    state = JSON.parse(raw);
  } catch (_) {
    return;
  }
  if (!state || typeof state !== "object") return;

  // 恢复生成参数
  const promptEl = $("wsInfPrompt");
  const resEl = $("wsInfResolution");
  const seedEl = $("wsInfSeed");
  const presetEl = $("wsInfPreset");
  if (promptEl && state.prompt != null) promptEl.value = String(state.prompt);
  if (resEl && state.resolution) resEl.value = String(state.resolution);
  if (seedEl && state.seed != null) seedEl.value = String(state.seed);
  if (presetEl && state.preset != null) presetEl.value = String(state.preset);

  // 恢复参考图直链
  const imgUrl = String(state.imageUrl || "").trim();
  if (imgUrl) {
    wsInfLastCloudUrl.image = imgUrl;
    const nameEl = $("wsInfImageName");
    if (nameEl) {
      nameEl.textContent = "（已从缓存恢复）";
      nameEl.title = imgUrl;
    }
    wsInfUploadSlotMarkDone("image", true);
    wsInfEchoSet("image", imgUrl);
  }

  // 恢复音频直链（可选，URL 可能过期但还原后勾选云端直链时仍可使用）
  const audioUrl = String(state.audioUrl || "").trim();
  if (audioUrl) {
    wsInfLastCloudUrl.audio = audioUrl;
    const dur = typeof state.audioDurationSec === "number" ? state.audioDurationSec : null;
    wsInfLastCloudAudioDurationSec = dur;
    wsInfAudioDurationSec = dur;
    const nameEl = $("wsInfAudioName");
    if (nameEl) {
      nameEl.textContent = "（已从缓存恢复）";
      nameEl.title = audioUrl;
    }
    wsInfUploadSlotMarkDone("audio", true);
    wsInfEchoSet("audio", audioUrl);
  }

  // 音频与参考图直链齐备时，自动勾选「使用已成功上传至 WaveSpeed 的直链」
  if (imgUrl && audioUrl) {
    const cb = $("wsInfUseSavedCloud");
    if (cb) cb.checked = true;
    wsInfSetPickersDisabled(true);
  }

  wsInfRefreshAllEchoes();
  wsInfSyncUploadDoneFromState();
  wsLcBatchRefreshUi();
  scheduleWsInfCalculate();
}

/** 生成参数预设：选择后写入 #wsInfPrompt、#wsInfSeed，提交即用输入框当前值 */
const WS_INF_PARAM_PRESETS = Object.freeze({
  office_balanced_v3: {
    prompt:
      "A man in black shirt, mouth slightly open during speech with lips covering teeth completely; " +
      "teeth not visible at all; natural conversational expression; " +
      "attentive eyes with natural occasional blinking, calm consistent gaze; " +
      "very subtle eyebrow and forehead micro-movements; " +
      "gentle facial tone variation, relaxed but engaged look; " +
      "photorealistic skin; modern office interior; soft natural daylight on face; " +
      "organic slight head movement accompanying speech rhythm",
    seed: 123,
  },
  office_gesture_v1: {
    prompt:
      "A man in black shirt, mouth slightly open during speech with lips covering teeth completely; " +
      "teeth not visible at all; natural conversational expression; " +
      "attentive eyes with natural occasional blinking, calm consistent gaze; " +
      "very subtle eyebrow and forehead micro-movements; " +
      "gentle facial tone variation, relaxed but engaged look; " +
      "photorealistic skin; modern office interior; soft natural daylight on face; " +
      "organic slight head movement accompanying speech rhythm; " +
      "natural responsive hand gestures with fluid movement synchronized to speech emphasis, " +
      "hands occasionally emphasizing key points with timely subtle motions",
    seed: 123,
  },
  study_talkhead_clasped_v1: {
    prompt:
      "A young East Asian man with black rectangular glasses and a black ribbed button-down shirt, " +
      "speaking directly to camera in a calm professional talking-head broadcast; " +
      "mouth slightly open during speech with lips fully covering teeth, teeth not visible at all; " +
      "natural conversational lip sync and pronunciation; " +
      "attentive eyes with natural occasional blinking, steady gaze into the lens; " +
      "very subtle eyebrow and forehead micro-movements; " +
      "gentle facial tone variation, relaxed but engaged expression; " +
      "photorealistic skin texture; " +
      "hands clasped together resting on a light wood desk, minimal hand movement, stable pose; " +
      "organic slight head and upper-body movement synchronized to speech rhythm; " +
      "medium shot waist-up, centered framing; " +
      "sophisticated home study background with dark bookshelves and warm wood tones; " +
      "soft even studio key light on face, shallow depth of field; " +
      "high-quality YouTube educator style, cinematic but realistic",
    seed: 123,
  },
  study_talkhead_clasped_v2: {
    prompt:
      "A young East Asian man with black rectangular glasses and a black ribbed button-down shirt, " +
      "speaking directly to camera in a calm professional talking-head broadcast; " +
      "lips relaxed and softly closed over the teeth while articulating words, " +
      "teeth and gums never exposed, no visible teeth at any moment, clean natural mouth with smooth lip motion; " +
      "natural conversational lip sync and accurate pronunciation; " +
      "attentive eyes with natural occasional blinking, steady gaze into the lens, " +
      "eyes stay sharp, well-defined and identity-consistent for the entire clip, " +
      "no eye distortion, melting or drift over time, stable temporal consistency throughout; " +
      "lively yet professional facial micro-expressions, subtle smiles and engaged eyebrow movement, " +
      "expressive forehead and cheek micro-movements, gentle facial tone variation that follows the speech, " +
      "relaxed but animated and engaged expression; " +
      "photorealistic skin texture; " +
      "hands resting clasped on a light wood desk, occasionally unclasping to make brisk, decisive hand gestures " +
      "that emphasize key points, crisp and snappy movement tightly synchronized to the speech rhythm and beats, " +
      "then smoothly returning to rest, no sluggish or slow-motion gestures; " +
      "organic slight head and upper-body movement synchronized to speech rhythm; " +
      "medium shot waist-up, centered framing; " +
      "sophisticated home study background with dark bookshelves and warm wood tones; " +
      "soft even studio key light on face, shallow depth of field; " +
      "high-quality YouTube educator style, cinematic but realistic",
    seed: 123,
  },
  study_talkhead_clasped_v3: {
    prompt:
      "A young East Asian man with black rectangular glasses and a black ribbed button-down shirt, " +
      "speaking directly to camera in a calm professional talking-head broadcast; " +
      "mouth stays mostly closed-lipped, articulating with soft small lip movements, lips meet gently, " +
      "mouth never opens wide, interior of the mouth not shown, absolutely no teeth and no gums rendered at any frame, " +
      "clean smooth lips, no dental detail, no shiny or fake-looking teeth; " +
      "natural conversational lip sync and accurate pronunciation; " +
      "attentive eyes with natural occasional blinking, steady gaze into the lens, " +
      "eyes stay sharp, well-defined and identity-consistent for the entire clip, " +
      "no eye distortion, melting or drift over time, stable temporal consistency throughout; " +
      "lively yet professional facial micro-expressions, subtle smiles and engaged eyebrow movement, " +
      "expressive forehead and cheek micro-movements, gentle facial tone variation that follows the speech, " +
      "relaxed but animated and engaged expression; " +
      "photorealistic skin texture; " +
      "hands resting clasped on a light wood desk, frequently unclasping to make fast, energetic, snappy hand gestures " +
      "that punctuate key words, quick agile and nimble movement with immediate response and no lag, " +
      "gestures hit precisely on the speech beats and accents, sharp start-and-stop motion, then quickly returning to rest, " +
      "never slow, sluggish, floaty or delayed; " +
      "organic slight head and upper-body movement synchronized to speech rhythm; " +
      "medium shot waist-up, centered framing; " +
      "sophisticated home study background with dark bookshelves and warm wood tones; " +
      "soft even studio key light on face, shallow depth of field; " +
      "high-quality YouTube educator style, cinematic but realistic",
    seed: 123,
  },
  study_talkhead_clasped_v4: {
    prompt:
      "A young East Asian man with black rectangular glasses and a black ribbed button-down shirt, " +
      "speaking directly to camera in a calm professional talking-head broadcast; " +
      "mouth stays mostly closed-lipped, articulating with soft small lip movements, lips meet gently, " +
      "mouth never opens wide, interior of the mouth not shown, absolutely no teeth and no gums rendered at any frame, " +
      "clean smooth lips, no dental detail, no shiny or fake-looking teeth; " +
      "natural conversational lip sync and accurate pronunciation; " +
      "lively, lifelike blinking with naturally varied blink timing and speed, " +
      "a mix of quick light blinks and occasional softer slower blinks, never a fixed or mechanical blink rhythm, " +
      "eyes stay sharp, well-defined and identity-consistent for the entire clip, steady warm gaze that keeps returning to the lens, " +
      "no eye distortion, melting or drift over time, stable temporal consistency throughout; " +
      "lively yet professional facial micro-expressions, subtle smiles and engaged eyebrow movement, " +
      "expressive forehead and cheek micro-movements, gentle facial tone variation that follows the speech, " +
      "relaxed but animated and engaged expression; " +
      "photorealistic skin texture; " +
      "hands resting clasped on a light wood desk, frequently unclasping to make fast, energetic, snappy hand gestures " +
      "that punctuate key words; the gestures are varied and non-repetitive, each one different in shape, height and direction, " +
      "naturally improvised to the meaning of the speech, never looping or swinging the same single motion back and forth; " +
      "quick, agile and nimble movement with immediate response and no lag, hitting precisely on the speech beats and accents, " +
      "sharp start-and-stop motion, then smoothly returning to rest, never slow, sluggish, floaty or delayed; " +
      "noticeable, natural head movement with a wider range of motion, clearly turning and tilting left and right as the speech flows, " +
      "more pronounced side-to-side head motion than a static talking head while always letting the gaze come back to the lens; " +
      "the upper body and shoulders shift and sway organically as the hands rise and lower, " +
      "leaning forward slightly on emphasis and settling back when the hands return to rest, " +
      "the torso follows the gesture energy with gentle, believable amplitude, never stiff or frozen; " +
      "medium shot waist-up, centered framing; " +
      "sophisticated home study background with dark bookshelves and warm wood tones; " +
      "soft even studio key light on face, shallow depth of field; " +
      "high-quality YouTube educator style, cinematic but realistic",
    seed: 123,
  },
  study_talkhead_clasped_v5: {
    prompt:
      "A young East Asian man with black rectangular glasses and a black ribbed button-down shirt, " +
      "speaking directly to camera in a lively real-time talking-head broadcast with authentic human conversational energy, " +
      "NOT slow motion, NOT cinematic float, NOT dreamy underwater movement, motion plays at normal real-life 1x speed; " +
      "mouth stays mostly closed-lipped, articulating with soft small lip movements, lips meet gently, " +
      "mouth never opens wide, interior of the mouth not shown, absolutely no teeth and no gums rendered at any frame, " +
      "clean smooth lips, no dental detail, no shiny or fake-looking teeth; " +
      "natural conversational lip sync and accurate pronunciation; " +
      "quick, lifelike blinking with snappy light blinks and naturally varied timing, never slow or sleepy eyelids, " +
      "eyes stay sharp, well-defined and identity-consistent for the entire clip, steady warm gaze returning quickly to the lens, " +
      "no eye distortion, melting or drift over time, stable temporal consistency throughout; " +
      "lively professional facial micro-expressions that react instantly to speech beats, subtle smiles and engaged eyebrow pops, " +
      "expressive forehead and cheek micro-movements, facial tone shifts quickly with the words, animated and engaged; " +
      "photorealistic skin texture; " +
      "hands resting clasped on a light wood desk, frequently unclasping with whip-fast, punchy hand gestures that hit key words on the exact syllable; " +
      "each gesture is varied and non-repetitive, different shape, height and direction every time, improvised to the meaning, " +
      "never looping or repeating the same motion; " +
      "gestures launch and land with real human reflex speed, sharp attack and sharp stop, zero lag, zero sluggish easing, " +
      "hands snap back to rest immediately after each beat, like a confident live-stream host or YouTube educator, never floaty or delayed; " +
      "head turns and tilts left-right with noticeable but controlled amplitude, moving quickly on emphasis and settling fast, " +
      "not drifting slowly, not lingering in one pose; gaze snaps back to the lens after each head move; " +
      "shoulders and upper body lean in sharply on emphasis and release back quickly when hands drop, " +
      "torso follows gesture energy with believable human amplitude, quick rise and quick settle, never stiff, never frozen, never slow sway; " +
      "overall motion tempo matches a real person speaking naturally to camera: brisk, responsive, alive, immediate; " +
      "medium shot waist-up, centered framing; " +
      "sophisticated home study background with dark bookshelves and warm wood tones; " +
      "soft even studio key light on face, shallow depth of field; " +
      "high-quality YouTube educator style, realistic live broadcast, not cinematic slow motion",
    seed: 123,
  },
  study_talkhead_reference_blue_wall_v1: {
    prompt:
      "A young East Asian man with black rectangular glasses and a black ribbed button-down shirt, " +
      "speaking directly to camera in a calm professional talking-head broadcast, matching the reference photo identity and outfit; " +
      "mouth stays mostly closed-lipped, articulating with soft small lip movements, lips meet gently, " +
      "mouth never opens wide, interior of the mouth not shown, absolutely no teeth and no gums rendered at any frame, " +
      "clean smooth lips, no dental detail, no shiny or fake-looking teeth; " +
      "natural conversational lip sync and accurate pronunciation; " +
      "attentive eyes with natural occasional blinking, steady gaze into the lens, " +
      "eyes stay sharp, well-defined and identity-consistent for the entire clip, " +
      "no eye distortion, melting or drift over time, stable temporal consistency throughout; " +
      "lively yet professional facial micro-expressions, subtle smiles and engaged eyebrow movement, " +
      "expressive forehead and cheek micro-movements, gentle facial tone variation that follows the speech, " +
      "relaxed but animated and engaged expression; " +
      "photorealistic skin texture; " +
      "hands rest naturally on the light wood desk as in the reference photo, " +
      "only small precise hand gestures near the tabletop, no large arm swings, no hand covering the face; " +
      "organic slight head and upper-body movement synchronized to speech rhythm; " +
      "single person only, no extra people, no duplicated face, no background character; " +
      "preserve the reference photo composition: medium shot waist-up, centered framing, seated behind a light wood desk, " +
      "silver laptop in the left foreground, clean blue wall background with a large diagonal white stripe, subtle plants at the edges; " +
      "background remains stable and realistic, no bookshelf replacement, no office redesign, no scene drift, " +
      "no extra furniture, no warped laptop, no moving background objects; " +
      "soft even studio key light on face, realistic indoor lighting, shallow depth of field; " +
      "high-quality educator talking-head style, cinematic but realistic",
    seed: 123,
  },
});

function wsInfApplyParamPreset(presetId) {
  const p = WS_INF_PARAM_PRESETS[presetId];
  const ta = $("wsInfPrompt");
  const sd = $("wsInfSeed");
  if (!p || !ta || !sd) return;
  ta.value = p.prompt;
  sd.value = String(p.seed);
}

function scheduleWsInfCalculate() {
  clearTimeout(wsInfCalcTimer);
  wsInfCalcTimer = setTimeout(() => void runWsInfCalculate(), WS_INF_CALC_DEBOUNCE_MS);
}

function wsInfFormatUsdFromMicroInt(microInt) {
  const usd = Number(microInt) / WS_INF_PRICE_MICRO_UNIT;
  if (!Number.isFinite(usd)) return "";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 6,
  }).format(usd);
}

function wsInfFormatCnyEstimateFromMicroUsd(usd) {
  if (!Number.isFinite(usd)) return "";
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency: "CNY",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(usd * WS_INF_USD_CNY_RATE);
}

/** 与 WaveSpeed InfiniteTalk 文档一致：https://wavespeed.ai/docs/docs-api/wavespeed-ai/infinitetalk */
const WS_INF_DOC_MIN_BILL_SEC = 5;
const WS_INF_DOC_MAX_BILL_SEC = 600;
const WS_INF_DOC_USD_PER_SEC = Object.freeze({ "480p": 0.03, "720p": 0.06 });

/** LongCat 公开定价口径（参见 wavespeed.ai 模型页），用于说明展示 */
const WS_LONGCAT_DOC_MIN_BILL_SEC = 5;
const WS_LONGCAT_DOC_MAX_BILL_SEC = 120;
const WS_LONGCAT_DOC_USD_PER_SEC = Object.freeze({ "480p": 0.04, "720p": 0.08 });

function wsInfFormatDocBillingBreakdown(durationSec, resolution) {
  const res = resolution === "720p" ? "720p" : "480p";
  const rate = WS_INF_DOC_USD_PER_SEC[res];
  if (
    rate == null ||
    !Number.isFinite(durationSec) ||
    durationSec <= 0
  ) {
    return "";
  }
  const billed = Math.min(
    WS_INF_DOC_MAX_BILL_SEC,
    Math.max(WS_INF_DOC_MIN_BILL_SEC, durationSec),
  );
  const approxUsd = billed * rate;
  return (
    `文档口径（最短按 ${WS_INF_DOC_MIN_BILL_SEC}s、最长按 ${WS_INF_DOC_MAX_BILL_SEC}s 封顶）：` +
    `上传校验时长约 ${durationSec.toFixed(2)} s · ${res} $${rate.toFixed(2)}/s → ` +
    `计费时长 ${billed.toFixed(1)} s × $${rate.toFixed(2)} ≈ $${approxUsd.toFixed(2)}；` +
    `与官网 Playground 选同一分辨率时应接近上方控制台估价`
  );
}

function wsInfFormatDocBillingBreakdownLongcat(durationSec, resolution) {
  const res = resolution === "720p" ? "720p" : "480p";
  const rate = WS_LONGCAT_DOC_USD_PER_SEC[res];
  if (
    rate == null ||
    !Number.isFinite(durationSec) ||
    durationSec <= 0
  ) {
    return "";
  }
  const billed = Math.min(
    WS_LONGCAT_DOC_MAX_BILL_SEC,
    Math.max(WS_LONGCAT_DOC_MIN_BILL_SEC, durationSec),
  );
  const approxUsd = billed * rate;
  return (
    `LongCat 文档口径（最短按 ${WS_LONGCAT_DOC_MIN_BILL_SEC}s、最长按 ${WS_LONGCAT_DOC_MAX_BILL_SEC}s 封顶）：` +
    `上传校验时长约 ${durationSec.toFixed(2)} s · ${res} $${rate.toFixed(2)}/s → ` +
    `计费时长 ${billed.toFixed(1)} s × $${rate.toFixed(2)} ≈ $${approxUsd.toFixed(2)}；` +
    `与官网 Playground 选同一分辨率时应接近上方控制台估价`
  );
}

function wsInfSetPriceBreakdownEl(durationSec, resolution) {
  const el = $("wsInfPriceBreakdown");
  if (!el) return;
  const line = wsInfIsLongcatMode()
    ? wsInfFormatDocBillingBreakdownLongcat(durationSec, resolution)
    : wsInfFormatDocBillingBreakdown(durationSec, resolution);
  el.textContent = line || "";
}

function formatWsInfCalcSummary(j) {
  if (j == null) return "（空响应）";
  if (typeof j === "string") return j;
  if (typeof j !== "object") return String(j);

  const code = j.code;
  const data = j.data;
  if (typeof code === "number" && code !== 200 && (j.message || j.msg)) {
    return String(j.message || j.msg).trim();
  }

  if (
    code === 200 &&
    data != null &&
    typeof data === "object" &&
    !Array.isArray(data)
  ) {
    const num = (v) => {
      const n = Number(v);
      return Number.isFinite(n) ? n : NaN;
    };
    const baseMicro = num(data.base_price);
    const discMicro = num(data.discounted_price);
    const priceMicro = num(data.price);
    const floorMicro = num(data.floor_price);
    const finalMicro = Number.isFinite(discMicro)
      ? discMicro
      : Number.isFinite(priceMicro)
        ? priceMicro
        : NaN;
    if (Number.isFinite(finalMicro)) {
      const finalUsd = finalMicro / WS_INF_PRICE_MICRO_UNIT;
      const usdMain = wsInfFormatUsdFromMicroInt(finalMicro);
      const cnyMain = wsInfFormatCnyEstimateFromMicroUsd(finalUsd);
      const parts = [];
      if (cnyMain && usdMain) {
        parts.push(`约合 ${cnyMain}（${usdMain}）`);
      } else if (usdMain) {
        parts.push(usdMain);
      }
      if (Number.isFinite(baseMicro) && baseMicro !== finalMicro) {
        const tag = wsInfFormatUsdFromMicroInt(baseMicro);
        if (tag) parts.push(`标价 ${tag}`);
      }
      if (Number.isFinite(floorMicro) && floorMicro > 0) {
        const fl = wsInfFormatUsdFromMicroInt(floorMicro);
        if (fl) parts.push(`底价 ${fl}`);
      }
      parts.push(`CNY 按汇率 ${WS_INF_USD_CNY_RATE} 估算`);
      return parts.join(" · ");
    }
  }

  const dig = (o, keys) => {
    if (!o || typeof o !== "object") return null;
    for (let i = 0; i < keys.length; i++) {
      const k = keys[i];
      if (o[k] != null && o[k] !== "") return o[k];
    }
    return null;
  };
  const keys = [
    "price",
    "cost",
    "credits",
    "credit",
    "amount",
    "total",
    "estimate",
    "coins",
    "fee",
    "money",
  ];
  let cand =
    dig(j, keys) ??
    dig(j.data, keys) ??
    dig(j.result, keys);
  if (cand == null && j.data != null && typeof j.data === "object") {
    cand =
      dig(j.data.result, keys) ??
      dig(j.data.detail, keys) ??
      dig(j.data.outputs, keys);
  }
  if (cand != null) return String(cand);
  try {
    const s = JSON.stringify(j);
    return s.length > 480 ? s.slice(0, 480) + "…" : s;
  } catch (_) {
    return String(j);
  }
}

/** 标明计价与提交均使用 WaveSpeed 上传接口返回的直链 */
function wsInfRefreshCalcSourceHint(hasMask) {
  const hintEl = $("wsInfCalcSourceHint");
  if (!hintEl) return;
  let s = wsInfUseSavedCloudChecked()
    ? "使用已缓存的 WaveSpeed 直链（各槽最近一次上传成功）参与计价"
    : "音频 / 参考图：已由本站上传至 WaveSpeed，使用返回直链参与计价";
  if (hasMask) s += "；mask 同上";
  s += "（下方为控制台计价接口返回）";
  hintEl.textContent = s;
}

async function runWsInfCalculate() {
  const priceEl = $("wsInfPriceMeta");
  const seq = ++wsInfCalcSeq;

  const useSaved = wsInfUseSavedCloudChecked();
  const audioInp = $("wsInfAudioFile");
  const imageInp = $("wsInfImageFile");
  const audioFile = audioInp && audioInp.files ? audioInp.files[0] : null;
  const imageFile = imageInp && imageInp.files ? imageInp.files[0] : null;

  const audioEff = useSaved
    ? String(wsInfLastCloudUrl.audio || "").trim()
    : audioFile
      ? wsInfRemote.audio
      : "";
  const imageEff = useSaved
    ? String(wsInfLastCloudUrl.image || "").trim()
    : imageFile
      ? wsInfRemote.image
      : "";

  const maskInp = $("wsInfMaskFile");
  const maskFile = maskInp && maskInp.files ? maskInp.files[0] : null;
  const maskEff =
    wsInfIsLongcatMode()
      ? ""
      : useSaved
        ? String(wsInfLastCloudUrl.mask || "").trim()
        : maskFile
          ? wsInfRemote.mask
          : "";

  const durationForCalc = useSaved
    ? wsInfLastCloudAudioDurationSec
    : wsInfAudioDurationSec;

  if (!audioEff || !imageEff) {
    const hintEl = $("wsInfCalcSourceHint");
    if (hintEl) hintEl.textContent = "";
    wsInfSetPriceBreakdownEl(null, "480p");
    if (priceEl) {
      priceEl.textContent = useSaved
        ? "已勾选使用云端路径，但尚缺缓存的音频或参考图直链；请先上传成功后重试。"
        : "待选择口播音频与参考图，并在上传完成后自动估算（请先浏览文件并等待上传成功）";
    }
    return;
  }

  const resEl = $("wsInfResolution");
  const resolutionEarly = resEl ? String(resEl.value || "720p").trim() : "720p";

  if (
    wsInfIsLongcatMode() &&
    durationForCalc != null &&
    Number.isFinite(durationForCalc) &&
    durationForCalc > WS_LONGCAT_MAX_AUDIO_SEC + 0.05
  ) {
    const hintEl = $("wsInfCalcSourceHint");
    if (hintEl) {
      hintEl.textContent =
        "音频超过 LongCat 上限：请缩短至 ≤120 秒";
    }
    wsInfRefreshCalcSourceHint(false);
    wsInfSetPriceBreakdownEl(durationForCalc, resolutionEarly);
    if (priceEl) {
      priceEl.textContent =
        "无法在 LongCat 下请求估价：音频时长超过 120 秒";
    }
    return;
  }

  wsInfRefreshCalcSourceHint(!wsInfIsLongcatMode() && !!maskEff);

  const seedEl = $("wsInfSeed");
  const seedRaw = seedEl ? String(seedEl.value || "").trim() : "";
  let seedNum = -1;
  if (seedRaw !== "") {
    const sn = Number(seedRaw);
    if (Number.isInteger(sn) && sn >= -1 && sn <= 2147483647) seedNum = sn;
  }

  const resolution = resolutionEarly;

  wsInfSetPriceBreakdownEl(durationForCalc, resolution);

  const inputs = {
    audio: audioEff,
    image: imageEff,
    prompt: String(($("wsInfPrompt") && $("wsInfPrompt").value) || ""),
    resolution: resolution === "720p" ? "720p" : "480p",
    seed: seedNum,
  };
  if (!wsInfIsLongcatMode() && maskEff) inputs.mask_image = maskEff;

  const modelUuid = WS_MODEL_UUID_LONGCAT;

  if (priceEl) priceEl.textContent = "计算中…";
  try {
    const j = await api("/api/wavespeed/calculate", {
      method: "POST",
      body: JSON.stringify({ inputs, model_uuid: modelUuid }),
    });
    if (seq !== wsInfCalcSeq) return;
    if (priceEl) priceEl.textContent = formatWsInfCalcSummary(j);
  } catch (e) {
    if (seq !== wsInfCalcSeq) return;
    const msg = e && e.message ? e.message : String(e);
    if (priceEl) priceEl.textContent = "请求失败：" + msg;
  }
}

function wireWaveSpeedInfCalculateInputs() {
  ["wsInfPrompt", "wsInfResolution", "wsInfSeed"].forEach((id) => {
    const el = $(id);
    if (!el) return;
    el.addEventListener("input", () => { scheduleWsInfCalculate(); wsInfPersistState(); });
    el.addEventListener("change", () => { scheduleWsInfCalculate(); wsInfPersistState(); });
  });
}

function applyWsInfModeUi() {
  wsInfRefreshAllEchoes();
  wsInfSyncUploadDoneFromState();
  wsInfSetPickersDisabled(wsInfUseSavedCloudChecked());
  scheduleWsInfCalculate();
  wsLcBatchRefreshUi();
}

function wireWaveSpeedInfModeTabs() {
  /* InfiniteTalk 已移除，无模型切换 Tab。 */
}

async function wsInfOnLocalFileChanged(slot, inp, nameEl, emptyLabel) {
  const cb = $("wsInfUseSavedCloud");
  if (cb && cb.checked) {
    cb.checked = false;
    wsInfSetPickersDisabled(false);
  }

  const f = inp.files && inp.files[0];
  if (!f) {
    wsInfUploadGen[slot] = (wsInfUploadGen[slot] || 0) + 1;
    wsInfRemote[slot] = "";
    if (slot === "audio") wsInfAudioDurationSec = null;
    nameEl.textContent = emptyLabel;
    nameEl.removeAttribute("title");
    wsInfBrowseDoneClear(slot);
    wsInfBrowseBtnSetState(slot, "idle");
    wsInfUploadSlotMarkDone(slot, false);
    wsInfEchoSet(slot, "");
    scheduleWsInfCalculate();
    wsLcBatchRefreshUi();
    return;
  }

  if (slot === "audio") {
    const dur = await probeAudioFileDurationSec(f);
    if (dur == null) {
      alert("无法在浏览器中读取本地音频时长，请尝试 WAV/MP3 等常见格式");
      inp.value = "";
      wsInfAudioDurationSec = null;
      nameEl.textContent = emptyLabel;
      nameEl.removeAttribute("title");
      wsInfBrowseBtnSetState(slot, "idle");
      wsInfUploadSlotMarkDone(slot, false);
      scheduleWsInfCalculate();
      wsLcBatchRefreshUi();
      return;
    }
    const maxSec = wsInfGetMaxAudioSec();
    if (dur > maxSec + 0.25) {
      alert(
        wsInfIsLongcatMode()
          ? `音频时长约 ${dur.toFixed(1)} 秒，超过 LongCat 允许的 ${maxSec} 秒`
          : `音频时长约 ${dur.toFixed(1)} 秒，超过允许的 ${maxSec} 秒（10 分钟）`
      );
      inp.value = "";
      wsInfAudioDurationSec = null;
      nameEl.textContent = emptyLabel;
      nameEl.removeAttribute("title");
      wsInfBrowseBtnSetState(slot, "idle");
      wsInfUploadSlotMarkDone(slot, false);
      scheduleWsInfCalculate();
      wsLcBatchRefreshUi();
      return;
    }
  }

  wsInfUploadGen[slot] = (wsInfUploadGen[slot] || 0) + 1;
  const myGen = wsInfUploadGen[slot];
  wsInfBrowseDoneClear(slot);
  wsInfBrowseBtnSetState(slot, "uploading");
  wsInfUploadSlotMarkDone(slot, false);
  wsInfEchoSet(slot, "");
  if (slot === "audio") wsInfAudioDurationSec = null;
  nameEl.textContent = f.name + " · 上传中…";
  nameEl.title = f.name;
  try {
    const fd = new FormData();
    fd.append("file", f);
    fd.append("slot", slot);
    const j = await apiForm("/api/wavespeed/media/upload", fd);
    if (myGen !== wsInfUploadGen[slot]) return;
    wsInfRemote[slot] = String((j && j.url) || "").trim();
    wsInfLastCloudUrl[slot] = wsInfRemote[slot];
    if (slot === "audio") {
      const d = j && j.duration_sec;
      wsInfAudioDurationSec =
        typeof d === "number" && Number.isFinite(d) && d > 0 ? d : null;
      wsInfLastCloudAudioDurationSec = wsInfAudioDurationSec;
    }
    nameEl.textContent = f.name;
    nameEl.title = f.name;
    wsInfBrowseBtnSetState(slot, "done");
    wsInfBrowseBtnScheduleIdle(slot);
    wsInfUploadSlotMarkDone(slot, true);
    wsInfRefreshAllEchoes();
    wsInfPersistState();
    scheduleWsInfCalculate();
    wsLcBatchRefreshUi();
  } catch (e) {
    if (myGen !== wsInfUploadGen[slot]) return;
    wsInfRemote[slot] = "";
    if (slot === "audio") wsInfAudioDurationSec = null;
    inp.value = "";
    nameEl.textContent = emptyLabel;
    nameEl.removeAttribute("title");
    wsInfBrowseDoneClear(slot);
    wsInfBrowseBtnSetState(slot, "idle");
    wsInfUploadSlotMarkDone(slot, false);
    wsInfEchoSet(slot, "");
    const msg = e && e.message ? e.message : String(e);
    alert(msg);
    scheduleWsInfCalculate();
    wsLcBatchRefreshUi();
  }
}

function wireWaveSpeedInfPickers() {
  const rows = [
    ["wsInfAudioBrowse", "wsInfAudioFile", "wsInfAudioName", "audio", "未选择任何文件"],
    ["wsInfImageBrowse", "wsInfImageFile", "wsInfImageName", "image", "未选择任何文件"],
    ["wsInfMaskBrowse", "wsInfMaskFile", "wsInfMaskName", "mask", "未选择"],
  ];
  rows.forEach(([browseId, fileId, nameId, slot, emptyLabel]) => {
    const btn = $(browseId);
    const inp = $(fileId);
    const nameEl = $(nameId);
    if (!btn || !inp || !nameEl) return;
    btn.addEventListener("click", () => inp.click());
    inp.addEventListener("change", () =>
      void wsInfOnLocalFileChanged(slot, inp, nameEl, emptyLabel)
    );
  });

  const useCloudCb = $("wsInfUseSavedCloud");
  if (useCloudCb)
    useCloudCb.addEventListener("change", () => wsInfOnUseSavedCloudToggle());

  const preSel = $("wsInfPreset");
  if (preSel) {
    preSel.addEventListener("change", () => {
      const id = String(preSel.value || "").trim();
      if (!id) return;
      wsInfApplyParamPreset(id);
      scheduleWsInfCalculate();
      wsInfPersistState();
    });
  }

  wireWaveSpeedInfCalculateInputs();
  scheduleWsInfCalculate();
}

function probeAudioFileDurationSec(file) {
  return new Promise((resolve) => {
    if (!file) {
      resolve(null);
      return;
    }
    const url = URL.createObjectURL(file);
    const a = new Audio();
    const finish = (v) => {
      try {
        URL.revokeObjectURL(url);
      } catch (_) {}
      resolve(v);
    };
    a.addEventListener("loadedmetadata", () => {
      const d = a.duration;
      finish(Number.isFinite(d) && d > 0 ? d : null);
    });
    a.addEventListener("error", () => finish(null));
    a.preload = "metadata";
    a.src = url;
  });
}

function wsInfNormalizeStatus(st) {
  return String(st || "").trim().toLowerCase();
}

function wsInfIsSuccessStatus(st) {
  const s = wsInfNormalizeStatus(st);
  return s === "completed" || s === "succeeded" || s === "success";
}

function wsInfIsFailedStatus(st) {
  const s = wsInfNormalizeStatus(st);
  return s === "failed" || s === "error" || s === "canceled" || s === "cancelled";
}

async function pollWaveSpeedAvatarResult(predictionId) {
  const enc = encodeURIComponent(predictionId);
  const pathBase = "/api/wavespeed/longcat/result/";
  for (let i = 0; i < WS_INF_MAX_POLLS; i++) {
    const j = await api(pathBase + enc);
    const st = j.status;
    if (wsInfIsSuccessStatus(st)) return j;
    if (wsInfIsFailedStatus(st)) {
      const err = j.error || "WaveSpeed 任务失败";
      throw new Error(typeof err === "string" ? err : JSON.stringify(err));
    }
    await new Promise((r) => setTimeout(r, WS_INF_POLL_MS));
  }
  throw new Error(
    "等待 WaveSpeed 结果超时（生成较慢时可稍后刷新任务）；亦可登录 WaveSpeed 控制台查看任务状态"
  );
}

function setWsInfSubmitBusy(busy) {
  const btn = $("btnWsInfSubmit");
  if (!btn) return;
  btn.disabled = !!busy;
}

/** WaveSpeed 状态行：普通纯文本（清除「渲染中」样式与转圈）。 */
function setWsInfStatusPlain(text) {
  const el = $("wsInfStatus");
  if (!el) return;
  el.classList.remove("ws-inf-status--rendering");
  el.textContent = text == null ? "" : String(text);
}

/** 云端排队/轮询时：左侧转圈 + 文案。 */
function setWsInfStatusRendering(text) {
  const el = $("wsInfStatus");
  if (!el) return;
  el.classList.add("ws-inf-status--rendering");
  el.replaceChildren();
  const spin = document.createElement("span");
  spin.className = "ws-inf-status-spinner";
  spin.setAttribute("aria-hidden", "true");
  const msg = document.createElement("span");
  msg.className = "ws-inf-status-msg";
  msg.textContent = text == null ? "" : String(text);
  el.appendChild(spin);
  el.appendChild(msg);
}

function wsInfIsHttpUrl(s) {
  const t = String(s || "").trim().toLowerCase();
  return t.startsWith("https://") || t.startsWith("http://");
}

/** 提交云端渲染时实际使用的直链与时长（兼容刷新后仅有缓存直链、无本地 file 的情况）。 */
function wsInfEffectiveSubmitMedia() {
  const useSaved = wsInfUseSavedCloudChecked();
  if (useSaved) {
    return {
      useSaved: true,
      audio: String(wsInfLastCloudUrl.audio || "").trim(),
      image: String(wsInfLastCloudUrl.image || "").trim(),
      mask: String(wsInfLastCloudUrl.mask || "").trim(),
      durationSec: wsInfLastCloudAudioDurationSec,
      audioFile: null,
      imageFile: null,
    };
  }
  const audioInp = $("wsInfAudioFile");
  const imageInp = $("wsInfImageFile");
  const audioFile = audioInp && audioInp.files ? audioInp.files[0] : null;
  const imageFile = imageInp && imageInp.files ? imageInp.files[0] : null;
  const audio =
    String(wsInfRemote.audio || "").trim() ||
    String(wsInfLastCloudUrl.audio || "").trim();
  const image =
    String(wsInfRemote.image || "").trim() ||
    String(wsInfLastCloudUrl.image || "").trim();
  const mask = String(wsInfRemote.mask || "").trim();
  let durationSec = wsInfAudioDurationSec;
  if (durationSec == null || !Number.isFinite(durationSec)) {
    durationSec = wsInfLastCloudAudioDurationSec;
  }
  return {
    useSaved: false,
    audio,
    image,
    mask,
    durationSec,
    audioFile,
    imageFile,
  };
}

async function submitWaveSpeedInfiniteTalkJob() {
  const vid = $("wsInfResultVideo");
  const media = wsInfEffectiveSubmitMedia();
  const useSaved = media.useSaved;
  const audioFile = media.audioFile;
  const imageFile = media.imageFile;

  let audioEff = media.audio;
  let imageEff = media.image;
  let maskEff = "";
  let maskPickFileName = "";

  if (!audioEff || !wsInfIsHttpUrl(audioEff)) {
    alert(
      useSaved
        ? "已勾选使用云端路径，但音频直链无效或未缓存，请先各上传成功一次或取消勾选后再选本地文件。"
        : "音频尚未上传成功或直链无效，请等待上传完成后再提交（或勾选「使用已成功上传至 WaveSpeed 的直链」）",
    );
    return;
  }
  if (!imageEff || !wsInfIsHttpUrl(imageEff)) {
    alert(
      useSaved
        ? "已勾选使用云端路径，但参考图直链无效或未缓存，请先各上传成功一次或取消勾选后再选本地文件。"
        : "参考图尚未上传成功或直链无效，请等待上传完成后再提交（或勾选「使用已成功上传至 WaveSpeed 的直链」）",
    );
    return;
  }

  if (!wsInfIsLongcatMode()) {
    maskEff = useSaved
      ? String(wsInfLastCloudUrl.mask || "").trim()
      : String(media.mask || "").trim();
    const maskInp = $("wsInfMaskFile");
    const maskFilePick =
      !useSaved && maskInp && maskInp.files ? maskInp.files[0] : null;
    if (maskFilePick) {
      maskPickFileName = maskFilePick.name || "";
      if (!maskEff || !wsInfIsHttpUrl(maskEff)) {
        alert(
          "mask 尚未上传成功或直链无效，请等待上传完成后再提交，或清除 mask 文件",
        );
        return;
      }
    } else if (maskEff && !wsInfIsHttpUrl(maskEff)) {
      alert("已缓存的 mask 直链无效，请重新上传 mask 或清空后重试");
      return;
    }
  }

  const durCheck = media.durationSec;
  if (
    durCheck == null ||
    !Number.isFinite(Number(durCheck)) ||
    Number(durCheck) <= 0
  ) {
    alert(
      "缺少音频时长记录。请重新选择口播文件并等待上传成功后再提交（上传接口会返回 duration_sec）。",
    );
    return;
  }
  if (
    wsInfIsLongcatMode() &&
    durCheck != null &&
    Number.isFinite(durCheck) &&
    durCheck > WS_LONGCAT_MAX_AUDIO_SEC + 0.05
  ) {
    alert(
      `LongCat 音频须 ≤ ${WS_LONGCAT_MAX_AUDIO_SEC} 秒，当前校验时长约 ${durCheck.toFixed(1)} 秒`
    );
    return;
  }

  const seedEl = $("wsInfSeed");
  const seedRaw = seedEl ? String(seedEl.value || "").trim() : "";
  if (seedRaw !== "") {
    const sn = Number(seedRaw);
    if (!Number.isInteger(sn) || sn < -1 || sn > 2147483647) {
      alert("seed 须为 -1～2147483647 的整数，留空表示随机（-1）");
      return;
    }
  }
  const resEl = $("wsInfResolution");
  const resolution = resEl ? String(resEl.value || "720p").trim() : "720p";
  if (resolution !== "480p" && resolution !== "720p") {
    alert("resolution 仅支持 480p / 720p");
    return;
  }

  const promptStr = String(($("wsInfPrompt") && $("wsInfPrompt").value) || "").trim();
  const seedDisp = seedRaw === "" ? "-1（随机）" : seedRaw;
  const modelLabel = "LongCat Avatar";

  const shortUrlLine = (u) => {
    const s = String(u || "");
    return s.length > 80 ? s.slice(0, 80) + "…" : s;
  };
  const audioLine = useSaved
    ? "（已缓存 WaveSpeed 直链）" + shortUrlLine(audioEff)
    : audioFile
      ? audioFile.name
      : "（WaveSpeed 直链）" + shortUrlLine(audioEff);
  const imageLine = useSaved
    ? "（已缓存 WaveSpeed 直链）" + shortUrlLine(imageEff)
    : imageFile
      ? imageFile.name
      : "（WaveSpeed 直链）" + shortUrlLine(imageEff);

  const maskLine = "—（LongCat 不提供 mask）";

  let promptPreview = promptStr || "（空）";
  if (promptPreview.length > 480) promptPreview = promptPreview.slice(0, 480) + "…";

  const confirmParts = [
    `确认提交云端渲染（${modelLabel}）？`,
    "",
    "【素材】",
  ];
  if (useSaved) confirmParts.push("（来源：勾选使用已缓存直链）");
  confirmParts.push(
    "音频：" + audioLine,
    "参考图：" + imageLine,
    "Mask：" + maskLine,
    "",
    "【参数】",
    "分辨率：" + resolution,
    "Seed：" + seedDisp,
    "提示词：" + promptPreview,
  );

  if (!confirm(confirmParts.join("\n"))) return;

  const fd = new FormData();
  fd.append("audio_url", audioEff);
  fd.append("image_url", imageEff);
  if (maskEff) fd.append("mask_image_url", maskEff);
  fd.append("prompt", promptStr);
  fd.append("resolution", resolution);
  fd.append("seed", seedRaw === "" ? "-1" : seedRaw);
  if (
    durCheck != null &&
    Number.isFinite(Number(durCheck)) &&
    Number(durCheck) > 0
  ) {
    fd.append("audio_duration_sec", String(Number(durCheck)));
  }

  setWsInfSubmitBusy(true);
  setWsInfStatusPlain(
    useSaved
      ? `正在提交 ${modelLabel}（使用已缓存 WaveSpeed 直链，不再上传）…`
      : `正在提交 ${modelLabel}（媒体已在选文件时上传为直链，此处不再重复上传）…`,
  );
  if (vid) {
    vid.hidden = true;
    vid.removeAttribute("src");
    if (typeof vid.load === "function") vid.load();
  }
  try {
    const submitPath = "/api/wavespeed/longcat/submit";
    const sub = await apiForm(submitPath, fd);
    const pid = sub.prediction_id;
    if (!pid) throw new Error("服务端未返回 prediction_id");
    setWsInfStatusRendering(
      `任务已创建 ${pid}，云端排队/生成中（可按定价等待数秒～数分钟）…`
    );
    const done = await pollWaveSpeedAvatarResult(String(pid));
    const outs = done.outputs || [];
    const outUrl = outs.length ? outs[0] : "";
    if (!outUrl) throw new Error("任务已完成但未返回输出视频 URL");
    if (vid) {
      vid.hidden = false;
      vid.src = String(outUrl);
    }
    setWsInfStatusPlain(
      "已完成：下方为 WaveSpeed 返回的成片链接预览（外链）",
    );
  } catch (e) {
    const msg = e && e.message ? e.message : String(e);
    setWsInfStatusPlain("失败：" + msg);
    alert(msg);
  } finally {
    setWsInfSubmitBusy(false);
  }
}

function wireWaveSpeedInfiniteTalkSubmit() {
  const btn = $("btnWsInfSubmit");
  if (!btn) return;
  btn.addEventListener("click", () => void submitWaveSpeedInfiniteTalkJob());
}

/** LongCat 批量：多 voice 片段 + 模版时间轴垫片（B） */
let wsLcBatchJobId = "";
let wsLcBatchPollTimer = null;

function wsLcBatchPersistJobId(jid) {
  const s = jid == null ? "" : String(jid).trim();
  try {
    if (s) localStorage.setItem(CS_WS_LC_BATCH_JOB_ID_KEY, s);
    else localStorage.removeItem(CS_WS_LC_BATCH_JOB_ID_KEY);
  } catch (_) {}
}

function wsLcBatchReadPersistedJobId() {
  try {
    return (localStorage.getItem(CS_WS_LC_BATCH_JOB_ID_KEY) || "").trim();
  } catch (_) {
    return "";
  }
}

/** 刷新后恢复未结束的批量任务轮询（若后端已无该 job 则静默清除存储）。 */
async function wsLcBatchRestoreJobIfAny() {
  const saved = wsLcBatchReadPersistedJobId();
  if (!saved) return;
  wsLcBatchStopPoll();
  wsLcBatchJobId = saved;
  const st = await wsLcBatchPollOnce({ silentFail: true });
  if (wsLcBatchJobId && (st === "running" || st === "queued")) {
    wsLcBatchPollTimer = setInterval(
      () => void wsLcBatchPollOnce(),
      1300,
    );
  }
}

function wsLcBatchEffectiveImageUrl() {
  if (wsInfUseSavedCloudChecked())
    return String(wsInfLastCloudUrl.image || "").trim();
  // 优先用本次会话上传的直链；若本次未上传（如刷新后从缓存恢复），回退到最近一次云端成功直链
  const remote = String(wsInfRemote.image || "").trim();
  return remote || String(wsInfLastCloudUrl.image || "").trim();
}

async function wsLcBatchRequireImageUrlForStart() {
  const useSaved = wsInfUseSavedCloudChecked();
  const currentUpload = String(wsInfRemote.image || "").trim();
  const savedCloud = String(wsInfLastCloudUrl.image || "").trim();
  if (useSaved) {
    if (/^https?:\/\//i.test(savedCloud)) return savedCloud;
    await showSiteAlert(
      "已勾选使用云端直链，但参考图直链无效或未缓存。请先上传参考图成功，或取消勾选后重新选择参考图。",
      "缺少参考图直链",
    );
    return "";
  }
  if (/^https?:\/\//i.test(currentUpload)) return currentUpload;
  await showSiteAlert(
    "请先选择参考图并等待上传成功；如果要沿用已成功上传至 WaveSpeed 的参考图，请先勾选「使用已成功上传至 WaveSpeed 的直链提交」。",
    "缺少参考图",
  );
  return "";
}

function wsLcBatchStopPoll() {
  if (wsLcBatchPollTimer) {
    clearInterval(wsLcBatchPollTimer);
    wsLcBatchPollTimer = null;
  }
}

function wsLcBatchSetJobLine(text, loading) {
  const el = $("wsLcBatchJobLine");
  const spin = $("wsLcBatchJobSpinner");
  const tx = $("wsLcBatchJobText");
  const t = text == null ? "" : String(text);
  if (tx) tx.textContent = t;
  else if (el) el.textContent = t;
  const on = !!loading;
  if (spin) spin.hidden = !on;
  if (el) el.setAttribute("aria-busy", on ? "true" : "false");
}

function wsLcBatchRefreshUi() {
  const det = $("wsLcBatchDetails");
  const lc = wsInfIsLongcatMode();
  if (det) det.classList.toggle("ws-lc-batch--inactive", !lc);
  const tplOk = !!(currentPath && String(currentPath).trim());
  wsLcBatchEnsureDefaultOutDirRel();
  const start = $("btnWsLcBatchStart");
  if (start) start.disabled = !lc || !tplOk;
  const resumeDownload = $("btnWsLcBatchResumeDownload");
  if (resumeDownload) resumeDownload.disabled = !lc || !tplOk;
  const startAsync = $("btnWsLcBatchStartAsync");
  if (startAsync) startAsync.disabled = !lc || !tplOk;
  const stitch = $("btnWsLcBatchStitch");
  if (stitch) {
    const dirInp = $("wsLcBatchOutDir");
    const dirV = dirInp && dirInp.value ? String(dirInp.value).trim() : "";
    stitch.disabled = !tplOk || !dirV;
  }
}

/** 与后端 build_voice_segments_plan 一致：stem = 模版文件名（无后缀），默认批量目录。 */
function wsLcBatchEnsureDefaultOutDirRel() {
  const od = $("wsLcBatchOutDir");
  if (!od || String(od.value || "").trim()) return;
  const p = String(currentPath || "").trim();
  if (!p) return;
  const base = p.split("/").pop() || "";
  const stem = base.replace(/\.(json5|json)$/i, "") || base;
  if (!stem) return;
  od.value = "material/longcat_batch/" + stem;
}

function wsLcBatchPlanPathMatches(plan) {
  if (!plan || typeof plan !== "object") return false;
  const p = String(currentPath || "").trim();
  if (!p) return false;
  const rel = String(plan.template_rel || "").trim();
  return !rel || rel === p || rel.replace(/\\/g, "/") === p;
}

function wsLcBatchTryParsePlanFromPre() {
  const pre = $("wsLcBatchPlanPre");
  if (!pre || pre.hidden) return null;
  const raw = String(pre.textContent || "").trim();
  if (!raw.startsWith("{")) return null;
  try {
    const plan = JSON.parse(raw);
    if (!wsLcBatchPlanPathMatches(plan)) return null;
    if (!Array.isArray(plan.segments)) return null;
    return plan;
  } catch (_) {
    return null;
  }
}

function wsLcBatchApplyPlanToUi(plan) {
  const pre = $("wsLcBatchPlanPre");
  if (pre && plan) {
    pre.hidden = false;
    pre.textContent = JSON.stringify(plan, null, 2);
  }
  const od = $("wsLcBatchOutDir");
  if (od && plan && plan.stem && !String(od.value || "").trim())
    od.value = "material/longcat_batch/" + plan.stem;
  wsLcBatchRefreshUi();
}

async function wsLcBatchLoadPlan(opts = {}) {
  const force = !!opts.force;
  const path = String(currentPath || "").trim();
  if (!path) throw new Error("请先加载模版");

  if (!force) {
    if (
      wsLcBatchCachedPlan &&
      wsLcBatchCachedPlanPath === path &&
      Array.isArray(wsLcBatchCachedPlan.segments)
    ) {
      return wsLcBatchCachedPlan;
    }
    const fromPre = wsLcBatchTryParsePlanFromPre();
    if (fromPre) {
      wsLcBatchCachedPlan = fromPre;
      wsLcBatchCachedPlanPath = path;
      return fromPre;
    }
  }

  const q = encodeURIComponent(path);
  const plan = await api(
    "/api/wavespeed/longcat/batch/plan?template_path=" + q,
  );
  wsLcBatchCachedPlan = plan;
  wsLcBatchCachedPlanPath = path;
  wsLcBatchApplyPlanToUi(plan);
  return plan;
}

/**
 * 取批量切片计划用于「分镜口播上方的切片起点预览」：优先复用缓存/已渲染的计划；
 * 缺失时静默拉取一次并写入缓存（不触碰批量面板 UI），失败返回 null。
 */
async function wsLcBatchGetPlanForSlicePreview(opts = {}) {
  const force = !!opts.force;
  const path = String(currentPath || "").trim();
  if (!path) return null;
  if (
    !force &&
    wsLcBatchCachedPlan &&
    wsLcBatchCachedPlanPath === path &&
    Array.isArray(wsLcBatchCachedPlan.segments)
  ) {
    return wsLcBatchCachedPlan;
  }
  if (!force) {
    const fromPre = wsLcBatchTryParsePlanFromPre();
    if (fromPre) {
      wsLcBatchCachedPlan = fromPre;
      wsLcBatchCachedPlanPath = path;
      return fromPre;
    }
  }
  try {
    const q = encodeURIComponent(path);
    const plan = await api(
      "/api/wavespeed/longcat/batch/plan?template_path=" + q,
    );
    if (plan && Array.isArray(plan.segments)) {
      wsLcBatchCachedPlan = plan;
      wsLcBatchCachedPlanPath = path;
      return plan;
    }
  } catch (_) {
    /* 预览不可用不影响编辑 */
  }
  return null;
}

/**
 * 依据切片 offset 在去钩口播文本上按字数比例反推每段起点，返回起点处的前若干字。
 * 当前批量提交默认只取开头 15 秒；此函数仍兼容历史多切片计划。
 */
function sceneSliceStartSnippets(spokenText, clips, srcDur, maxChars) {
  const text = String(spokenText || "").replace(/\s+/g, " ").trim();
  if (!text || !Array.isArray(clips) || !clips.length) return [];
  const chars = Array.from(text);
  const weights = chars.map((ch) => (/\s/.test(ch) ? 0 : 1));
  let totalW = weights.reduce((a, b) => a + b, 0);
  totalW = totalW || 1;
  let src = Number(srcDur);
  if (!(src > 0)) {
    src = clips.reduce((a, c) => a + (Number(c && c.duration_sec) || 0), 0);
  }
  if (!(src > 0)) return [];
  const limit = Math.max(2, Number(maxChars) || 12);
  const out = [];
  for (const c of clips) {
    const off = Number(c && c.offset_sec) || 0;
    let idx = 0;
    if (off > 1e-6) {
      const target = (off / src) * totalW;
      let before = 0;
      idx = chars.length;
      for (let k = 0; k < chars.length; k++) {
        if (before >= target - 1e-6) {
          idx = k;
          break;
        }
        before += weights[k];
      }
    }
    let snip = chars.slice(idx, idx + limit).join("").trim();
    if (!snip) snip = chars.slice(idx).join("").slice(0, limit).trim();
    out.push({
      text: snip,
      more: idx + limit < chars.length,
      offset: off,
      dur: Number(c && c.duration_sec) || 0,
    });
  }
  return out;
}

/** 异步填充分镜「切片起点」预览条；无切片/无计划时保持隐藏。可重复调用以重新同步。 */
async function renderSceneSliceStrip(strip, sceneIndex, opts = {}) {
  if (!strip) return;
  // 防止快速切镜/重复刷新时旧的异步结果覆盖新结果
  const token = (Number(strip.dataset.sliceToken || "0") || 0) + 1;
  strip.dataset.sliceToken = String(token);
  // 重渲染前先清空并隐藏：若新镜无切片则保持隐藏，不残留上一镜内容
  strip.hidden = true;
  strip.textContent = "";
  const stale = () => String(strip.dataset.sliceToken || "0") !== String(token);
  try {
    const plan = await wsLcBatchGetPlanForSlicePreview({ force: !!opts.force });
    if (stale()) return;
    if (!plan || !Array.isArray(plan.segments)) return;
    const seg = plan.segments.find(
      (s) =>
        s &&
        String(s.kind || "") === "scene" &&
        Number(s.scene_index) === Number(sceneIndex),
    );
    if (!seg) return;
    const clips = Array.isArray(seg.submit_clips) ? seg.submit_clips : [];
    if (clips.length < 1) return;
    const snippets = sceneSliceStartSnippets(
      seg.submit_spoken_text,
      clips,
      seg.source_audio_duration_sec,
      12,
    );
    if (!snippets.length) return;
    strip.textContent = "";
    const label = document.createElement("span");
    label.className = "scene-slice-strip__label";
    label.textContent = "切片起点 · " + snippets.length + " 段";
    strip.appendChild(label);
    snippets.forEach((s, k) => {
      const chip = document.createElement("span");
      chip.className = "scene-slice-chip";
      chip.title =
        "切片 " +
        (k + 1) +
        " · 从 " +
        s.offset.toFixed(1) +
        "s 起 · 时长 " +
        s.dur.toFixed(1) +
        "s";
      const num = document.createElement("span");
      num.className = "scene-slice-chip__num";
      num.textContent = String(k + 1);
      const txt = document.createElement("span");
      txt.className = "scene-slice-chip__text";
      txt.textContent = (s.text || "—") + (s.more ? "…" : "");
      chip.appendChild(num);
      chip.appendChild(txt);
      strip.appendChild(chip);
    });
    strip.hidden = false;
  } catch (_) {
    /* 预览不可用不影响编辑 */
  }
}

/** 构造分镜「切片起点」预览条容器（初始隐藏，异步填充）。 */
function buildSceneSliceStrip(sceneIndex) {
  const strip = document.createElement("div");
  strip.className = "scene-slice-strip";
  strip.hidden = true;
  renderSceneSliceStrip(strip, sceneIndex);
  return strip;
}

/**
 * 重新同步当前编辑分镜的「切片起点」预览条（切换分镜后调用）。
 * ``force`` 时强制重取计划，确保反映最新保存的口播/声音。
 */
function refreshSelectedSceneSliceStrip(opts = {}) {
  const strip = document.querySelector("#sceneEditor .scene-slice-strip");
  if (!strip) return;
  void renderSceneSliceStrip(strip, selectedSceneIdx, { force: !!opts.force });
}

/** @returns {{ ok: true, plan: object } | { ok: false, title: string, message: string }} */
function wsLcBatchValidatePlan(plan) {
  const errors = Array.isArray(plan.errors) ? plan.errors : [];
  if (errors.length) {
    return {
      ok: false,
      title: "声音文件预检失败",
      message: "声音文件未全部落盘，已停止提交：\n" + errors.join("\n"),
    };
  }
  const needAudio = Array.isArray(plan.segments)
    ? plan.segments.filter((s) => {
        const kind = String((s && s.kind) || "");
        return kind === "scene" || kind === "bridge";
      })
    : [];
  const missing = needAudio.filter((s) => !s || s.audio_exists !== true);
  if (missing.length) {
    const names = missing
      .map((s) => String((s && s.audio_rel) || (s && s.id) || "未知音频"))
      .filter(Boolean);
    return {
      ok: false,
      title: "声音文件预检失败",
      message:
        "声音文件未全部落盘，已停止提交：\n" +
        (names.length ? names.join("\n") : "存在未落盘的分镜声音文件"),
    };
  }
  return { ok: true, plan };
}

async function wsLcBatchFetchPlan() {
  if (!currentPath) {
    await showSiteAlert("请先加载模版");
    return;
  }
  const pre = $("wsLcBatchPlanPre");
  try {
    const plan = await wsLcBatchLoadPlan({ force: true });
    if (plan.errors && plan.errors.length)
      await showSiteAlert("计划含错误：\n" + plan.errors.join("\n"));
  } catch (e) {
    if (pre) {
      pre.hidden = false;
      pre.textContent = String(e.message || e);
    }
    await showSiteAlert(e.message || e);
  }
}

async function wsLcBatchResumeRemoteDownload() {
  if (!currentPath) {
    await showSiteAlert("请先加载模版");
    return;
  }
  wsLcBatchEnsureDefaultOutDirRel();
  const odInp = $("wsLcBatchOutDir");
  const dirRel = odInp && odInp.value ? String(odInp.value).trim() : "";
  if (!dirRel) {
    await showSiteAlert("请先填写输出目录；该目录内应包含 predictions.json。", "缺少输出目录");
    return;
  }
  const ok = await showSiteConfirm(
    "将从输出目录读取 predictions.json，恢复监控已提交的 WaveSpeed 远端任务并下载成片。\n\n不会重新上传音频，也不会重新提交远端任务。\n\n输出目录：" +
      dirRel,
    { title: "恢复远程下载", okText: "启动下载" },
  );
  if (!ok) return;
  const pre = $("wsLcBatchPlanPre");
  const btn = $("btnWsLcBatchResumeDownload");
  try {
    if (btn) btn.disabled = true;
    wsLcBatchStopPoll();
    if (pre) {
      pre.hidden = false;
      pre.textContent = "正在启动远程下载恢复任务…";
    }
    wsLcBatchSetJobLine("正在启动远程下载恢复任务…", true);
    const j = await api("/api/wavespeed/longcat/batch/resume-download", {
      method: "POST",
      body: JSON.stringify({ template_path: currentPath, dir_rel: dirRel }),
    });
    wsLcBatchJobId = j.job_id ? String(j.job_id) : "";
    if (!wsLcBatchJobId) throw new Error("服务端未返回 job_id");
    wsLcBatchPersistJobId(wsLcBatchJobId);
    wsLcBatchSetJobLine("已启动远程下载恢复任务…", true);
    await wsLcBatchPollOnce({ silentFail: true });
    wsLcBatchPollTimer = setInterval(() => {
      void wsLcBatchPollOnce({ silentFail: true });
    }, 2500);
  } catch (e) {
    const msg = String((e && e.message) || e || "恢复远程下载失败");
    if (pre) {
      pre.hidden = false;
      pre.textContent = msg;
    }
    wsLcBatchSetJobLine("恢复远程下载失败：" + msg, false);
    await showSiteAlert(msg, "恢复远程下载失败");
  } finally {
    wsLcBatchRefreshUi();
  }
}

async function wsLcBatchPreflightVoiceFiles() {
  const plan = await wsLcBatchLoadPlan({ force: false });
  const v = wsLcBatchValidatePlan(plan);
  if (!v.ok) return v;
  return { ok: true, plan: v.plan };
}

/** 批量提交前确认弹窗：各镜源口播 vs 远程提交首段计划（与 build_voice_segments_plan 一致）。 */
function formatWsLcBatchSubmitClipSummary(plan) {
  if (!plan || !Array.isArray(plan.segments)) return "";
  const target = Number(plan.submit_audio_sec);
  const targetLabel = Number.isFinite(target) ? target : 15;
  const lines = [
    "远程提交音频（每镜仅截取源口播开头 " +
      targetLabel +
      "s；短音频取全长）",
    "",
    "镜号       源口播   提交数   提交时长",
  ];
  let totalSrc = 0;
  let totalSubmit = 0;
  let totalClips = 0;
  for (const seg of plan.segments) {
    if (!seg || typeof seg !== "object") continue;
    const kind = String(seg.kind || "");
    const id = String(seg.id || "");
    if (kind === "scene" || kind === "bridge") {
      const src = Number(seg.source_audio_duration_sec) || 0;
      const clips = Array.isArray(seg.submit_clips) ? seg.submit_clips : [];
      const clipCount = clips.length || Number(seg.submit_clip_count) || 0;
      totalSrc += src;
      totalClips += clipCount;
      const idx =
        seg.scene_index != null && Number.isInteger(seg.scene_index)
          ? seg.scene_index + 1
          : id;
      const label = (
        kind === "bridge" ? "过渡 " + idx : "分镜 " + idx
      ).padEnd(8, " ");
      const srcS = (src.toFixed(2) + "s").padStart(8, " ");
      const cntS = String(clipCount || "—").padStart(7, " ");
      const durParts = clips
        .map((c) => Number(c && c.duration_sec) || 0)
        .filter((d) => d > 0)
        .map((d) => d.toFixed(1) + "s");
      totalSubmit += clips.reduce(
        (sum, c) => sum + (Number(c && c.duration_sec) || 0),
        0,
      );
      const durS = durParts.length ? durParts.join(" + ") : "—";
      lines.push(label + srcS + cntS + "   " + durS);
    } else if (kind === "silent") {
      const d = Number(seg.silent_duration_sec) || 0;
      const idx =
        seg.scene_index != null && Number.isInteger(seg.scene_index)
          ? "镜" + (seg.scene_index + 1) + " 后"
          : id;
      lines.push(
        ("垫片 " + idx).padEnd(8, " ") +
          (d.toFixed(2) + "s").padStart(8, " ") +
          "      —   （bridge 垫片，不提交远程）",
      );
    }
  }
  lines.push("");
  lines.push(
    "合计：口播 " +
      totalSrc.toFixed(2) +
      "s · 远程提交 " +
      totalSubmit.toFixed(2) +
      "s / " +
      totalClips +
      " 段",
  );
  lines.push(
    "说明：每镜只用源音频开头一段远程渲染为 sNNN.mp4；源音频完整时长仍写入 manifest 供后续拼接参考。",
  );
  return lines.join("\n");
}

async function wsLcBatchPollOnce(opts = {}) {
  const silentFail = !!opts.silentFail;
  if (!wsLcBatchJobId) return null;
  try {
    const q = encodeURIComponent(wsLcBatchJobId);
    const st = await api("/api/wavespeed/longcat/batch/status?job_id=" + q);
    const stat = String(st.status || "");
    const done = Number(st.segments_done || 0);
    const total = Number(st.segments_total || 0);
    const failed = Number(st.segments_failed || 0);
    const cur = st.current ? String(st.current) : "";
    if (stat === "running" || stat === "queued") {
      const progress =
        failed > 0
          ? "成功 " + done + "/" + total + " · 失败 " + failed
          : done + "/" + total;
      wsLcBatchSetJobLine(
        "进行中 " + progress + (cur ? " · 当前 " + cur : ""),
        true,
      );
      return stat === "queued" ? "queued" : "running";
    }
    if (stat === "done" || stat === "partial") {
      wsLcBatchStopPoll();
      wsLcBatchPersistJobId("");
      wsLcBatchJobId = "";
      const out = st.out_dir_rel ? String(st.out_dir_rel) : "";
      const errors = Array.isArray(st.errors) ? st.errors : [];
      wsLcBatchSetJobLine(
        (stat === "partial"
          ? "部分完成 · 成功 " + done + "/" + total + " · 失败 " + failed
          : "已完成") +
          " · 输出 " +
          (out || "（见 manifest.json）") +
          (errors.length ? " · 失败详情见 predictions.json" : ""),
        false,
      );
      const od = $("wsLcBatchOutDir");
      if (od && out && !String(od.value || "").trim()) od.value = out;
      wsLcBatchRefreshUi();
      return stat === "partial" ? "partial" : "done";
    }
    if (stat === "failed") {
      wsLcBatchStopPoll();
      wsLcBatchPersistJobId("");
      wsLcBatchJobId = "";
      const err = st.error ? String(st.error) : "失败";
      wsLcBatchSetJobLine("失败：" + err, false);
      if (!silentFail) await showSiteAlert(err, "批量渲染失败");
      return "failed";
    }
    return null;
  } catch (e) {
    const msg = String(e.message || e);
    if (/未知\s*job|未知\s*job_id/i.test(msg)) {
      wsLcBatchStopPoll();
      wsLcBatchPersistJobId("");
      wsLcBatchJobId = "";
      wsLcBatchSetJobLine("", false);
      return "gone";
    }
    wsLcBatchSetJobLine("状态轮询失败：" + msg, false);
    return "error";
  }
}

async function wsLcBatchStart(submitMode = "serial") {
  const mode = String(submitMode || "serial") === "async" ? "async" : "serial";
  if (!currentPath) {
    await showSiteAlert("请先加载模版");
    return;
  }
  const img = await wsLcBatchRequireImageUrlForStart();
  if (!img) return;
  const resEl = $("wsInfResolution");
  const resolution = resEl ? String(resEl.value || "720p").trim() : "720p";
  const ta = $("wsInfPrompt");
  const prompt = ta ? String(ta.value || "") : "";
  const sd = $("wsInfSeed");
  const seedRaw = sd && sd.value !== "" ? String(sd.value).trim() : "-1";
  let seedNum = -1;
  if (seedRaw !== "") {
    const sn = Number(seedRaw);
    if (Number.isInteger(sn) && sn >= -1 && sn <= 2147483647) seedNum = sn;
  }
  const odInp = $("wsLcBatchOutDir");
  const outExtra = odInp && odInp.value ? String(odInp.value).trim() : "";
  let plan = null;
  wsLcBatchSetJobLine("预检 voice 文件…", true);
  try {
    const pre = await wsLcBatchPreflightVoiceFiles();
    if (!pre || !pre.ok) {
      if (pre && pre.message) {
        await showSiteAlert(pre.message, pre.title || "声音文件预检失败");
      }
      return;
    }
    plan = pre.plan;
  } catch (e) {
    const msg = e && e.message ? e.message : String(e);
    await showSiteAlert(msg, "声音文件预检失败");
    return;
  } finally {
    wsLcBatchSetJobLine("", false);
  }

  let clipSummary = "";
  try {
    clipSummary = formatWsLcBatchSubmitClipSummary(plan);
  } catch (e) {
    await showSiteAlert(
      "截取时长表生成失败：" + (e && e.message ? e.message : String(e)),
      "无法确认提交",
    );
    return;
  }
  if (!clipSummary.trim()) {
    await showSiteAlert(
      "未能生成截取时长表（计划数据不完整）。请先点「刷新计划」再试。",
      "无法确认提交",
    );
    return;
  }

  const ok = await showSiteConfirm(
    [
      "模版：" + currentPath,
      "参考图直链：" + img.slice(0, 72) + (img.length > 72 ? "…" : ""),
      "分辨率：" + resolution,
      mode === "async"
        ? "将先提交所有未落盘片段到 WaveSpeed，再并行等待远端成片并下载"
        : "将按 voice 片段依次提交（耗时较长）",
      "",
      clipSummary,
    ].join("\n"),
    {
      title: mode === "async" ? "确认异步批量提交" : "确认开始批量渲染",
      okText: mode === "async" ? "异步批量提交" : "开始批量渲染",
    },
  );
  if (!ok) return;

  wsLcBatchStopPoll();
  wsLcBatchJobId = "";
  wsLcBatchPersistJobId("");
  try {
    const body = {
      template_path: currentPath,
      image_url: img,
      resolution,
      prompt,
      seed: seedNum,
      submit_mode: mode,
    };
    if (outExtra) body.out_dir_rel = outExtra;
    const j = await api("/api/wavespeed/longcat/batch/start", {
      method: "POST",
      body: JSON.stringify(body),
    });
    wsLcBatchJobId = j.job_id ? String(j.job_id) : "";
    if (!wsLcBatchJobId) throw new Error("未返回 job_id");
    wsLcBatchPersistJobId(wsLcBatchJobId);
    wsLcBatchSetJobLine("已启动…", true);
    wsLcBatchPollTimer = setInterval(() => void wsLcBatchPollOnce(), 1300);
    void wsLcBatchPollOnce();
  } catch (e) {
    await showSiteAlert(e.message || e, "启动失败");
    wsLcBatchSetJobLine("", false);
    wsLcBatchPersistJobId("");
  }
}

async function wsLcBatchStitch() {
  if (!currentPath) {
    await showSiteAlert("请先加载模版");
    return;
  }
  const odInp = $("wsLcBatchOutDir");
  const dirRel = odInp ? String(odInp.value || "").trim() : "";
  if (!dirRel) {
    await showSiteAlert("请填写输出目录");
    return;
  }
  const ok = await showSiteConfirm(
    "将目录内各段 mp4 与垫片拼接为 longcat_stitched.mp4？\n" + dirRel,
    { title: "确认拼接成片", okText: "拼接成片" },
  );
  if (!ok) return;
    try {
      wsLcBatchSetJobLine("拼接中…", true);
      const j = await api("/api/wavespeed/longcat/batch/stitch", {
        method: "POST",
        body: JSON.stringify({
          template_path: currentPath,
          dir_rel: dirRel,
        }),
      });
    wsLcBatchSetJobLine(
      "拼接完成：" +
        (j.stitched_rel || "") +
        (j.duration_sec != null
          ? " · 时长 " + Number(j.duration_sec).toFixed(2) + "s"
          : ""),
      false,
    );
    await showSiteAlert("已写入：\n" + (j.stitched_rel || ""), "拼接完成");
  } catch (e) {
    wsLcBatchSetJobLine("拼接失败：" + (e.message || e), false);
    await showSiteAlert(e.message || e, "拼接失败");
  }
}

function wireWaveSpeedLongcatBatch() {
  const bp = $("btnWsLcBatchPlan");
  if (bp) bp.addEventListener("click", () => void wsLcBatchFetchPlan());
  const br = $("btnWsLcBatchResumeDownload");
  if (br)
    br.addEventListener("click", () => void wsLcBatchResumeRemoteDownload());
  const bs = $("btnWsLcBatchStart");
  if (bs) bs.addEventListener("click", () => void wsLcBatchStart());
  const ba = $("btnWsLcBatchStartAsync");
  if (ba) ba.addEventListener("click", () => void wsLcBatchStart("async"));
  const bx = $("btnWsLcBatchStitch");
  if (bx) bx.addEventListener("click", () => void wsLcBatchStitch());
  const od = $("wsLcBatchOutDir");
  if (od) {
    od.addEventListener("input", () => wsLcBatchRefreshUi());
    od.addEventListener("change", () => wsLcBatchRefreshUi());
  }
}

function uiDetailsStorageKey(detailsId) {
  const id = String(detailsId || "").trim();
  return id ? CS_UI_DETAILS_OPEN_PREFIX + id : "";
}

function getRememberedUiDetailsOpen(detailsId) {
  const key = uiDetailsStorageKey(detailsId);
  if (!key) return null;
  try {
    const raw = localStorage.getItem(key);
    if (raw === "1") return true;
    if (raw === "0") return false;
  } catch (e) {
    /* ignore */
  }
  return null;
}

function rememberUiDetailsOpen(detailsId, isOpen) {
  const key = uiDetailsStorageKey(detailsId);
  if (!key) return;
  try {
    localStorage.setItem(key, isOpen ? "1" : "0");
  } catch (e) {
    /* ignore */
  }
}

/**
 * 静态 details：按 id 记忆展开状态；无记录时用 fallbackOpen（默认 false=收起）。
 */
function bindUiDetailsOpenPersistence(detailsEl, detailsId, fallbackOpen = false) {
  if (!detailsEl || detailsEl.tagName !== "DETAILS") return;
  const id = String(detailsId || "").trim();
  if (!id) return;
  const remembered = getRememberedUiDetailsOpen(id);
  detailsEl.open = remembered == null ? !!fallbackOpen : remembered;
  if (detailsEl.dataset.wiredUiDetailsPersist === "1") return;
  detailsEl.dataset.wiredUiDetailsPersist = "1";
  detailsEl.addEventListener("toggle", () => {
    rememberUiDetailsOpen(id, !!detailsEl.open);
  });
}

/** 配置页与弹窗内带固定 id 的 details（与卡片折叠独立存储，父子可同时记忆） */
function wireStaticDetailsOpenPersistence() {
  const ids = [
    "tplDetConfigTpl",
    "hooksDefaultsCard",
    "hotwordsDefaultsCard",
    "backgroundCard",
    "scenePickSection",
    "sceneTitleCard",
    "sceneEditorSection",
    "hooksDefaultsDetMotion",
    "hooksDefaultsDetDrawtext",
    "hooksDefaultsDetMedia",
    "hooksDefaultsDetPip",
    "hookMgrMediaModPath",
    "hookMgrMediaModTiming",
    "hookMgrMediaModSize",
    "hookInsertMediaModPath",
    "hookInsertMediaModTiming",
    "hookInsertMediaModSize",
    "hwDlgExtra",
  ];
  ids.forEach((id) => {
    const el = $(id);
    if (el && el.tagName === "DETAILS") bindUiDetailsOpenPersistence(el, id, false);
  });
}

/** 点击分段导航时，自动展开对应 details 并滚动定位。 */
function wireOpenDetailsLinks(root = document) {
  if (!root || typeof root.querySelectorAll !== "function") return;
  root.querySelectorAll("a[data-open-details]").forEach((a) => {
    if (a.dataset.wiredOpenDetails === "1") return;
    a.dataset.wiredOpenDetails = "1";
    a.addEventListener("click", (ev) => {
      ev.preventDefault();
      const sel = String(a.getAttribute("data-open-details") || "").trim();
      if (!sel) return;
      const det = document.querySelector(sel);
      if (det && det.tagName === "DETAILS") {
        det.open = true;
        det.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
      }
      const target = document.querySelector(sel);
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
}

/** 主界面与各 dialog 内静态按钮：按语义补图标（需在绑定 click 前后均可调用） */
function applyConfigStudioButtonIcons() {
  setButtonIconContent($("btnLoad"), UI_ICONS.load, "加载");
  setButtonIconContent($("btnSave"), UI_ICONS.save, "应用分镜并编辑");
  setButtonIconContent($("btnPreviewRefresh"), UI_ICONS.refresh, "刷新预览");
  setButtonIconContent(
    $("audioLibRandomMusicBtn"),
    UI_ICONS.play,
    "随心听"
  );
  setButtonIconContent($("wsInfAudioBrowse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("wsInfImageBrowse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("btnWsInfSubmit"), UI_ICONS.cloudRender, "提交云端渲染");
  setButtonIconContent(
    $("btnStripContinueRenderFull"),
    UI_ICONS.layers,
    "全镜拼接成片"
  );
  setButtonIconContent($("hwf_media_browse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("hwf_material_base_browse"), UI_ICONS.folder, "目录…");
  setButtonIconContent($("hwGroupAdd"), UI_ICONS.plusCircle, "+ 添加素材格");
  setButtonIconContent($("hwDlgDelete"), UI_ICONS.trash, "删除本条热词");
  setButtonIconContent($("hwDlgCancel"), UI_ICONS.x, "取消");
  setButtonIconContent($("hwDlgSave"), UI_ICONS.save, "保存到本条热词");
  setButtonIconContent($("hwf_sfx_browse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("hwf_sfx_base_browse"), UI_ICONS.folder, "目录…");
  setButtonIconContent(
    $("hotwordsDefaultsSfxBase_browse"),
    UI_ICONS.folder,
    "目录…"
  );
  setButtonIconContent(
    $("hotwordsDefaultsSfx_browse"),
    UI_ICONS.folder,
    "浏览…"
  );
  setButtonIconContent($("hooksDefaultsSfxEnterBase_browse"), UI_ICONS.folder, "目录…");
  setButtonIconContent($("hooksDefaultsSfxExitBase_browse"), UI_ICONS.folder, "目录…");
  setButtonIconContent($("hooksDefaultsSfxEnter_browse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("hooksDefaultsSfxExit_browse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("hookInsertSfxEnterBase_browse"), UI_ICONS.folder, "目录…");
  setButtonIconContent($("hookInsertSfxExitBase_browse"), UI_ICONS.folder, "目录…");
  setButtonIconContent($("hookInsertSfxEnter_browse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("hookInsertSfxExit_browse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("hookMgrSfxEnterBase_browse"), UI_ICONS.folder, "目录…");
  setButtonIconContent($("hookMgrSfxExitBase_browse"), UI_ICONS.folder, "目录…");
  setButtonIconContent($("hookMgrSfxEnter_browse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("hookMgrSfxExit_browse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent($("hookInsertMediaBrowse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent(
    $("hookInsert_material_base_browse"),
    UI_ICONS.folder,
    "目录…"
  );
  setButtonIconContent($("hookInsertCancel"), UI_ICONS.x, "取消");
  setButtonIconContent($("hookInsertSave"), UI_ICONS.filePlus, "插入到光标处");
  setButtonIconContent(
    $("hookMgrDelete"),
    UI_ICONS.trash,
    "从正文移除该钩并删除配置"
  );
  setButtonIconContent($("hookMgrMediaBrowse"), UI_ICONS.folder, "浏览…");
  setButtonIconContent(
    $("hookMgr_material_base_browse"),
    UI_ICONS.folder,
    "目录…"
  );
  setButtonIconContent($("hookMgrCancel"), UI_ICONS.x, "关闭");
  setButtonIconContent($("hookMgrSave"), UI_ICONS.save, "保存本条 hook");
  setButtonIconContent($("btnSaveHooksDefaults"), UI_ICONS.save, "保存钩子默认配置");
  setButtonIconContent(
    $("btnSaveHotwordsDefaults"),
    UI_ICONS.save,
    "保存热词默认配置"
  );
  setButtonIconContent($("btnRenderCancel"), UI_ICONS.x, "终止任务");
}

function revokePreviewAudioBlobUrl() {
  if (previewAudioBlobUrl) {
    URL.revokeObjectURL(previewAudioBlobUrl);
    previewAudioBlobUrl = "";
  }
}

function isPreviewMediaPlaying() {
  const a = $("audioPlayer");
  const v = $("player");
  const audioPlaying =
    a &&
    !a.hidden &&
    a.src &&
    !a.paused &&
    !a.ended &&
    a.readyState > 0;
  const videoPlaying =
    v &&
    !v.hidden &&
    v.src &&
    !v.paused &&
    !v.ended &&
    v.readyState > 0;
  return !!(audioPlaying || videoPlaying);
}

function setPreviewPlaceholderMessage(msg) {
  const ph = $("previewPlaceholder");
  if (!ph) return;
  if (msg) {
    ph.textContent = msg;
    ph.style.display = "block";
    return;
  }
  updatePreviewPlaceholder();
}

function updatePreviewPlaceholder() {
  const ph = $("previewPlaceholder");
  const v = $("player");
  const a = $("audioPlayer");
  if (!ph) return;
  const hasVideo =
    v &&
    !v.hidden &&
    v.getAttribute("src") &&
    String(v.getAttribute("src")).trim() !== "";
  const hasAudio =
    a &&
    !a.hidden &&
    a.getAttribute("src") &&
    String(a.getAttribute("src")).trim() !== "";
  ph.style.display = hasVideo || hasAudio ? "none" : "block";
}

/** 预览区：提示文案 + 主按钮「生成第N镜语音」。 */
function updateRenderSceneHint() {
  const el = $("renderSceneHint");
  const btn = $("btnRenderTemplate");
  if (!el) return;
  if (!cfg || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    el.textContent =
      cfg && Array.isArray(cfg.scenes) && cfg.scenes.length === 0
        ? "当前模版暂无分镜（scenes 为空）。"
        : "请先加载含分镜的模版；语音生成以磁盘上的模版为准。";
    if (btn) {
      setButtonIconContent(btn, UI_ICONS.play, "生成语音（全流程）");
      btn.title = "";
    }
    return;
  }
  const i = Math.max(0, Math.min(selectedSceneIdx, cfg.scenes.length - 1));
  const n = i + 1;
  const total = cfg.scenes.length;
  const thru = isRenderThroughCurrentSceneEnabled();
  const soloCb = isSoloSceneRenderEnabled();
  const soloCfg = cfgUsesSoloSceneRenderContinue();

  if (thru && soloCb && soloCfg) {
    el.textContent = `当前编辑：分镜 ${n} / 共 ${total} 镜；将生成并拼接第 1～${n} 镜语音，其后分镜跳过。`;
  } else if (thru && soloCb && !soloCfg) {
    el.textContent = `当前编辑：分镜 ${n} / 共 ${total} 镜；将生成并拼接第 1～${n} 镜语音。`;
  } else if (thru && !soloCb && !soloCfg) {
    el.textContent = `当前编辑：分镜 ${n} / 共 ${total} 镜；将生成未跳过分镜的语音。`;
  } else if (thru && !soloCb && soloCfg) {
    el.textContent = `当前编辑：分镜 ${n} / 共 ${total} 镜；语音范围以模版中的 render_continue 为准。`;
  } else if (soloCfg) {
    el.textContent = `当前编辑：分镜 ${n} / 共 ${total} 镜；单镜语音试跑，生成前会按当前镜同步。`;
  } else {
    el.textContent = `当前编辑：分镜 ${n} / 共 ${total} 镜；全镜语音模式，生成后自动拼接并进入试听。`;
  }
  if (btn) {
    const soloCb2 = isSoloSceneRenderEnabled();
    let btnLabel;
    if (soloCb2 && thru) {
      btnLabel = n <= 1 ? `生成第${n}镜语音` : `生成第1～${n}镜语音`;
    } else if (soloCb2) {
      btnLabel = `生成第${n}镜语音`;
    } else {
      btnLabel = "生成全部分镜语音（全流程）";
    }
    setButtonIconContent(btn, UI_ICONS.play, btnLabel);
    if (thru && soloCb && soloCfg) {
      btn.title =
        "先静默保存并同步：第 1～" +
        n +
        " 镜清除 render_continue、其后写 render_continue（跳过）；再远程生成并拼接语音；第 " +
        n +
        " / " +
        total +
        " 镜。";
    } else if (thru && soloCb && !soloCfg) {
      btn.title =
        "先静默保存：第 1～" +
        n +
        " 镜均参与远程语音生成，完成后拼接为一条音频；共 " +
        total +
        " 镜。";
    } else if (soloCfg) {
      btn.title =
        "先静默保存并同步 render_continue（仅当前镜参与），再生成并保存语音；第 " +
        n +
        " / " +
        total +
        " 镜。";
    } else {
      btn.title =
        "先保存当前镜编辑，再生成并拼接全部分镜语音（不渲染视频、不写 render_continue）；第 " +
        n +
        " / " +
        total +
        " 镜。";
    }
  }
}

async function setPlayerSrc(relPath, bustCache) {
  const v = $("player");
  const a = $("audioPlayer");
  if (!v || !a) return;
  if (!relPath || !String(relPath).trim()) {
    previewAudioLoadSeq += 1;
    revokePreviewAudioBlobUrl();
    v.removeAttribute("src");
    v.hidden = true;
    a.pause();
    a.removeAttribute("src");
    a.hidden = true;
    updatePreviewPlaceholder();
    return;
  }
  const rel = String(relPath).trim();
  const isAudio = /\.(wav|mp3|m4a|flac|aac|ogg|opus)(?:$|[?#])/i.test(rel);
  let url = "/api/preview?path=" + encodeURIComponent(rel);
  if (bustCache) url += "&_=" + Date.now();
  if (isAudio) {
    const loadId = ++previewAudioLoadSeq;
    v.pause();
    v.removeAttribute("src");
    v.hidden = true;
    a.pause();
    a.removeAttribute("src");
    revokePreviewAudioBlobUrl();
    a.hidden = false;
    setPreviewPlaceholderMessage("正在加载完整口播（约 " + rel.split("/").pop() + "），请稍候…");
    try {
      const resp = await fetch(url);
      if (!resp.ok) {
        throw new Error("HTTP " + resp.status);
      }
      const blob = await resp.blob();
      if (loadId !== previewAudioLoadSeq) return;
      previewAudioBlobUrl = URL.createObjectURL(blob);
      a.src = previewAudioBlobUrl;
      a.preload = "auto";
      updatePreviewPlaceholder();
    } catch (e) {
      if (loadId !== previewAudioLoadSeq) return;
      a.hidden = true;
      setPreviewPlaceholderMessage(
        "口播预览加载失败：" + (e && e.message ? e.message : e)
      );
    }
    return;
  }
  previewAudioLoadSeq += 1;
  revokePreviewAudioBlobUrl();
  a.pause();
  a.removeAttribute("src");
  a.hidden = true;
  v.src = url;
  v.hidden = false;
  updatePreviewPlaceholder();
}

/** output_name → 同目录 `<stem>_spoken.mp3`（与服务端拼接落盘规则一致）。 */
function spokenRelFromOutputName(outputName) {
  const on = String(outputName || "")
    .trim()
    .replace(/\\/g, "/");
  if (!on) return "";
  const parts = on.split("/");
  const file = parts.pop() || "video.mp4";
  const stem = file.replace(/\.[^.]+$/, "") || "video";
  parts.push(stem + "_spoken.mp3");
  return parts.join("/");
}

/**
 * 从内存 cfg.output_name 同步预览：优先已存在的成片视频，否则挂同目录已生成的口播音频。
 * 避免刷新后只指向尚不存在的 video.mp4，预览区时长变成 0。
 */
async function syncPreviewFromCfg(bustCache) {
  const inp = $("previewPath");
  if (!inp) return;
  const on =
    cfg && cfg.output_name != null ? String(cfg.output_name).trim() : "";
  if (!on) {
    inp.value = "";
    setPlayerSrc("", bustCache);
    return;
  }
  let pick = on;
  try {
    const j = await api(
      "/api/preview/resolve?output_name=" + encodeURIComponent(on)
    );
    if (j && j.exists && j.path) {
      pick = String(j.path).trim();
    }
  } catch (_) {
    const spoken = spokenRelFromOutputName(on);
    if (spoken) pick = spoken;
  }
  inp.value = pick;
  setPlayerSrc(pick, bustCache);
}

/** 根级 render_debug / local_tts_debug / 全局叠层开关 ↔ 勾选框（与 scene 模版顶层字段一致）。 */
function syncRootTemplateFlagsFromCfg() {
  if (!cfg) return;
  const rd = $("cfgRenderDebug");
  const lt = $("cfgLocalTtsDebug");
  const bs = $("cfgBurnSubtitles");
  const de = $("cfgDisclaimerEnabled");
  const gb = $("cfgGlobalBrandEnabled");
  if (rd) rd.checked = !!cfg.render_debug;
  if (lt) lt.checked = !!cfg.local_tts_debug;
  if (bs) {
    const renderCfg =
      cfg.render && typeof cfg.render === "object" && !Array.isArray(cfg.render)
        ? cfg.render
        : {};
    bs.checked = renderCfg.burn_subtitles !== false;
  }
  if (de) {
    const raw = cfg.disclaimer;
    de.checked = !!(
      typeof raw === "string" ||
      (raw && typeof raw === "object" && raw.enabled !== false)
    );
  }
  if (gb) {
    const raw = cfg.global_brand;
    gb.checked = !!(
      typeof raw === "string" ||
      (raw && typeof raw === "object" && raw.enabled !== false)
    );
  }
}

/** 根级 canvas.width / height / fps ↔ 配置模版面板。 */
function syncCanvasFromCfg() {
  if (!cfg) return;
  const wEl = $("cfgCanvasWidth");
  const hEl = $("cfgCanvasHeight");
  const fEl = $("cfgCanvasFps");
  const cv = cfg.canvas && typeof cfg.canvas === "object" ? cfg.canvas : {};
  const defW = 1280;
  const defH = 720;
  const defF = 30;
  const gw =
    cv.width != null && String(cv.width).trim() !== ""
      ? parseInt(String(cv.width), 10)
      : defW;
  const gh =
    cv.height != null && String(cv.height).trim() !== ""
      ? parseInt(String(cv.height), 10)
      : defH;
  const gf =
    cv.fps != null && String(cv.fps).trim() !== ""
      ? parseInt(String(cv.fps), 10)
      : defF;
  if (wEl) {
    wEl.value =
      Number.isFinite(gw) && gw >= 16 ? String(gw) : String(defW);
  }
  if (hEl) {
    hEl.value =
      Number.isFinite(gh) && gh >= 16 ? String(gh) : String(defH);
  }
  if (fEl) {
    fEl.value =
      Number.isFinite(gf) && gf >= 1 ? String(gf) : String(defF);
  }
}

function collectCanvasIntoCfg() {
  if (!cfg) return;
  const wEl = $("cfgCanvasWidth");
  const hEl = $("cfgCanvasHeight");
  const fEl = $("cfgCanvasFps");
  const sw = wEl ? String(wEl.value).trim() : "";
  const sh = hEl ? String(hEl.value).trim() : "";
  const sf = fEl ? String(fEl.value).trim() : "";
  if (!sw || !sh || !sf) {
    return;
  }
  const nw = parseInt(sw, 10);
  const nh = parseInt(sh, 10);
  const nf = parseInt(sf, 10);
  if (
    !Number.isFinite(nw) ||
    nw < 16 ||
    nw > 7680 ||
    !Number.isFinite(nh) ||
    nh < 16 ||
    nh > 4320 ||
    !Number.isFinite(nf) ||
    nf < 1 ||
    nf > 120
  ) {
    return;
  }
  cfg.canvas = { width: nw, height: nh, fps: nf };
}

function updateBackgroundCardVisibility() {
  const el = $("backgroundCard");
  if (!el) return;
  el.hidden = !cfg || !cfg.scenes || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0;
}

function syncBackgroundColorOnlyRowState() {
  const cb = $("backgroundColorOnly");
  const base = $("backgroundMediaBase");
  const med = $("backgroundMedia");
  const spd = $("backgroundMediaPlaybackSpeed");
  const fitM = $("backgroundFitMode");
  const ox = $("backgroundCropOffsetX");
  const oy = $("backgroundCropOffsetY");
  const bb = $("btnBackgroundMediaBaseBrowse");
  const bm = $("btnBrowseBackgroundMedia");
  const dis = !!(cb && cb.checked);
  [base, med, spd, fitM, ox, oy].forEach((el) => {
    if (el) el.disabled = dis;
  });
  [bb, bm].forEach((b) => {
    if (b) b.disabled = dis;
  });
}

function fillBackgroundFormFromCfg() {
  if (!cfg) return;
  const bg = cfg.background;
  if (!bg || typeof bg !== "object") return;
  
  const enabled = $("backgroundEnabled");
  const color = $("backgroundColor");
  const media = $("backgroundMedia");
  const speed = $("backgroundMediaPlaybackSpeed");
  const colorOnlyEl = $("backgroundColorOnly");

  const mediaKey =
    (bg.media && String(bg.media).trim()) ||
    (bg.image && String(bg.image).trim()) ||
    (bg.image_path && String(bg.image_path).trim()) ||
    "";
  const hasMedia = !!mediaKey;

  if (enabled) enabled.checked = !!bg.enabled;
  if (color) {
    const c = bg.color != null ? String(bg.color).trim() : "";
    color.value = c || "#101010";
  }
  if (colorOnlyEl) {
    colorOnlyEl.checked = !hasMedia;
  }
  syncBackgroundColorOnlyRowState();

  if (media) {
    if (hasMedia) {
      const baseEl = $("backgroundMediaBase");
      const { base, rel } = splitMediaPathForForm(
        mediaKey,
        getBackgroundMediaBaseFromUi
      );
      if (baseEl) baseEl.value = base;
      media.value = rel;
    } else {
      const baseEl = $("backgroundMediaBase");
      if (baseEl) baseEl.value = "";
      media.value = "";
    }
  }
  if (speed) {
    if (!hasMedia) {
      speed.value = "";
    } else {
      const rawSp =
        bg.media_playback_speed != null
          ? bg.media_playback_speed
          : bg.playback_speed;
      if (rawSp != null && String(rawSp).trim() !== "") {
        const n = parseFloat(rawSp);
        speed.value =
          !Number.isNaN(n) && Number.isFinite(n) ? String(n) : "";
      } else {
        speed.value = "";
      }
    }
  }
  const fitM = $("backgroundFitMode");
  const oxEl = $("backgroundCropOffsetX");
  const oyEl = $("backgroundCropOffsetY");
  if (fitM) {
    let m =
      bg.fit_mode != null && String(bg.fit_mode).trim() !== ""
        ? String(bg.fit_mode).trim().toLowerCase()
        : "cover";
    if (m === "letterbox" || m === "fit" || m === "inside") m = "contain";
    if (m === "fill" || m === "force_fill" || m === "full") m = "stretch";
    if (m !== "contain" && m !== "stretch") m = "cover";
    fitM.value = m;
  }
  if (oxEl) {
    const v = bg.crop_offset_x;
    if (v != null && String(v).trim() !== "") {
      const n = parseFloat(v);
      oxEl.value =
        !Number.isNaN(n) && Number.isFinite(n) ? String(n) : "";
    } else {
      oxEl.value = "";
    }
  }
  if (oyEl) {
    const v = bg.crop_offset_y;
    if (v != null && String(v).trim() !== "") {
      const n = parseFloat(v);
      oyEl.value =
        !Number.isNaN(n) && Number.isFinite(n) ? String(n) : "";
    } else {
      oyEl.value = "";
    }
  }
  const bgMediaRow = $("backgroundMediaPathRow");
  if (bgMediaRow) {
    pathRowSetExplicitOff(
      bgMediaRow,
      Object.prototype.hasOwnProperty.call(bg, "media") && bg.media == null
    );
  }
}

function collectBackgroundIntoCfg() {
  if (!cfg) return;
  const bg = (cfg.background = cfg.background || {});
  
  const enabled = $("backgroundEnabled");
  const color = $("backgroundColor");
  const media = $("backgroundMedia");
  const speed = $("backgroundMediaPlaybackSpeed");
  const colorOnly = $("backgroundColorOnly");

  if (enabled) bg.enabled = !!enabled.checked;
  if (color) {
    const v = color.value != null ? String(color.value).trim() : "";
    if (v) bg.color = v;
    else delete bg.color;
  }

  if (colorOnly && colorOnly.checked) {
    delete bg.media;
    delete bg.image;
    delete bg.image_path;
    delete bg.media_playback_speed;
    delete bg.playback_speed;
    delete bg.fit_mode;
    delete bg.crop_offset_x;
    delete bg.crop_offset_y;
  } else {
    const bgRow = $("backgroundMediaPathRow");
    if (bgRow && pathRowIsExplicitOff(bgRow)) {
      bg.media = null;
      delete bg.image;
      delete bg.image_path;
      delete bg.media_playback_speed;
      delete bg.playback_speed;
      delete bg.fit_mode;
      delete bg.crop_offset_x;
      delete bg.crop_offset_y;
    } else {
    const rel = media && media.value != null ? String(media.value).trim() : "";
    const joined = materialJoin(getBackgroundMediaBaseFromUi(), rel);
    if (joined) {
      bg.media = joined;
      delete bg.image;
      delete bg.image_path;
      if (speed && speed.value !== "" && speed.value != null) {
        const n = parseFloat(speed.value);
        if (!Number.isNaN(n)) {
          bg.media_playback_speed = n;
          delete bg.playback_speed;
        } else {
          delete bg.media_playback_speed;
          delete bg.playback_speed;
        }
      } else {
        delete bg.media_playback_speed;
        delete bg.playback_speed;
      }
      const fitM = $("backgroundFitMode");
      const oxEl = $("backgroundCropOffsetX");
      const oyEl = $("backgroundCropOffsetY");
      let mode =
        fitM && fitM.value != null ? String(fitM.value).trim() : "cover";
      if (mode !== "contain" && mode !== "stretch") mode = "cover";
      if (mode !== "cover") bg.fit_mode = mode;
      else delete bg.fit_mode;
      const oxRaw =
        oxEl && oxEl.value != null && String(oxEl.value).trim() !== ""
          ? parseFloat(String(oxEl.value).trim())
          : 0;
      const oyRaw =
        oyEl && oyEl.value != null && String(oyEl.value).trim() !== ""
          ? parseFloat(String(oyEl.value).trim())
          : 0;
      const oxn = Number.isFinite(oxRaw) ? oxRaw : 0;
      const oyn = Number.isFinite(oyRaw) ? oyRaw : 0;
      if (oxn !== 0) bg.crop_offset_x = oxn;
      else delete bg.crop_offset_x;
      if (oyn !== 0) bg.crop_offset_y = oyn;
      else delete bg.crop_offset_y;
    } else {
      delete bg.media;
      delete bg.image;
      delete bg.image_path;
      delete bg.media_playback_speed;
      delete bg.playback_speed;
      delete bg.fit_mode;
      delete bg.crop_offset_x;
      delete bg.crop_offset_y;
    }
    }
  }
}

function collectRootTemplateFlagsIntoCfg() {
  if (!cfg) return;
  const rd = $("cfgRenderDebug");
  const lt = $("cfgLocalTtsDebug");
  const bs = $("cfgBurnSubtitles");
  const de = $("cfgDisclaimerEnabled");
  const gb = $("cfgGlobalBrandEnabled");
  if (rd) {
    if (rd.checked) cfg.render_debug = true;
    else delete cfg.render_debug;
  }
  if (lt) {
    if (lt.checked) cfg.local_tts_debug = true;
    else delete cfg.local_tts_debug;
  }
  if (bs) {
    const renderCfg =
      cfg.render && typeof cfg.render === "object" && !Array.isArray(cfg.render)
        ? cfg.render
        : {};
    renderCfg.burn_subtitles = !!bs.checked;
    cfg.render = renderCfg;
  }
  if (de) {
    const raw = cfg.disclaimer;
    if (raw && typeof raw === "object" && !Array.isArray(raw)) {
      raw.enabled = !!de.checked;
    } else if (typeof raw === "string") {
      cfg.disclaimer = { enabled: !!de.checked, text: raw };
    } else if (de.checked) {
      cfg.disclaimer = { enabled: true };
    }
  }
  if (gb) {
    const raw = cfg.global_brand;
    if (raw && typeof raw === "object" && !Array.isArray(raw)) {
      raw.enabled = !!gb.checked;
    } else if (typeof raw === "string") {
      cfg.global_brand = { enabled: !!gb.checked, text: raw };
    } else if (gb.checked) {
      cfg.global_brand = { enabled: true };
    }
  }
}

/** GUI 限定档位：vol 1.5～2.5，pitch 2～4（避免手填越界）。 */
const MINIMAX_VOL_PRESETS = [1.5, 1.8, 2, 2.2, 2.5];
const MINIMAX_PITCH_PRESETS = [2, 3, 4];

function _minimaxSelectEnsureOption(sel, value, label) {
  if (!sel || !value) return;
  const known = Array.from(sel.options).some((o) => o.value === value);
  if (!known) {
    const opt = document.createElement("option");
    opt.value = value;
    opt.textContent = label || "模版 · " + value;
    sel.appendChild(opt);
  }
  sel.value = value;
}

function _minimaxVolOptionValue(n) {
  if (!Number.isFinite(n)) return "";
  // 与 option value 对齐：2 显示为 2.0，但 value 用 "2"
  for (const p of MINIMAX_VOL_PRESETS) {
    if (Math.abs(n - p) < 1e-6) return String(p);
  }
  return String(n);
}

/** 模版根级 minimax.speed / vol / pitch / emotion ↔ 表单（与 JSON5 / T2A voice_setting 一致）。 */
function syncMinimaxTtsExtrasFromCfg() {
  if (!cfg) return;
  const mm =
    cfg.minimax && typeof cfg.minimax === "object" && !Array.isArray(cfg.minimax)
      ? cfg.minimax
      : {};
  const sp = $("cfgMinimaxSpeed");
  const vo = $("cfgMinimaxVol");
  const pi = $("cfgMinimaxPitch");
  const em = $("cfgMinimaxEmotion");
  if (sp) {
    if (mm.speed != null && String(mm.speed).trim() !== "") {
      const n = Number(mm.speed);
      sp.value =
        Number.isFinite(n) && n >= 0.25 && n <= 4 ? String(n) : "";
    } else {
      sp.value = "";
    }
  }
  if (vo) {
    if (mm.vol != null && String(mm.vol).trim() !== "") {
      const n = Number(mm.vol);
      if (Number.isFinite(n)) {
        const v = _minimaxVolOptionValue(n);
        const inPreset = MINIMAX_VOL_PRESETS.some((p) => Math.abs(n - p) < 1e-6);
        if (inPreset) {
          vo.value = v;
        } else {
          _minimaxSelectEnsureOption(vo, v, "模版 · " + n);
        }
      } else {
        vo.value = "";
      }
    } else {
      vo.value = "";
    }
  }
  if (pi) {
    if (mm.pitch != null && String(mm.pitch).trim() !== "") {
      const n = Number(mm.pitch);
      if (Number.isFinite(n)) {
        const rounded = Math.round(n);
        const v = String(rounded);
        if (MINIMAX_PITCH_PRESETS.includes(rounded)) {
          pi.value = v;
        } else {
          _minimaxSelectEnsureOption(pi, v, "模版 · " + rounded);
        }
      } else {
        pi.value = "";
      }
    } else {
      pi.value = "";
    }
  }
  if (em) {
    const ev =
      mm.emotion != null && String(mm.emotion).trim() !== ""
        ? String(mm.emotion).trim()
        : "";
    if (em.tagName === "SELECT") {
      _minimaxSelectEnsureOption(em, ev, "模版 · " + ev);
      if (!ev) em.value = "";
    } else {
      em.value = ev;
    }
  }
}

function collectMinimaxTtsExtrasIntoCfg() {
  if (!cfg) return;
  const sp = $("cfgMinimaxSpeed");
  const vo = $("cfgMinimaxVol");
  const pi = $("cfgMinimaxPitch");
  const em = $("cfgMinimaxEmotion");
  const hadMinimax =
    cfg.minimax &&
    typeof cfg.minimax === "object" &&
    !Array.isArray(cfg.minimax);
  const rawSp = sp && sp.value != null ? String(sp.value).trim() : "";
  const rawVo = vo && vo.value != null ? String(vo.value).trim() : "";
  const rawPi = pi && pi.value != null ? String(pi.value).trim() : "";
  const rawEm = em && em.value != null ? String(em.value).trim() : "";
  if (!hadMinimax && !rawSp && !rawVo && !rawPi && !rawEm) {
    return;
  }
  if (
    !cfg.minimax ||
    typeof cfg.minimax !== "object" ||
    Array.isArray(cfg.minimax)
  ) {
    cfg.minimax = {};
  }
  if (sp) {
    if (!rawSp) {
      delete cfg.minimax.speed;
    } else {
      const n = parseFloat(rawSp);
      if (Number.isFinite(n) && n >= 0.25 && n <= 4) {
        cfg.minimax.speed = n;
      } else {
        delete cfg.minimax.speed;
      }
    }
  }
  if (vo) {
    if (!rawVo) {
      delete cfg.minimax.vol;
    } else {
      const n = parseFloat(rawVo);
      const ok = MINIMAX_VOL_PRESETS.some((p) => Math.abs(n - p) < 1e-6);
      if (ok) cfg.minimax.vol = n;
      else delete cfg.minimax.vol;
    }
  }
  if (pi) {
    if (!rawPi) {
      delete cfg.minimax.pitch;
    } else {
      const n = Math.round(parseFloat(rawPi));
      if (MINIMAX_PITCH_PRESETS.includes(n)) cfg.minimax.pitch = n;
      else delete cfg.minimax.pitch;
    }
  }
  if (em) {
    if (!rawEm) delete cfg.minimax.emotion;
    else cfg.minimax.emotion = rawEm;
  }
  if (Object.keys(cfg.minimax).length === 0) {
    delete cfg.minimax;
  }
}

function _readMinimaxVoiceByTemplateMap() {
  try {
    const raw = localStorage.getItem(CS_MINIMAX_VOICE_BY_TEMPLATE_KEY);
    if (!raw) return {};
    const o = JSON.parse(raw);
    return o && typeof o === "object" && !Array.isArray(o) ? o : {};
  } catch (_) {
    return {};
  }
}

function _writeMinimaxVoiceByTemplateMap(map) {
  try {
    localStorage.setItem(CS_MINIMAX_VOICE_BY_TEMPLATE_KEY, JSON.stringify(map));
  } catch (_) {}
}

function getStoredMinimaxVoiceForTemplate(relPath) {
  const p = relPath != null ? String(relPath).trim() : "";
  if (!p) return "";
  const m = _readMinimaxVoiceByTemplateMap();
  const v = m[p];
  return v != null && String(v).trim() ? String(v).trim() : "";
}

function setStoredMinimaxVoiceForTemplate(relPath, voiceId) {
  const p = relPath != null ? String(relPath).trim() : "";
  if (!p) return;
  const m = _readMinimaxVoiceByTemplateMap();
  const v = voiceId != null ? String(voiceId).trim() : "";
  if (!v) delete m[p];
  else m[p] = v;
  _writeMinimaxVoiceByTemplateMap(m);
}

function ensureMinimaxVoiceOption(selectEl, voiceId) {
  if (!selectEl || !voiceId) return;
  const v = String(voiceId).trim();
  if (!v) return;
  const exists = Array.from(selectEl.options).some((o) => o.value === v);
  if (exists) return;
  const opt = document.createElement("option");
  opt.value = v;
  opt.textContent = "模版或记忆 · " + v;
  selectEl.appendChild(opt);
}

/** 下拉第三项：第 1 项为 env 默认占位，第 2/3 项起为 minimax.env 音色列表。 */
function getDefaultMinimaxVoiceSelectValue(selectEl) {
  if (!selectEl || selectEl.options.length < 3) return "";
  const opt = selectEl.options[2];
  const v = opt && opt.value != null ? String(opt.value).trim() : "";
  return v;
}

async function refreshMinimaxVoiceOptions() {
  const sel = $("cfgMinimaxVoiceSelect");
  if (!sel) return;
  const keep = sel.value;
  sel.innerHTML = "";
  const empty = document.createElement("option");
  empty.value = "";
  empty.textContent = "（默认：minimax.env 主音色 / 模版 minimax.voice_id）";
  sel.appendChild(empty);
  try {
    const data = await api("/api/minimax/voice-ids");
    const arr = data && Array.isArray(data.voices) ? data.voices : [];
    for (const row of arr) {
      const val = row.value != null ? String(row.value).trim() : "";
      if (!val) continue;
      const opt = document.createElement("option");
      opt.value = val;
      const key = row.key != null ? String(row.key) : "";
      opt.textContent = key ? key + " · " + val : val;
      sel.appendChild(opt);
    }
  } catch (_) {
    /* 无服务或网络错误时仅保留默认项 */
  }
  if (keep && Array.from(sel.options).some((o) => o.value === keep)) {
    sel.value = keep;
  }
}

function syncMinimaxVoiceSelectForCurrentTemplate() {
  const sel = $("cfgMinimaxVoiceSelect");
  if (!sel || !currentPath) return;
  let want = getStoredMinimaxVoiceForTemplate(currentPath);
  if (
    !want &&
    cfg &&
    cfg.minimax &&
    typeof cfg.minimax === "object" &&
    cfg.minimax.voice_id
  ) {
    want = String(cfg.minimax.voice_id).trim();
  }
  if (!want) {
    want = getDefaultMinimaxVoiceSelectValue(sel);
  }
  ensureMinimaxVoiceOption(sel, want);
  const ok = want && Array.from(sel.options).some((o) => o.value === want);
  sel.value = ok ? want : "";
}

let renderPollTimer = null;
/** 当前轮询中的后台任务 id（渲染或拼接）；用于「终止」POST /api/jobs/:id/cancel */
let renderActiveJobId = null;
let infLastResultJobId = null;
/** 最近一次 InfiniteTalk 渲染任务 id（用于下载按钮的就绪态/点击校验） */
let infLastRenderJobId = null;
let infLastUploadId = null;
let infEcsConnected = false;
let infEcsPowerBusy = false;
let infEcsPowerStatus = "Unknown";
let infEcsPowerPollTimer = null;
let infUploadBusy = false;
let infDeleteBusy = false;
let infDownloadBusy = false;
let infProcCheckBusy = false;
let infUploadSource = "unknown"; // unknown | uploaded | reused
let infPresetCatalog = [];
let infPresetMeta = {};

function readInfiniteTalkRenderSession() {
  try {
    const raw = localStorage.getItem(CS_INF_LAST_RENDER_SESSION_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw);
    return data && typeof data === "object" ? data : null;
  } catch (_) {
    return null;
  }
}

function persistInfiniteTalkRenderSession(patch) {
  const jobId = String((patch && (patch.job_id || patch.jobId)) || infLastRenderJobId || "").trim();
  if (!jobId) return;
  const prev = readInfiniteTalkRenderSession() || {};
  const uploadId = String(
    (patch && (patch.upload_id || patch.uploadId)) ||
      prev.upload_id ||
      infLastUploadId ||
      $("infRemoteUploadId")?.value ||
      ""
  ).trim();
  const data = {
    ...prev,
    ...(patch && typeof patch === "object" ? patch : {}),
    job_id: jobId,
    upload_id: uploadId,
    upload_source:
      (patch && patch.upload_source) || prev.upload_source || infUploadSource || "unknown",
    updated_at_ms: Date.now(),
  };
  try {
    localStorage.setItem(CS_INF_LAST_RENDER_SESSION_KEY, JSON.stringify(data));
  } catch (_) {}
}

function clearInfiniteTalkRenderSession() {
  try {
    localStorage.removeItem(CS_INF_LAST_RENDER_SESSION_KEY);
  } catch (_) {}
}

function _setInputValueIfPresent(id, v) {
  const el = $(id);
  if (!el) return;
  el.value = v == null ? "" : String(v);
}

function _setCheckboxValueIfPresent(id, v) {
  const el = $(id);
  if (!el || typeof v !== "boolean") return;
  el.checked = !!v;
}

function _extractInfiniteTalkPresetConfig(raw) {
  if (!raw || typeof raw !== "object") return null;
  if (raw.kind === "infinitetalk_runtime" && raw.values && typeof raw.values === "object") {
    return raw.values;
  }
  if (raw.infinitetalk && typeof raw.infinitetalk === "object") {
    return raw.infinitetalk;
  }
  return raw;
}

function applyInfiniteTalkPresetValues(values) {
  if (!values || typeof values !== "object") return false;

  if (Object.prototype.hasOwnProperty.call(values, "mode")) _setInputValueIfPresent("infMode", values.mode);
  if (Object.prototype.hasOwnProperty.call(values, "size")) _setInputValueIfPresent("infSize", values.size);
  if (Object.prototype.hasOwnProperty.call(values, "sample_steps")) _setInputValueIfPresent("infSampleSteps", values.sample_steps);
  if (Object.prototype.hasOwnProperty.call(values, "frame_num")) _setInputValueIfPresent("infFrameNum", values.frame_num);
  if (Object.prototype.hasOwnProperty.call(values, "max_frame_num")) _setInputValueIfPresent("infMaxFrames", values.max_frame_num);
  if (Object.prototype.hasOwnProperty.call(values, "motion_frame")) _setInputValueIfPresent("infMotionFrame", values.motion_frame);
  if (Object.prototype.hasOwnProperty.call(values, "num_persistent_param_in_dit")) _setInputValueIfPresent("infNumPersistent", values.num_persistent_param_in_dit);
  if (Object.prototype.hasOwnProperty.call(values, "prompt")) _setInputValueIfPresent("infPrompt", values.prompt);

  if (Object.prototype.hasOwnProperty.call(values, "sample_shift")) _setInputValueIfPresent("infSampleShift", values.sample_shift);
  if (Object.prototype.hasOwnProperty.call(values, "sample_text_guide_scale")) _setInputValueIfPresent("infTextGuide", values.sample_text_guide_scale);
  if (Object.prototype.hasOwnProperty.call(values, "sample_audio_guide_scale")) _setInputValueIfPresent("infAudioGuide", values.sample_audio_guide_scale);
  if (Object.prototype.hasOwnProperty.call(values, "base_seed")) _setInputValueIfPresent("infBaseSeed", values.base_seed);
  if (Object.prototype.hasOwnProperty.call(values, "teacache_thresh")) _setInputValueIfPresent("infTeacacheThresh", values.teacache_thresh);
  if (Object.prototype.hasOwnProperty.call(values, "apg_momentum")) _setInputValueIfPresent("infApgMomentum", values.apg_momentum);
  if (Object.prototype.hasOwnProperty.call(values, "apg_norm_threshold")) _setInputValueIfPresent("infApgNormThreshold", values.apg_norm_threshold);
  if (Object.prototype.hasOwnProperty.call(values, "color_correction_strength")) _setInputValueIfPresent("infColorCorrection", values.color_correction_strength);
  if (Object.prototype.hasOwnProperty.call(values, "quant")) _setInputValueIfPresent("infQuant", values.quant);
  if (Object.prototype.hasOwnProperty.call(values, "quant_dir")) _setInputValueIfPresent("infQuantDir", values.quant_dir);
  if (Object.prototype.hasOwnProperty.call(values, "lora_dir")) _setInputValueIfPresent("infLoraDir", values.lora_dir);
  if (Object.prototype.hasOwnProperty.call(values, "lora_scale")) _setInputValueIfPresent("infLoraScale", values.lora_scale);

  if (Object.prototype.hasOwnProperty.call(values, "offload_model")) _setCheckboxValueIfPresent("infOffloadModel", values.offload_model);
  if (Object.prototype.hasOwnProperty.call(values, "use_teacache")) _setCheckboxValueIfPresent("infUseTeacache", values.use_teacache);
  if (Object.prototype.hasOwnProperty.call(values, "use_apg")) _setCheckboxValueIfPresent("infUseApg", values.use_apg);
  if (Object.prototype.hasOwnProperty.call(values, "scene_seg")) _setCheckboxValueIfPresent("infSceneSeg", values.scene_seg);
  return true;
}

async function refreshInfiniteTalkPresets() {
  const sel = $("infPresetSelect");
  if (!sel) return;
  try {
    const data = await api("/api/presets");
    const presets = Array.isArray(data && data.presets) ? data.presets : [];
    const names = [];
    for (const p of presets) {
      const name = p && p.name ? String(p.name) : "";
      if (!name) continue;
      if (!/^infinitetalk[-_]/i.test(name)) continue;
      names.push(name);
    }
    names.sort((a, b) => a.localeCompare(b, "zh-CN"));
    infPresetCatalog = names;
    infPresetMeta = {};
    // 读取每个预设标题，供下拉展示中文名（文件名仍保持兼容的英文/下划线）。
    const rows = await Promise.all(
      names.map(async (name) => {
        try {
          const raw = await api("/api/preset/" + encodeURIComponent(name));
          const title =
            raw && typeof raw === "object" && typeof raw.title === "string"
              ? raw.title.trim()
              : "";
          return { name, title };
        } catch (_) {
          return { name, title: "" };
        }
      })
    );
    rows.forEach((r) => {
      infPresetMeta[r.name] = { title: r.title || "" };
    });
    const prev = String(sel.value || "").trim();
    sel.innerHTML = '<option value="">（选择预设）</option>';
    names.forEach((name) => {
      const op = document.createElement("option");
      op.value = name;
      const title = infPresetMeta[name] && infPresetMeta[name].title ? infPresetMeta[name].title : "";
      op.textContent = title ? `${title}（${name}）` : name;
      sel.appendChild(op);
    });
    if (prev && names.includes(prev)) sel.value = prev;
  } catch (_) {
    // 预设加载失败不影响主流程
  }
}

async function applyInfiniteTalkPresetByName(name) {
  const presetName = String(name || "").trim();
  if (!presetName) {
    alert("请先选择一个预设");
    return;
  }
  if (infPresetCatalog.length && !infPresetCatalog.includes(presetName)) {
    alert("当前预设列表中未找到：" + presetName);
    return;
  }
  const data = await api("/api/preset/" + encodeURIComponent(presetName));
  const values = _extractInfiniteTalkPresetConfig(data);
  if (!values || typeof values !== "object") {
    throw new Error("预设格式无效：缺少可应用的参数对象");
  }
  applyInfiniteTalkPresetValues(values);
  syncInfiniteTalkRunEnabled();
  setInfiniteTalkStatus("已导入参数预设：" + presetName, "success");
}

function infInfiniteTalkFlowActivated() {
  const st = _normalizeEcsPowerStatusText(infEcsPowerStatus);
  const powerReady = st === "Running";
  const pickedUploadId = String(infLastUploadId || "").trim();
  const typedUploadId = String($("infRemoteUploadId")?.value || "").trim();
  const hasUploadSource = !!(pickedUploadId || typedUploadId);
  return !!(infEcsConnected && powerReady && hasUploadSource);
}

function syncInfiniteTalkDownloadUi() {
  const btn = $("btnInfiniteTalkDownload");
  if (!btn) return;

  const activated = infInfiniteTalkFlowActivated();
  const jobId = infLastRenderJobId ? String(infLastRenderJobId).trim() : "";
  if (!activated) {
    // 与「开始渲染」一致：流程未激活时保持可见，但使用同一套 inactive 灰化样式（无 title / 无弹窗）。
    btn.hidden = false;
    btn.classList.remove("inf-run--blocked");
    btn.classList.add("inf-act--inactive");
    btn.removeAttribute("title");
    btn.disabled = true;
    return;
  }

  if (!jobId) {
    btn.hidden = true;
    btn.classList.remove("inf-run--blocked", "inf-act--inactive");
    btn.removeAttribute("title");
    btn.disabled = true;
    return;
  }

  btn.hidden = false;
  btn.classList.remove("inf-act--inactive");
  // 未就绪：可见但不可点（无 title / 无弹窗），避免用户误以为“坏了”。
  btn.disabled = !!infDownloadBusy || !infLastResultJobId || String(infLastResultJobId) !== jobId;
  const blocked =
    !infDownloadBusy && (!infLastResultJobId || String(infLastResultJobId) !== jobId);
  btn.classList.toggle("inf-run--blocked", !!blocked);
  btn.removeAttribute("title");
}

function syncInfiniteTalkRunEnabled() {
  /* ECS InfiniteTalk 面板已自界面移除；保留空函数以兼容既有调用。 */
}

/**
 * 写入右侧渲染日志框。轮询若每帧强制 scrollTop=scrollHeight，用户无法向上翻看；
 * 仅在当前已贴底（或内容未溢出）时自动滚到最新，否则按滚动比例恢复位置。
 */
function setRenderLogContent(box, text) {
  if (!box) return;
  const prevH = box.scrollHeight;
  const prevTop = box.scrollTop;
  const prevClient = box.clientHeight;
  const maxPrev = Math.max(0, prevH - prevClient);
  const atBottom = maxPrev <= 0 || prevH - prevTop - prevClient < 8;
  const ratio = maxPrev > 0 ? prevTop / maxPrev : 0;

  box.textContent = text;

  requestAnimationFrame(() => {
    const maxNew = Math.max(0, box.scrollHeight - box.clientHeight);
    if (maxNew <= 0) return;
    if (atBottom) {
      box.scrollTop = box.scrollHeight;
    } else {
      box.scrollTop = Math.min(maxNew, ratio * maxNew);
    }
  });
}

function stopRenderPoll() {
  if (renderPollTimer) {
    clearInterval(renderPollTimer);
    renderPollTimer = null;
  }
}

function syncRenderCancelVisibility() {
  const cancelBtn = $("btnRenderCancel");
  if (!cancelBtn) return;
  const row = $("renderStatusRow");
  const rowBusy = row && row.classList.contains("is-busy");
  const show = !!rowBusy && !!renderActiveJobId;
  cancelBtn.hidden = !show;
  cancelBtn.disabled = !show;
}

function setRenderUiBusy(busy) {
  const ids = ["btnRenderTemplate", "btnStripContinueRenderFull"];
  for (const id of ids) {
    const b = $(id);
    if (b) b.disabled = !!busy;
  }
  if (!busy) {
    renderActiveJobId = null;
  }
  const row = $("renderStatusRow");
  const sp = $("renderSpinner");
  const box = $("renderLogBox");
  if (row) {
    row.classList.toggle("is-busy", !!busy);
    row.setAttribute("aria-busy", busy ? "true" : "false");
  }
  if (sp) sp.hidden = !busy;
  if (box) box.classList.toggle("render-log--busy", !!busy);
  syncRenderCancelVisibility();
  syncInfiniteTalkRunEnabled();
}

async function pollRenderJob(jobId, opts = {}) {
  const box = $("renderLogBox");
  const st = $("renderStatus");
  let pollBusy = false;
  let lastLogLen = -1;
  let lastLogTail = "";
  let netFailStreak = 0;
  const onDone = typeof opts.onDone === "function" ? opts.onDone : null;
  const tick = async () => {
    if (pollBusy) return;
    pollBusy = true;
    try {
      const j = await api("/api/jobs/" + encodeURIComponent(jobId));
      netFailStreak = 0;
      const lines = Array.isArray(j.log) ? j.log : [];
      const tail = lines.length > 0 ? String(lines[lines.length - 1] || "") : "";
      const terminal =
        j.status === "done" || j.status === "error" || j.status === "cancelled";
      if (box) {
        box.hidden = false;
        if (lines.length !== lastLogLen || tail !== lastLogTail || terminal) {
          let logText = lines.join("\n");
          if (terminal) {
            const code = j.exit_code != null ? j.exit_code : "?";
            logText += "\n---\n退出码: " + code;
          }
          setRenderLogContent(box, logText);
          lastLogLen = lines.length;
          lastLogTail = tail;
        }
      }
      if (!terminal && st) {
        const elapsed =
          j && Number.isFinite(Number(j.elapsed_sec)) ? Number(j.elapsed_sec) : null;
        const updatedAt =
          j && Number.isFinite(Number(j.updated_at)) ? Number(j.updated_at) : null;
        const quietSec =
          updatedAt == null ? null : Math.max(0, Math.floor(Date.now() / 1000 - updatedAt));
        const isAudioJob = j && j.kind === "audio_render";
        const runningLabel = isAudioJob ? "语音生成与拼接中" : "渲染进行中";
        const base =
          elapsed == null
            ? `${runningLabel}…`
            : `${runningLabel}…（已 ${Math.floor(elapsed)}s）`;
        st.textContent =
          quietSec != null && quietSec >= 12
            ? `${base}，最近日志 ${quietSec}s 前`
            : base;
      }
      if (terminal) {
        stopRenderPoll();
        setRenderUiBusy(false);
        if (st) {
          if (j.status === "cancelled") {
            st.textContent = "已终止任务";
          } else if (j.status === "done" && j.exit_code === 0) {
            st.textContent =
              j.kind === "audio_render"
                ? j.result_ready
                  ? "语音已生成、拼接并保存，可直接试听"
                  : "语音任务完成（拼接文件待就绪）"
                : j.result_ready
                  ? "任务完成"
                  : "任务完成（结果文件待就绪）";
          } else {
            const ec = j.exit_code != null ? j.exit_code : "?";
            const kind = j.kind === "infinitetalk" ? "InfiniteTalk" : "任务";
            st.textContent = `${kind}已结束（状态 ${j.status}，退出码 ${ec}，详见日志）`;
          }
        }
        if (j.status === "done" && j.exit_code === 0) {
          if (
            j.result_media_kind === "audio" &&
            j.result_rel &&
            String(j.result_rel).trim()
          ) {
            const inp = $("previewPath");
            if (inp) inp.value = String(j.result_rel).trim();
            await setPlayerSrc(String(j.result_rel).trim(), true);
          } else {
            await syncPreviewFromCfg(true);
          }
        }
        if (onDone) {
          try {
            onDone(j);
          } catch (_) {
            /* ignore callback errors */
          }
        }
      }
    } catch (e) {
      if (isTransientFetchFailure(e)) {
        netFailStreak += 1;
        if (st) {
          st.textContent =
            "与服务器通信中断，自动重试中…（第 " + netFailStreak + " 次，轮询未停止）";
        }
        if (box && (netFailStreak === 1 || netFailStreak % 8 === 0)) {
          const hint =
            netFailStreak === 1
              ? "\n（本地服务重启或网络波动时会出现 Failed to fetch；已启用请求内重连 + 轮询持续重试。）"
              : "";
          setRenderLogContent(
            box,
            (box.textContent || "") +
              "\n---\n[通信中断] " +
              (e && e.message ? e.message : e) +
              hint
          );
        }
        return;
      }
      stopRenderPoll();
      setRenderUiBusy(false);
      if (st) st.textContent = "轮询失败";
      if (box) {
        box.hidden = false;
        setRenderLogContent(
          box,
          (box.textContent || "") + "\n" + (e && e.message ? e.message : e)
        );
      }
    } finally {
      pollBusy = false;
    }
  };
  await tick();
  renderPollTimer = setInterval(tick, 800);
}

function handleInfiniteTalkRenderDone(jobId, autoShutdownAfterDone, j) {
  const ok = j && j.status === "done" && j.exit_code === 0;
  persistInfiniteTalkRenderSession({
    job_id: jobId,
    status: j && j.status ? String(j.status) : "unknown",
    exit_code: j && j.exit_code != null ? j.exit_code : null,
    result_ready: !!(j && j.result_ready),
  });
  if (!ok) {
    if (j && j.status === "cancelled") {
      setInfiniteTalkStatus("渲染已终止，可查看日志", "warn");
    } else {
      setInfiniteTalkStatus("渲染失败，请查看日志", "error");
    }
    setInfiniteTalkDownloadButton(jobId);
    if (autoShutdownAfterDone && j && Number(j.exit_code) !== 0) {
      void _stopInfiniteTalkEcsPowerDirect("渲染失败，执行节省停机…");
    }
    return;
  }
  const ready = !!(j && j.result_ready);
  if (ready) {
    infLastResultJobId = jobId;
    setInfiniteTalkPreview(jobId);
    setInfiniteTalkDownloadButton(jobId);
    setInfiniteTalkStatus("渲染完成，可直接下载", "success");
    if (autoShutdownAfterDone) {
      void _stopInfiniteTalkEcsPowerDirect("渲染完成，执行节省停机…");
    }
  } else {
    setInfiniteTalkStatus("任务完成，但结果文件未就绪", "warn");
    setInfiniteTalkDownloadButton(jobId);
  }
}

async function restoreInfiniteTalkRenderSessionIfAny() {
  const saved = readInfiniteTalkRenderSession();
  const jobId = String((saved && saved.job_id) || "").trim();
  if (!jobId) return;
  try {
    const j = await api("/api/jobs/" + encodeURIComponent(jobId));
    if (!j || j.kind !== "infinitetalk") {
      clearInfiniteTalkRenderSession();
      return;
    }
    const uploadId = String(saved.upload_id || jobId).trim();
    if (uploadId) {
      infLastUploadId = uploadId;
      const inp = $("infRemoteUploadId");
      if (inp && !String(inp.value || "").trim()) inp.value = uploadId;
      infUploadSource = saved.upload_source || "reused";
    }
    infLastRenderJobId = jobId;
    if (j.status === "done" && j.exit_code === 0 && j.result_ready) {
      infLastResultJobId = jobId;
      setInfiniteTalkPreview(jobId);
    } else {
      infLastResultJobId = null;
    }
    setInfiniteTalkDownloadButton(jobId);
    if (uploadId) {
      setInfiniteTalkUploadStatus("已恢复上次 InfiniteTalk 任务：upload_id=" + uploadId, "success");
      setInfiniteTalkUploadDetails({
        upload_id: uploadId,
        restored_render_job_id: jobId,
        remote_only: true,
      });
    }
    const box = $("renderLogBox");
    if (box) {
      const lines = Array.isArray(j.log) ? j.log : [];
      let logText = lines.length ? lines.join("\n") : "已恢复上次 InfiniteTalk 任务：" + jobId;
      if (j.status === "done" || j.status === "error" || j.status === "cancelled") {
        logText += "\n---\n退出码: " + (j.exit_code != null ? j.exit_code : "?");
      }
      box.hidden = false;
      setRenderLogContent(box, logText);
    }
    const terminal = j.status === "done" || j.status === "error" || j.status === "cancelled";
    if (!terminal) {
      renderActiveJobId = jobId;
      setRenderUiBusy(true);
      const st = $("renderStatus");
      if (st) st.textContent = "已恢复上次 InfiniteTalk 渲染，继续轮询…";
      await pollRenderJob(jobId, {
        onDone: (doneJob) => handleInfiniteTalkRenderDone(jobId, false, doneJob),
      });
    } else {
      setRenderUiBusy(false);
      const st = $("renderStatus");
      if (st) {
        if (j.status === "done" && j.exit_code === 0) {
          st.textContent = j.result_ready ? "已恢复上次任务：渲染完成" : "已恢复上次任务：完成但结果文件待就绪";
        } else if (j.status === "cancelled") {
          st.textContent = "已恢复上次任务：已终止";
        } else {
          st.textContent = "已恢复上次任务：渲染失败（详见日志）";
        }
      }
      handleInfiniteTalkRenderDone(jobId, false, j);
    }
    persistInfiniteTalkRenderSession({
      job_id: jobId,
      upload_id: uploadId,
      status: j.status || "unknown",
      exit_code: j.exit_code != null ? j.exit_code : null,
      result_ready: !!j.result_ready,
    });
  } catch (e) {
    clearInfiniteTalkRenderSession();
  }
}

async function requestCancelRender() {
  const id = renderActiveJobId;
  if (!id) return;
  if (
    !(await showSiteConfirm(
      "确定终止当前后台任务吗？将向子进程发送 SIGTERM；未完成的音频或视频不会落盘。",
      { title: "终止任务", okText: "终止任务", danger: true }
    ))
  ) {
    return;
  }
  try {
    await api("/api/jobs/" + encodeURIComponent(id) + "/cancel", {
      method: "POST",
      body: "{}",
    });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  stopRenderPoll();
  setRenderUiBusy(false);
  const st = $("renderStatus");
  const box = $("renderLogBox");
  if (st) st.textContent = "已终止任务";
  try {
    const j = await api("/api/jobs/" + encodeURIComponent(id));
    if (box && Array.isArray(j.log)) {
      let logText = j.log.join("\n");
      logText += "\n---\n退出码: " + (j.exit_code != null ? j.exit_code : "?");
      setRenderLogContent(box, logText);
    }
    if (j && j.kind === "infinitetalk") {
      infLastRenderJobId = id;
      persistInfiniteTalkRenderSession({
        job_id: id,
        status: j.status || "cancelled",
        exit_code: j.exit_code != null ? j.exit_code : null,
        result_ready: !!j.result_ready,
      });
      setInfiniteTalkDownloadButton(id);
    }
  } catch (_) {
    /* ignore */
  }
}

/** 删除所有分镜上的 render_continue，使全镜参与管线（不再跳过任一分镜）。 */
function stripRenderContinueFromAllScenes() {
  if (!cfg || !Array.isArray(cfg.scenes)) return;
  for (const sc of cfg.scenes) {
    if (sc && typeof sc === "object") delete sc.render_continue;
  }
}

/** 去掉「当前选中分镜及之前」各镜上的 render_continue（含本镜）；索引为 0..selectedSceneIdx。 */
function stripRenderContinueThroughSelectedSceneInclusive() {
  if (!cfg || !Array.isArray(cfg.scenes)) return;
  const end = Math.max(0, Math.min(selectedSceneIdx, cfg.scenes.length - 1));
  for (let i = 0; i <= end; i++) {
    const sc = cfg.scenes[i];
    if (sc && typeof sc === "object") delete sc.render_continue;
  }
}

/** 内存 cfg 是否为单镜试跑：任一分镜带 `render_continue: true`（与磁盘一致，以当前 cfg 为准）。 */
function cfgUsesSoloSceneRenderContinue() {
  if (!cfg || !Array.isArray(cfg.scenes)) return false;
  return cfg.scenes.some(
    (sc) => sc && typeof sc === "object" && sc.render_continue === true
  );
}

function isSoloSceneRenderEnabled() {
  const el = $("soloSceneRenderToggle");
  return !!(el && el.checked);
}

function isRenderThroughCurrentSceneEnabled() {
  const el = $("renderThroughCurrentSceneToggle");
  return !!(el && el.checked);
}

function syncRenderContinueByToggle() {
  if (!cfg || !Array.isArray(cfg.scenes)) return;
  if (isRenderThroughCurrentSceneEnabled()) {
    stripRenderContinueThroughSelectedSceneInclusive();
    if (isSoloSceneRenderEnabled()) {
      const n = cfg.scenes.length;
      const after = Math.max(
        -1,
        Math.min(selectedSceneIdx, cfg.scenes.length - 1)
      );
      for (let i = after + 1; i < n; i++) {
        const sc = cfg.scenes[i];
        if (sc && typeof sc === "object") sc.render_continue = true;
      }
    }
    return;
  }
  if (isSoloSceneRenderEnabled()) {
    applyRenderContinueForSelection();
  } else {
    stripRenderContinueFromAllScenes();
  }
}

function initSoloSceneRenderToggleFromStorage() {
  const el = $("soloSceneRenderToggle");
  if (!el) return;
  let enabled = false;
  try {
    enabled = localStorage.getItem(CS_SOLO_SCENE_RENDER_TOGGLE_KEY) === "1";
  } catch (_) {}
  el.checked = enabled;
}

function initRenderThroughCurrentSceneToggleFromStorage() {
  const el = $("renderThroughCurrentSceneToggle");
  if (!el) return;
  let enabled = false;
  try {
    enabled = localStorage.getItem(CS_RENDER_THROUGH_CURRENT_SCENE_KEY) === "1";
  } catch (_) {}
  el.checked = enabled;
}

/** 提交当前磁盘模版的远程语音生成与拼接任务（不弹确认）。 */
async function executeFullPipelineRender(opts = {}) {
  stopRenderPoll();
  renderActiveJobId = null;
  syncRenderCancelVisibility();
  const box = $("renderLogBox");
  const st = $("renderStatus");
  if (box) {
    box.hidden = false;
    setRenderLogContent(box, "启动远程语音生成…");
  }
  if (st) st.textContent = "提交语音任务…";
  setRenderUiBusy(true);
  try {
    const body = { template: currentPath, mode: "audio" };
    const dbg = opts.studioDebugSceneIndex;
    if (dbg != null && Number.isInteger(dbg) && dbg >= 0) {
      body.studio_debug_scene_index = dbg;
    }
    const vsel = $("cfgMinimaxVoiceSelect");
    const ltDbg = $("cfgLocalTtsDebug");
    const localTts =
      (ltDbg && ltDbg.checked) || !!(cfg && cfg.local_tts_debug);
    const picked =
      vsel && vsel.value && String(vsel.value).trim()
        ? String(vsel.value).trim()
        : "";
    if (picked && !localTts) body.voice_id = picked;
    const res = await api("/api/render", {
      method: "POST",
      body: JSON.stringify(body),
    });
    const jobId = res && res.job_id ? res.job_id : null;
    if (!jobId) throw new Error("未返回 job_id");
    renderActiveJobId = jobId;
    syncRenderCancelVisibility();
    if (st) st.textContent = "远程语音生成与拼接中…";
    await pollRenderJob(jobId);
  } catch (e) {
    stopRenderPoll();
    setRenderUiBusy(false);
    if (st) st.textContent = "无法启动语音生成";
    if (box) {
      box.hidden = false;
      setRenderLogContent(box, e && e.message ? e.message : String(e));
    }
  }
}

async function runRenderTemplate() {
  if (!currentPath || !String(currentPath).trim()) {
    alert("请先加载模版");
    return;
  }
  if (!cfg || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    alert("请先加载含分镜的模版");
    return;
  }
  const pathLabel = String(currentPath).trim();
  const i = Math.max(0, Math.min(selectedSceneIdx, cfg.scenes.length - 1));
  const n = i + 1;
  const thru = isRenderThroughCurrentSceneEnabled();
  const soloCb = isSoloSceneRenderEnabled();
  const solo = cfgUsesSoloSceneRenderContinue();
  const msg =
    solo && thru && soloCb
      ? `将**先静默保存**当前编辑并同步 \`render_continue\`：远程生成第 1～${n} 镜语音、跳过其后分镜，最后拼接并落盘，不渲染视频。\n\n模版：${pathLabel}\n\n确定继续？`
      : solo
        ? `将**先静默保存**当前编辑（第 ${n} 镜）并同步 \`render_continue\`，仅远程生成该镜语音，完成后落盘，不渲染视频。\n\n模版：${pathLabel}\n\n确定继续？`
        : `将**先静默保存**当前分镜（第 ${n} 镜）的编辑。当前模版**未启用**单镜跳过，将远程生成全部分镜语音，按顺序拼接并落盘，不渲染视频。\n\n模版：${pathLabel}\n\n确定继续？`;
  if (!(await showSiteConfirm(msg, { title: "确认生成语音" }))) return;
  try {
    if (solo) {
      await persistTemplate({ silent: true });
    } else {
      stripRenderContinueFromAllScenes();
      await persistTemplate({
        silent: true,
        applyRenderContinueSelection: false,
      });
    }
  } catch (e) {
    alert(e.message || e);
    return;
  }
  await executeFullPipelineRender(
    solo ? { studioDebugSceneIndex: i } : {}
  );
}

/** 提交将 _studio_debug 下各镜调试成片按序拼接至根级 output_name 的后台任务（不弹确认）。 */
async function executeStudioConcatJob() {
  stopRenderPoll();
  renderActiveJobId = null;
  syncRenderCancelVisibility();
  const box = $("renderLogBox");
  const st = $("renderStatus");
  if (box) {
    box.hidden = false;
    setRenderLogContent(box, "启动拼接…");
  }
  if (st) st.textContent = "提交拼接任务…";
  setRenderUiBusy(true);
  try {
    const res = await api("/api/studio-concat", {
      method: "POST",
      body: JSON.stringify({ template: currentPath }),
    });
    const jobId = res && res.job_id ? res.job_id : null;
    if (!jobId) throw new Error("未返回 job_id");
    renderActiveJobId = jobId;
    syncRenderCancelVisibility();
    if (st) st.textContent = "拼接进行中…";
    await pollRenderJob(jobId);
  } catch (e) {
    stopRenderPoll();
    setRenderUiBusy(false);
    if (st) st.textContent = "无法启动拼接";
    if (box) {
      box.hidden = false;
      setRenderLogContent(box, e && e.message ? e.message : String(e));
    }
  }
}

/**
 * 将 output 下与模版 output_name 同目录的 _studio_debug/scene_NNN.mp4 无损拼接为根级 output_name（覆盖主成片）。
 * 按磁盘模版解析路径；不修改 render_continue、不写回模版。
 */
async function runStudioConcatFullVideo() {
  if (!currentPath || !String(currentPath).trim() || !cfg) {
    alert("请先加载模版");
    return;
  }
  if (!Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    alert("请先加载含分镜的模版");
    return;
  }
  const pathLabel = String(currentPath).trim();
  const n = cfg.scenes.length;
  const lastTag = String(n).padStart(3, "0");
  const msg =
    "将把与当前模版 output_name 同目录下 _studio_debug 中的 scene_001.mp4～scene_" +
    lastTag +
    ".mp4 按顺序无损拼接（ffmpeg -c copy）为根级成片，并覆盖已有主成片。\n\n" +
    "须齐全共 " +
    n +
    " 条调试成片，与模版分镜数一致。成片路径以磁盘上已保存的模版为准（未点「应用分镜并编辑」的左侧修改不参与）。\n\n模版：" +
    pathLabel +
    "\n\n确定继续？";
  if (!(await showSiteConfirm(msg, { title: "确认全镜拼接" }))) return;
  await executeStudioConcatJob();
}

function setInfiniteTalkStatus(msg, type = "pending") {
  const el = $("infStatusHint");
  if (!el) return;
  const text = String(msg || "").trim();
  el.classList.remove(
    "inf-status--pending",
    "inf-status--success",
    "inf-status--warn",
    "inf-status--error"
  );
  if (!text) {
    el.textContent = "";
    el.hidden = true;
    return;
  }
  el.textContent = text;
  el.hidden = false;
  const map = new Set(["pending", "success", "warn", "error"]);
  const finalType = map.has(type) ? type : "pending";
  el.classList.add("inf-status--" + finalType);
}

function setInfiniteTalkUploadStatus(msg, type = "pending") {
  const el = $("infUploadStatus");
  if (!el) return;
  el.classList.remove(
    "inf-upload-status--pending",
    "inf-upload-status--success",
    "inf-upload-status--error"
  );
  const text = String(msg || "").trim();
  if (!text) {
    el.textContent = "";
    el.hidden = true;
    return;
  }
  el.textContent = text;
  el.hidden = false;
  const finalType = type === "success" || type === "error" ? type : "pending";
  el.classList.add("inf-upload-status--" + finalType);
}

function setInfiniteTalkUploadDetails(detailObj) {
  const box = $("infUploadDetails");
  if (!box) return;
  if (!detailObj) {
    box.textContent = "";
    box.hidden = true;
    return;
  }
  box.textContent = JSON.stringify(detailObj, null, 2);
  box.hidden = false;
}

function setInfiniteTalkProcCheckBusy(busy) {
  infProcCheckBusy = !!busy;
  const btn = $("btnInfiniteTalkProcCheck");
  if (!btn) return;
  btn.classList.toggle("inf-btn-loading", !!busy);
  setButtonIconContent(btn, UI_ICONS.load, busy ? "检查中…" : "检查远程进程");
}

function setInfiniteTalkProcDetails(detailObj) {
  const box = $("infProcDetails");
  if (!box) return;
  if (!detailObj) {
    box.textContent = "";
    box.hidden = true;
    return;
  }
  box.textContent = JSON.stringify(detailObj, null, 2);
  box.hidden = false;
}

function summarizeRemoteProcessCheck(data) {
  if (!data || typeof data !== "object") return "远程进程检查结果无效";
  const procs = Array.isArray(data.processes) ? data.processes : [];
  const gpuApps = Array.isArray(data.gpu_processes) ? data.gpu_processes : [];
  const cpuCountRaw = Number(data.running_count);
  const cpuCount =
    Number.isFinite(cpuCountRaw) && cpuCountRaw >= 0
      ? Math.floor(cpuCountRaw)
      : procs.length;
  const gpuCount = gpuApps.length;
  const gpus = Array.isArray(data.gpu_overview) ? data.gpu_overview : [];
  const gpuMsg =
    gpus.length > 0
      ? gpus
          .map((g, idx) => {
            const used = Number.isFinite(Number(g.memory_used_mib)) ? Number(g.memory_used_mib) : null;
            const total = Number.isFinite(Number(g.memory_total_mib)) ? Number(g.memory_total_mib) : null;
            const util = Number.isFinite(Number(g.utilization_gpu_pct))
              ? Number(g.utilization_gpu_pct)
              : null;
            return (
              "GPU" +
              idx +
              " " +
              (g.name || "unknown") +
              " " +
              (used == null || total == null ? "" : used + "/" + total + "MiB") +
              (util == null ? "" : " util=" + util + "%")
            ).trim();
          })
          .join("；")
      : "未获取到 GPU 概览";
  if (gpuCount === 0 && cpuCount === 0) {
    return "未发现 InfiniteTalk 相关运行进程（GPU计算进程 0，相关CPU进程 0；" + gpuMsg + "）";
  }
  const gpuTops = gpuApps
    .slice(0, 3)
    .map((p) => {
      const mem = Number.isFinite(Number(p.used_gpu_memory_mib))
        ? Number(p.used_gpu_memory_mib) + "MiB"
        : "显存未知";
      return "PID " + p.pid + "（" + mem + "）";
    })
    .join("，");
  const cpuTops = procs
    .slice(0, 3)
    .map((p) => {
      const sec = Number.isFinite(Number(p.elapsed_sec)) ? Number(p.elapsed_sec) : 0;
      return "PID " + p.pid + "（已运行 " + sec + "s）";
    })
    .join("，");
  const detailParts = [];
  if (gpuCount > 0) detailParts.push("GPU: " + gpuTops);
  if (cpuCount > 0) detailParts.push("CPU: " + cpuTops);
  const detail = detailParts.length ? "；" + detailParts.join("；") : "";
  return (
    "检测到 GPU计算进程 " +
    gpuCount +
    " 个，相关CPU进程 " +
    cpuCount +
    " 个" +
    detail +
    "（" +
    gpuMsg +
    "）"
  );
}

async function checkInfiniteTalkRemoteProcesses(opts = {}) {
  const silent = !!opts.silent;
  if (!silent) setInfiniteTalkStatus("检查 ECS 远程进程中…", "pending");
  setInfiniteTalkProcCheckBusy(true);
  try {
    const data = await api("/api/infinitetalk/remote-processes");
    setInfiniteTalkProcDetails(data);
    if (!silent) {
      const gpuCount = Array.isArray(data && data.gpu_processes) ? data.gpu_processes.length : 0;
      const cpuCount = Number.isFinite(Number(data && data.running_count))
        ? Number(data.running_count)
        : Array.isArray(data && data.processes)
          ? data.processes.length
          : 0;
      const type = gpuCount > 0 || cpuCount > 0 ? "warn" : "success";
      setInfiniteTalkStatus(summarizeRemoteProcessCheck(data), type);
    }
    return data;
  } catch (e) {
    if (!silent) {
      setInfiniteTalkStatus(
        "远程进程检查失败：" + (e && e.message ? e.message : String(e)),
        "error"
      );
    }
    throw e;
  } finally {
    setInfiniteTalkProcCheckBusy(false);
  }
}

function setInfiniteTalkUploadBusy(busy) {
  infUploadBusy = !!busy;
  const btn = $("btnInfiniteTalkUploadOnly");
  if (btn) {
    btn.classList.toggle("inf-btn-loading", !!busy);
    setButtonIconContent(btn, UI_ICONS.upload, busy ? "上传中…" : "上传到 ECS");
  }
  syncInfiniteTalkRunEnabled();
}

function setInfiniteTalkDeleteBusy(busy) {
  infDeleteBusy = !!busy;
  const btn = $("btnInfiniteTalkDeleteUpload");
  if (btn) {
    btn.classList.toggle("inf-btn-loading", !!busy);
    setButtonIconContent(btn, UI_ICONS.trash, busy ? "删除中…" : "删除已上传素材");
  }
  syncInfiniteTalkRunEnabled();
}

function setInfiniteTalkDownloadBusy(busy) {
  infDownloadBusy = !!busy;
  const btn = $("btnInfiniteTalkDownload");
  if (btn) {
    btn.classList.toggle("inf-btn-loading", !!busy);
    setButtonIconContent(btn, UI_ICONS.load, busy ? "下载中…" : "下载 InfiniteTalk 成片");
  }
  syncInfiniteTalkDownloadUi();
}

function _parseFilenameFromContentDisposition(cd) {
  const raw = String(cd || "").trim();
  if (!raw) return "";
  const mStar = /filename\*\s*=\s*([^']*)''([^;]+)/i.exec(raw);
  if (mStar && mStar[2]) {
    try {
      return decodeURIComponent(mStar[2].trim().replaceAll('"', ""));
    } catch (_) {
      return mStar[2].trim().replaceAll('"', "");
    }
  }
  const m = /filename\s*=\s*("?)([^";]+)\1/i.exec(raw);
  if (m && m[2]) return m[2].trim();
  return "";
}

function setInfiniteTalkEcsStatus(msg, type = "pending") {
  const el = $("infEcsStatus");
  if (!el) return;
  el.classList.remove(
    "inf-ecs-status--pending",
    "inf-ecs-status--success",
    "inf-ecs-status--warn",
    "inf-ecs-status--error"
  );
  const text = String(msg || "").trim();
  el.textContent = text || "未连接 ECS（当前为本机执行模式）";
  const map = new Set(["pending", "success", "warn", "error"]);
  const finalType = map.has(type) ? type : "pending";
  el.classList.add("inf-ecs-status--" + finalType);
  infEcsConnected = finalType === "success";
  applyConfigStudioButtonIcons();
  syncInfiniteTalkRunEnabled();
}

function _normalizeEcsPowerStatusText(raw) {
  const s = String(raw || "").trim();
  return s || "Unknown";
}

function _ecsPowerBannerType(status) {
  const st = _normalizeEcsPowerStatusText(status);
  if (st === "Running") return "success";
  if (st === "Stopped") return "error";
  if (st === "Starting" || st === "Stopping") return "pending";
  return "warn";
}

function setInfiniteTalkEcsPowerStatus(msg, type = "pending") {
  const el = $("infEcsPowerStatus");
  if (!el) return;
  el.classList.remove(
    "inf-ecs-status--pending",
    "inf-ecs-status--success",
    "inf-ecs-status--warn",
    "inf-ecs-status--error"
  );
  const text = String(msg || "").trim();
  el.textContent = text || "ECS 电源状态：未读取";
  const map = new Set(["pending", "success", "warn", "error"]);
  const finalType = map.has(type) ? type : "pending";
  el.classList.add("inf-ecs-status--" + finalType);
  syncInfiniteTalkRunEnabled();
}

function setInfiniteTalkEcsPowerBusy(busy) {
  infEcsPowerBusy = !!busy;
  const ids = ["btnInfiniteTalkEcsPowerRefresh", "btnInfiniteTalkEcsPowerToggle"];
  ids.forEach((id) => {
    const btn = $(id);
    if (!btn) return;
    btn.disabled = infEcsPowerBusy;
  });
}

function clearInfiniteTalkEcsPowerPoll() {
  if (!infEcsPowerPollTimer) return;
  clearTimeout(infEcsPowerPollTimer);
  infEcsPowerPollTimer = null;
}

function scheduleInfiniteTalkEcsPowerPoll() {
  clearInfiniteTalkEcsPowerPoll();
  infEcsPowerPollTimer = setTimeout(() => {
    refreshInfiniteTalkEcsPowerState({ fromPoll: true }).catch(() => {});
  }, 3000);
}

async function waitForInfiniteTalkEcsPowerStatus(targetStatus, opts = {}) {
  const target = _normalizeEcsPowerStatusText(targetStatus);
  if (!target || target === "Unknown") return false;
  const timeoutMs = Number.isFinite(Number(opts.timeoutMs)) ? Number(opts.timeoutMs) : 180000;
  const intervalMs = Number.isFinite(Number(opts.intervalMs)) ? Number(opts.intervalMs) : 3000;
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    let cur = "Unknown";
    try {
      const st = await api("/api/infinitetalk/ecs-power");
      cur = _normalizeEcsPowerStatusText(st && st.status);
      infEcsPowerStatus = cur;
      const region = st && st.region_id ? String(st.region_id) : "-";
      const iid = st && st.instance_id ? String(st.instance_id) : "-";
      const type = _ecsPowerBannerType(cur);
      setInfiniteTalkEcsPowerStatus("ECS 电源状态：" + cur + " · " + region + " · " + iid, type);
      syncInfiniteTalkEcsPowerToggle();
      if (cur === target) return true;
    } catch (_) {
      // 忽略瞬时失败，继续等待
    }
    await new Promise((r) => setTimeout(r, intervalMs));
  }
  return _normalizeEcsPowerStatusText(infEcsPowerStatus) === target;
}

function syncInfiniteTalkEcsPowerToggle() {
  const btn = $("btnInfiniteTalkEcsPowerToggle");
  if (!btn) return;
  const st = _normalizeEcsPowerStatusText(infEcsPowerStatus);
  btn.classList.remove("btn-danger");
  if (st === "Running") {
    setButtonIconContent(btn, UI_ICONS.x, "ECS 节省停机");
    btn.classList.add("btn-danger");
    btn.disabled = !!infEcsPowerBusy;
    return;
  }
  if (st === "Stopped") {
    setButtonIconContent(btn, UI_ICONS.play, "ECS 开机");
    btn.disabled = !!infEcsPowerBusy;
    return;
  }
  if (st === "Starting") {
    setButtonIconContent(btn, UI_ICONS.refresh, "启动中…");
    btn.disabled = true;
    return;
  }
  if (st === "Stopping") {
    setButtonIconContent(btn, UI_ICONS.refresh, "节省停机中…");
    btn.disabled = true;
    return;
  }
  setButtonIconContent(btn, UI_ICONS.refresh, "状态未知");
  btn.disabled = true;
}

async function refreshInfiniteTalkEcsPowerState(opts = {}) {
  const fromPoll = !!opts.fromPoll;
  try {
    const st = await api("/api/infinitetalk/ecs-power");
    const status = _normalizeEcsPowerStatusText(st && st.status);
    infEcsPowerStatus = status;
    const region = st && st.region_id ? String(st.region_id) : "-";
    const iid = st && st.instance_id ? String(st.instance_id) : "-";
    const type = _ecsPowerBannerType(status);
    setInfiniteTalkEcsPowerStatus("ECS 电源状态：" + status + " · " + region + " · " + iid, type);
    syncInfiniteTalkEcsPowerToggle();
    if (status === "Starting" || status === "Stopping") {
      scheduleInfiniteTalkEcsPowerPoll();
    } else {
      clearInfiniteTalkEcsPowerPoll();
    }
  } catch (e) {
    infEcsPowerStatus = "Unknown";
    setInfiniteTalkEcsPowerStatus(
      "读取 ECS 电源状态失败：" + (e && e.message ? e.message : e),
      "error"
    );
    syncInfiniteTalkEcsPowerToggle();
    if (fromPoll) {
      scheduleInfiniteTalkEcsPowerPoll();
    } else {
      clearInfiniteTalkEcsPowerPoll();
    }
  }
}

async function startInfiniteTalkEcsPower() {
  const yes = await showSiteConfirm("确定要执行 ECS 开机吗？", {
    title: "确认开机",
    okText: "确认开机",
    cancelText: "取消",
  });
  if (!yes) return;
  setInfiniteTalkEcsPowerBusy(true);
  setInfiniteTalkEcsPowerStatus("ECS 开机中…", "pending");
  try {
    const res = await api("/api/infinitetalk/ecs-power/start", { method: "POST", body: "{}" });
    const status = _normalizeEcsPowerStatusText(res && res.status);
    infEcsPowerStatus = status;
    setInfiniteTalkEcsPowerStatus("ECS 开机请求已发送，当前状态：" + status, "success");
    syncInfiniteTalkEcsPowerToggle();
    if (status === "Running") {
      setInfiniteTalkEcsPowerStatus("ECS 已开机（Running）", "success");
    } else {
      scheduleInfiniteTalkEcsPowerPoll();
      void waitForInfiniteTalkEcsPowerStatus("Running").then((ok) => {
        if (ok) {
          setInfiniteTalkEcsPowerStatus("ECS 已开机（Running）", "success");
        } else {
          setInfiniteTalkEcsPowerStatus("ECS 开机状态等待超时，请手动刷新", "warn");
        }
      });
    }
  } catch (e) {
    setInfiniteTalkEcsPowerStatus("ECS 开机失败：" + (e && e.message ? e.message : e), "error");
  } finally {
    setInfiniteTalkEcsPowerBusy(false);
  }
}

async function stopInfiniteTalkEcsPower() {
  const yes = await showSiteConfirm("确定要执行 ECS 节省停机吗？", {
    title: "确认节省停机",
    okText: "确认节省停机",
    cancelText: "取消",
    danger: true,
  });
  if (!yes) return;
  return _stopInfiniteTalkEcsPowerDirect("ECS 节省停机中…");
}

async function _stopInfiniteTalkEcsPowerDirect(pendingText = "ECS 节省停机中…") {
  setInfiniteTalkEcsPowerBusy(true);
  setInfiniteTalkEcsPowerStatus(pendingText, "pending");
  try {
    const res = await api(
      "/api/infinitetalk/ecs-power/stop?force=false&stopped_mode=StopCharging",
      {
      method: "POST",
      body: "{}",
      }
    );
    const status = _normalizeEcsPowerStatusText(res && res.status);
    infEcsPowerStatus = status;
    setInfiniteTalkEcsPowerStatus("ECS 节省停机请求已发送，当前状态：" + status, "success");
    syncInfiniteTalkEcsPowerToggle();
    if (status === "Stopped") {
      setInfiniteTalkEcsPowerStatus("ECS 已节省停机（Stopped）", "error");
    } else {
      scheduleInfiniteTalkEcsPowerPoll();
      void waitForInfiniteTalkEcsPowerStatus("Stopped").then((ok) => {
        if (ok) {
          setInfiniteTalkEcsPowerStatus("ECS 已节省停机（Stopped）", "error");
        } else {
          setInfiniteTalkEcsPowerStatus("ECS 节省停机状态等待超时，请手动刷新", "warn");
        }
      });
    }
  } catch (e) {
    setInfiniteTalkEcsPowerStatus("ECS 节省停机失败：" + (e && e.message ? e.message : e), "error");
  } finally {
    setInfiniteTalkEcsPowerBusy(false);
  }
}

async function toggleInfiniteTalkEcsPower() {
  const st = _normalizeEcsPowerStatusText(infEcsPowerStatus);
  if (st === "Running") return stopInfiniteTalkEcsPower();
  if (st === "Stopped") return startInfiniteTalkEcsPower();
  await refreshInfiniteTalkEcsPowerState();
}

async function refreshInfiniteTalkEcsState() {
  try {
    const st = await api("/api/infinitetalk/ecs-login");
    if (!st || !st.connected) {
      setInfiniteTalkEcsStatus("未连接 ECS（请先点击“连接 ECS”）", "warn");
      return;
    }
    setInfiniteTalkEcsStatus(
      "已连接 ECS：" + st.username + "@" + st.host + ":" + st.port + " · " + st.remote_root,
      "success"
    );
    void refreshInfiniteTalkEcsPowerState();
  } catch (e) {
    setInfiniteTalkEcsStatus("读取 ECS 状态失败：" + (e && e.message ? e.message : e), "error");
  }
}

async function connectInfiniteTalkEcs() {
  setInfiniteTalkEcsStatus("连接 ECS 中…", "pending");
  try {
    const res = await api("/api/infinitetalk/ecs-login", {
      method: "POST",
      body: "{}",
    });
    setInfiniteTalkEcsStatus(
      "连接成功：" + res.username + "@" + res.host + ":" + res.port + " · " + res.remote_root,
      "success"
    );
    void refreshInfiniteTalkEcsPowerState();
  } catch (e) {
    setInfiniteTalkEcsStatus("连接失败：" + (e && e.message ? e.message : e), "error");
  }
}

async function disconnectInfiniteTalkEcs() {
  setInfiniteTalkEcsStatus("断开 ECS 中…", "pending");
  try {
    await api("/api/infinitetalk/ecs-login", {
      method: "DELETE",
      body: "{}",
    });
    setInfiniteTalkEcsStatus("已断开 ECS（请先点击“连接 ECS”）", "warn");
    void refreshInfiniteTalkEcsPowerState();
    setInfiniteTalkStatus("", "pending");
    infLastUploadId = null;
    infUploadSource = "unknown";
    infLastRenderJobId = null;
    infLastResultJobId = null;
    setInfiniteTalkDownloadButton(null);
    const inp = $("infRemoteUploadId");
    if (inp) inp.value = "";
    syncInfiniteTalkRunEnabled();
  } catch (e) {
    setInfiniteTalkEcsStatus("断开失败：" + (e && e.message ? e.message : e), "error");
  }
}

async function toggleInfiniteTalkEcsConnection() {
  if (infEcsConnected) return disconnectInfiniteTalkEcs();
  return connectInfiniteTalkEcs();
}

function useInfiniteTalkRemoteUploadId(raw) {
  const id = String(raw || "").trim();
  if (!id) {
    alert("请先选择或填写 ECS uploads 目录名");
    return;
  }
  infLastUploadId = id;
  infUploadSource = "reused";
  infLastRenderJobId = null;
  infLastResultJobId = null;
  clearInfiniteTalkRenderSession();
  setInfiniteTalkDownloadButton(null);
  setInfiniteTalkUploadStatus("已使用 ECS 已上传目录：upload_id=" + id, "success");
  setInfiniteTalkUploadDetails({ upload_id: id, remote_only: true });
  syncInfiniteTalkRunEnabled();
}

/**
 * multitalk msk 时间维 concat 后为 frame_num+3，再 view 成 4 一组，须 frame_num ≡ 1 (mod 4)。
 * 与 gui/web-studio/server.py 中 _inf_align_multitalk_frame_num 一致。
 */
function infAlignMultitalkFrameNum(n) {
  const cap = 2397;
  const lo = 17;
  let x = Math.min(cap, Math.max(lo, Math.floor(Number(n) || lo)));
  const r = x % 4;
  if (r === 1) return x;
  if (r === 0) return x + 1 <= cap ? x + 1 : x - 3;
  if (r === 2) return Math.max(lo, x - 1);
  return x + 2 <= cap ? x + 2 : Math.max(lo, x - 2);
}

/** 不大于 n 的最大合法 multitalk 帧数（保留较短目标帧时用） */
function infAlignMultitalkFrameNumFloor(n) {
  const cap = 2397;
  const lo = 17;
  let x = Math.min(cap, Math.max(lo, Math.floor(Number(n) || lo)));
  while (x > lo && x % 4 !== 1) x -= 1;
  return x;
}

/** 按音频时长（秒）×16fps 取上整，再对齐为 4n+1，避免裁短尾音。 */
function infFrameCountFromDurationSec(durationSec) {
  const lo = 17;
  if (!Number.isFinite(durationSec) || durationSec <= 0) return lo;
  const raw = Math.ceil(durationSec * 16);
  return infAlignMultitalkFrameNum(Math.max(lo, raw));
}

/**
 * 选择口播音频后：按时长自动填 max_frame_num；frame_num 不超过新上限并保留你原先设的较短值（若合法）。
 * 浏览器读不出时长时静默跳过，可手动改帧数。
 */
function infUpdateInfiniteTalkFrameInputsFromAudioFile(file) {
  if (!file) return Promise.resolve();
  const url = URL.createObjectURL(file);
  return new Promise((resolve) => {
    const a = new Audio();
    const done = () => {
      try {
        URL.revokeObjectURL(url);
      } catch (_) {}
      resolve();
    };
    a.addEventListener("loadedmetadata", () => {
      const d = a.duration;
      if (!Number.isFinite(d) || d <= 0) {
        done();
        return;
      }
      const maxFrames = infFrameCountFromDurationSec(d);
      const maxEl = $("infMaxFrames");
      const fnEl = $("infFrameNum");
      if (maxEl) maxEl.value = String(maxFrames);
      if (fnEl) {
        const prev = infAlignMultitalkFrameNumFloor(fnEl.value);
        const fn = infAlignMultitalkFrameNum(Math.min(maxFrames, Math.max(17, prev)));
        fnEl.value = String(fn);
      }
      done();
    });
    a.addEventListener("error", () => {
      done();
    });
    a.preload = "metadata";
    a.src = url;
  });
}

function wireInfiniteTalkPickers() {
  const pairs = [
    { browseId: "infAudioBrowse", fileId: "infAudioFile", nameId: "infAudioName" },
    { browseId: "infFaceBrowse", fileId: "infFaceFile", nameId: "infFaceName" },
  ];
  pairs.forEach(({ browseId, fileId, nameId }) => {
    const btn = $(browseId);
    const inp = $(fileId);
    const nameEl = $(nameId);
    if (!btn || !inp || !nameEl) return;
    btn.addEventListener("click", () => inp.click());
    inp.addEventListener("change", () => {
      const f = inp.files && inp.files.length > 0 ? inp.files[0] : null;
      nameEl.textContent = f ? f.name : "未选择任何文件";
      if (f) nameEl.title = f.name;
      else nameEl.removeAttribute("title");
      // 素材变更后需重新「上传到 ECS」，避免渲染仍指向旧 upload_id。
      infLastUploadId = null;
      infLastRenderJobId = null;
      infLastResultJobId = null;
      clearInfiniteTalkRenderSession();
      setInfiniteTalkDownloadButton(null);
      syncInfiniteTalkRunEnabled();
      if (fileId === "infAudioFile" && f) {
        infUpdateInfiniteTalkFrameInputsFromAudioFile(f);
      }
    });
  });
}

function setInfiniteTalkDownloadButton(jobId) {
  const btn = $("btnInfiniteTalkDownload");
  if (!btn) return;
  if (!jobId) {
    setInfiniteTalkDownloadBusy(false);
    infLastRenderJobId = null;
    syncInfiniteTalkDownloadUi();
    return;
  }
  infLastRenderJobId = String(jobId);
  if (!infDownloadBusy) {
    btn.classList.remove("inf-btn-loading");
    setButtonIconContent(btn, UI_ICONS.load, "下载 InfiniteTalk 成片");
  }
  syncInfiniteTalkDownloadUi();
}

function setInfiniteTalkPreview(jobId) {
  if (!jobId) return;
  const v = $("player");
  if (!v) return;
  v.src = "/api/infinitetalk/result/" + encodeURIComponent(jobId) + "?_=" + Date.now();
  updatePreviewPlaceholder();
}

async function uploadInfiniteTalkAssetsOnly() {
  if (!infEcsConnected) {
    alert("请先连接 ECS（连接成功后才可上传到远程）");
    return;
  }
  const audioInput = $("infAudioFile");
  const faceInput = $("infFaceFile");
  const audioFile = audioInput && audioInput.files ? audioInput.files[0] : null;
  const faceFile = faceInput && faceInput.files ? faceInput.files[0] : null;
  if (!audioFile || !faceFile) {
    alert("请先选择音频与参考人脸（图片或视频）");
    return;
  }
  setInfiniteTalkUploadBusy(true);
  setInfiniteTalkUploadStatus("上传处理中…", "pending");
  setInfiniteTalkUploadDetails(null);
  try {
    const fd = new FormData();
    fd.append("audio", audioFile);
    fd.append("face", faceFile);
    const maxForAlign = parseInt(String($("infMaxFrames")?.value || "81"), 10);
    if (Number.isFinite(maxForAlign)) {
      fd.append("align_max_frames", String(maxForAlign));
    }
    const up = await apiForm("/api/infinitetalk/upload", fd);
    const uploadId = up && up.upload_id ? String(up.upload_id) : "";
    if (!uploadId) throw new Error("上传成功但未返回 upload_id");
    const audioKb =
      up && Number.isFinite(Number(up.audio_bytes))
        ? (Number(up.audio_bytes) / 1024).toFixed(1) + "KB"
        : "未知";
    const faceKb =
      up && Number.isFinite(Number(up.face_bytes))
        ? (Number(up.face_bytes) / 1024).toFixed(1) + "KB"
        : "未知";
    const remoteOk = !!(up && up.remote_uploaded);
    if (remoteOk) {
      infLastUploadId = uploadId;
      infUploadSource = "uploaded";
      // 新一轮素材上传成功后，清理旧的渲染/下载会话，避免误用旧 job_id。
      infLastRenderJobId = null;
      infLastResultJobId = null;
      clearInfiniteTalkRenderSession();
      setInfiniteTalkDownloadButton(null);
      setInfiniteTalkUploadStatus(
        "上传成功并已同步到 ECS：upload_id=" +
          uploadId +
          "（音频 " +
          audioKb +
          "，参考素材 " +
          faceKb +
          "）",
        "success"
      );
      const inp = $("infRemoteUploadId");
      if (inp) inp.value = uploadId;
    } else {
      infLastUploadId = null;
      infUploadSource = "unknown";
      setInfiniteTalkUploadStatus(
        "本地上传成功，但 ECS 同步失败：" +
          (up && up.remote_error ? up.remote_error : "未知错误"),
        "error"
      );
    }
    setInfiniteTalkUploadDetails({
      upload_id: uploadId,
      upload_dir: up.upload_dir || "",
      audio_name: up.audio_name || "",
      audio_bytes: up.audio_bytes || 0,
      audio_sha1: up.audio_sha1 || "",
      face_name: up.face_name || "",
      face_bytes: up.face_bytes || 0,
      face_sha1: up.face_sha1 || "",
      stored_files: Array.isArray(up.stored_files) ? up.stored_files : [],
      remote_preview: up.remote_preview || null,
      remote_uploaded: !!(up && up.remote_uploaded),
      remote_error: up && up.remote_error ? up.remote_error : null,
    });
    syncInfiniteTalkRunEnabled();
  } catch (e) {
    setInfiniteTalkUploadStatus("上传失败：" + (e && e.message ? e.message : e), "error");
    setInfiniteTalkUploadDetails({
      error: e && e.message ? e.message : String(e),
    });
  } finally {
    setInfiniteTalkUploadBusy(false);
  }
}

async function deleteInfiniteTalkUploadedAssets() {
  const remoteInputId = String($("infRemoteUploadId")?.value || "").trim();
  const fallbackId = infLastUploadId ? String(infLastUploadId).trim() : "";
  const uploadId = remoteInputId || fallbackId;
  if (!uploadId) {
    alert("当前没有可删除的已上传素材");
    return;
  }
  const ok = await showSiteConfirm(
    "确认删除当前 upload_id 的全部已上传素材吗？\n\n" +
      "将同时清理 ECS 与本地缓存中的该会话文件，删除后不可恢复。\n" +
      "upload_id=" +
      uploadId,
    { title: "删除已上传素材", okText: "确认删除", danger: true }
  );
  if (!ok) return;

  setInfiniteTalkDeleteBusy(true);
  try {
    const res = await api("/api/infinitetalk/upload/" + encodeURIComponent(uploadId), {
      method: "DELETE",
    });
    if (fallbackId === uploadId) {
      infLastUploadId = null;
      infUploadSource = "unknown";
    }
    infLastRenderJobId = null;
    infLastResultJobId = null;
    clearInfiniteTalkRenderSession();
    setInfiniteTalkDownloadButton(null);
    const inp = $("infRemoteUploadId");
    if (inp && String(inp.value || "").trim() === uploadId) inp.value = "";
    setInfiniteTalkUploadStatus("已删除 upload_id=" + uploadId + " 的已上传素材", "success");
    setInfiniteTalkUploadDetails({
      upload_id: uploadId,
      deleted_local_dir: res && res.deleted_local_dir ? res.deleted_local_dir : "",
      deleted_remote_dir: res && res.deleted_remote_dir ? res.deleted_remote_dir : "",
    });
  } catch (e) {
    setInfiniteTalkUploadStatus(
      "删除已上传素材失败：" + (e && e.message ? e.message : e),
      "error"
    );
  } finally {
    setInfiniteTalkDeleteBusy(false);
  }
}

async function runInfiniteTalkRenderJob() {
  if (!infInfiniteTalkFlowActivated()) return;
  const uploadId = infLastUploadId ? String(infLastUploadId).trim() : "";
  if (!uploadId) return;
  const size = String($("infSize")?.value || "infinitetalk-480").trim();
  const mode = String($("infMode")?.value || "streaming").trim();
  const sampleSteps = parseInt(String($("infSampleSteps")?.value || "8"), 10);
  const frameNum = parseInt(String($("infFrameNum")?.value || "81"), 10);
  const maxFrameNum = parseInt(String($("infMaxFrames")?.value || "81"), 10);
  const motionFrame = parseInt(String($("infMotionFrame")?.value || "9"), 10);
  const numPersistent = parseInt(String($("infNumPersistent")?.value || "0"), 10);
  const prompt = String($("infPrompt")?.value || "").trim();
  const sampleShiftRaw = String($("infSampleShift")?.value || "").trim();
  const textGuideRaw = String($("infTextGuide")?.value || "").trim();
  const audioGuideRaw = String($("infAudioGuide")?.value || "").trim();
  const baseSeedRaw = String($("infBaseSeed")?.value || "").trim();
  const teacacheThreshRaw = String($("infTeacacheThresh")?.value || "").trim();
  const apgMomentumRaw = String($("infApgMomentum")?.value || "").trim();
  const apgNormRaw = String($("infApgNormThreshold")?.value || "").trim();
  const colorRaw = String($("infColorCorrection")?.value || "").trim();
  const quant = String($("infQuant")?.value || "").trim();
  const quantDir = String($("infQuantDir")?.value || "").trim();
  const loraDir = String($("infLoraDir")?.value || "").trim();
  const loraScaleRaw = String($("infLoraScale")?.value || "").trim();
  const offloadModel = $("infOffloadModel")?.checked !== false;
  const useTeacache = !!$("infUseTeacache")?.checked;
  const useApg = !!$("infUseApg")?.checked;
  const sceneSeg = !!$("infSceneSeg")?.checked;
  if (!Number.isFinite(sampleSteps) || sampleSteps < 4 || sampleSteps > 80) {
    alert("sample_steps 需在 4~80 之间");
    return;
  }
  if (!Number.isFinite(frameNum) || frameNum < 17 || frameNum > 2397) {
    alert("frame_num 须在 17~2397 之间（须为 4n+1，与 multitalk 掩码对齐）");
    return;
  }
  if (!Number.isFinite(maxFrameNum) || maxFrameNum < 17 || maxFrameNum > 2397) {
    alert("max_frame_num 须在 17~2397 之间（须为 4n+1）");
    return;
  }
  if (frameNum > maxFrameNum) {
    alert("frame_num 不能大于 max_frame_num");
    return;
  }
  const submitFrameNum = mode === "clip" ? maxFrameNum : frameNum;
  if (mode === "clip") {
    const frameEl = $("infFrameNum");
    if (frameEl && String(frameEl.value || "") !== String(submitFrameNum)) {
      frameEl.value = String(submitFrameNum);
    }
  }
  if (size !== "infinitetalk-480" && size !== "infinitetalk-720") {
    alert("分辨率仅支持 infinitetalk-480 或 infinitetalk-720");
    return;
  }
  if (mode !== "streaming" && mode !== "clip") {
    alert("mode 仅支持 streaming 或 clip");
    return;
  }
  if (!Number.isFinite(motionFrame) || motionFrame < 1 || motionFrame > 25) {
    alert("motion_frame 需在 1~25 之间");
    return;
  }
  if (!Number.isFinite(numPersistent) || numPersistent < 0) {
    alert("num_persistent_param_in_dit 需为 >= 0 的整数");
    return;
  }
  const toNumOrNull = (raw) => {
    if (!raw) return null;
    const n = Number(raw);
    return Number.isFinite(n) ? n : NaN;
  };
  const toIntOrNull = (raw) => {
    if (!raw) return null;
    const n = parseInt(raw, 10);
    return Number.isFinite(n) ? n : NaN;
  };
  const sampleShift = toNumOrNull(sampleShiftRaw);
  const sampleTextGuide = toNumOrNull(textGuideRaw);
  const sampleAudioGuide = toNumOrNull(audioGuideRaw);
  const baseSeed = toIntOrNull(baseSeedRaw);
  const teacacheThresh = toNumOrNull(teacacheThreshRaw);
  const apgMomentum = toNumOrNull(apgMomentumRaw);
  const apgNormThreshold = toNumOrNull(apgNormRaw);
  const colorCorrection = toNumOrNull(colorRaw);
  const loraScale = toNumOrNull(loraScaleRaw);
  const numberPairs = [
    ["sample_shift", sampleShift],
    ["sample_text_guide_scale", sampleTextGuide],
    ["sample_audio_guide_scale", sampleAudioGuide],
    ["base_seed", baseSeed],
    ["teacache_thresh", teacacheThresh],
    ["apg_momentum", apgMomentum],
    ["apg_norm_threshold", apgNormThreshold],
    ["color_correction_strength", colorCorrection],
    ["lora_scale", loraScale],
  ];
  for (const [name, v] of numberPairs) {
    if (v !== null && Number.isNaN(v)) {
      alert(name + " 不是有效数字");
      return;
    }
  }
  if (!infInfiniteTalkFlowActivated()) return;
  let procSnapshot = null;
  try {
    procSnapshot = await checkInfiniteTalkRemoteProcesses({ silent: true });
  } catch (_) {
    procSnapshot = null;
  }
  if (procSnapshot && procSnapshot.busy) {
    const proceed = await showSiteConfirm(
      "检测到 ECS 上已有 InfiniteTalk 相关进程在运行。\n\n" +
        summarizeRemoteProcessCheck(procSnapshot) +
        "\n\n继续提交可能导致并发抢占显存。确定继续吗？",
      { title: "检测到远程运行中进程", okText: "仍然继续", cancelText: "取消" }
    );
    if (!proceed) {
      setInfiniteTalkStatus("已取消提交：请先等待当前远程任务结束或手动清理进程", "warn");
      return;
    }
  }
  const runMsg =
    infUploadSource === "reused"
      ? "当前将复用 ECS 已上传目录：upload_id=" + uploadId + "\n\n确认开始 InfiniteTalk 渲染吗？"
      : "当前将使用本次上传素材：upload_id=" + uploadId + "\n\n确认开始 InfiniteTalk 渲染吗？";
  const runChoice = await showSiteChoice(runMsg, {
    title: "确认开始渲染",
    okText: "是，完成后节省停机",
    altText: "否，仅渲染",
    cancelText: "取消",
    danger: true,
  });
  if (runChoice === "cancel") return;
  const autoShutdownAfterDone = runChoice === "ok";
  setInfiniteTalkDownloadButton(null);
  setInfiniteTalkStatus(
    autoShutdownAfterDone ? "提交 InfiniteTalk 渲染任务（完成后节省停机）…" : "提交 InfiniteTalk 渲染任务…",
    "pending"
  );
  stopRenderPoll();
  renderActiveJobId = null;
  syncRenderCancelVisibility();
  const box = $("renderLogBox");
  const st = $("renderStatus");
  if (box) {
    box.hidden = false;
    setRenderLogContent(
      box,
      "提交 InfiniteTalk 渲染任务…\n素材来源=" +
        (infUploadSource === "reused" ? "复用 ECS 已上传目录" : "本次上传") +
        "\nupload_id=" +
        uploadId +
        "\nmode=" +
        mode +
        "，frame_num=" +
        submitFrameNum +
        "，max_frame_num=" +
        maxFrameNum
    );
  }
  if (st) st.textContent = "提交 InfiniteTalk 渲染任务…";
  setRenderUiBusy(true);
  try {
    const res = await api("/api/infinitetalk/render", {
      method: "POST",
      body: JSON.stringify({
        upload_id: uploadId,
        sample_steps: sampleSteps,
        frame_num: submitFrameNum,
        max_frame_num: maxFrameNum,
        size,
        mode,
        motion_frame: motionFrame,
        num_persistent_param_in_dit: numPersistent,
        prompt: prompt || null,
        sample_shift: sampleShift,
        sample_text_guide_scale: sampleTextGuide,
        sample_audio_guide_scale: sampleAudioGuide,
        base_seed: baseSeed,
        offload_model: offloadModel,
        use_teacache: useTeacache,
        teacache_thresh: teacacheThresh,
        use_apg: useApg,
        apg_momentum: apgMomentum,
        apg_norm_threshold: apgNormThreshold,
        color_correction_strength: colorCorrection,
        scene_seg: sceneSeg,
        quant: quant || null,
        quant_dir: quantDir || null,
        lora_dir: loraDir || null,
        lora_scale: loraScale,
      }),
    });
    const jobId = res && res.job_id ? String(res.job_id) : "";
    if (!jobId) throw new Error("未返回 job_id");
    // 渲染一开始就让「下载」按钮可见：此时点击会提示“尚未就绪”，避免用户误以为没反应。
    infLastResultJobId = null;
    setInfiniteTalkDownloadButton(jobId);
    persistInfiniteTalkRenderSession({
      job_id: jobId,
      upload_id: uploadId,
      upload_source: infUploadSource,
      status: "running",
      result_ready: false,
    });
    renderActiveJobId = jobId;
    syncRenderCancelVisibility();
    setInfiniteTalkStatus("InfiniteTalk 渲染中…", "pending");
    if (st) st.textContent = "InfiniteTalk 渲染进行中…";
    await pollRenderJob(jobId, {
      onDone: (j) => handleInfiniteTalkRenderDone(jobId, autoShutdownAfterDone, j),
    });
  } catch (e) {
    stopRenderPoll();
    setRenderUiBusy(false);
    if (st) st.textContent = "InfiniteTalk 渲染任务提交失败";
    if (box) {
      box.hidden = false;
      setRenderLogContent(box, e && e.message ? e.message : String(e));
    }
    setInfiniteTalkStatus("渲染任务提交失败", "error");
  }
}

/** 浏览器 fetch 在断网、服务重启、HTTP/2 中断时常抛 TypeError: Failed to fetch */
function isTransientFetchFailure(err) {
  if (!err) return false;
  const name = String(err.name || "");
  const msg = String(err.message || err);
  if (name === "TypeError" && /fetch|network|Failed to fetch|Load failed|aborted|中止/i.test(msg)) {
    return true;
  }
  return /Failed to fetch|NetworkError|ECONNREFUSED|ECONNRESET|ETIMEDOUT|socket hang up|Load failed/i.test(
    msg
  );
}

const _API_FETCH_RETRY_MAX = 8;
const _API_FETCH_RETRY_BASE_MS = 450;

async function fetchWithRetry(url, init) {
  let last = null;
  for (let attempt = 0; attempt < _API_FETCH_RETRY_MAX; attempt++) {
    try {
      return await fetch(url, init);
    } catch (e) {
      last = e;
      if (!isTransientFetchFailure(e)) throw e;
      if (attempt >= _API_FETCH_RETRY_MAX - 1) break;
      const delay = Math.min(
        12000,
        Math.round(_API_FETCH_RETRY_BASE_MS * Math.pow(1.62, attempt))
      );
      await new Promise((resolve) => setTimeout(resolve, delay));
    }
  }
  throw last || new Error("fetch failed");
}

async function downloadInfiniteTalkResult() {
  if (infDownloadBusy) return;
  if (!infInfiniteTalkFlowActivated()) return;
  const jobId = String(infLastResultJobId || "").trim();
  if (!jobId) return;
  setInfiniteTalkDownloadBusy(true);
  try {
    const j = await api("/api/jobs/" + encodeURIComponent(jobId));
    const ok = j && j.status === "done" && j.exit_code === 0;
    const ready = !!(j && j.result_ready);
    if (!ok || !ready) {
      alert(
        "成片尚未就绪：请等待渲染成功后再下载。\n" +
          "状态：" +
          String(j && j.status ? j.status : "unknown") +
          "，退出码：" +
          String(j && j.exit_code != null ? j.exit_code : "?") +
          "，result_ready=" +
          String(!!ready)
      );
      return;
    }

    const url =
      "/api/infinitetalk/result/" + encodeURIComponent(jobId) + "?_=" + Date.now();
    const r = await fetchWithRetry(url, { method: "GET", credentials: "same-origin" });
    if (!r.ok) {
      const t = await r.text().catch(() => "");
      throw new Error(t || r.statusText || String(r.status));
    }
    const blob = await r.blob();
    if (!blob || !blob.size) {
      throw new Error("下载到的文件为空");
    }
    const cd = r.headers.get("content-disposition") || "";
    let name = _parseFilenameFromContentDisposition(cd);
    if (!name) name = "infinitetalk_" + jobId + ".mp4";

    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => {
      try {
        URL.revokeObjectURL(a.href);
      } catch (_) {
        /* ignore */
      }
    }, 2500);
  } catch (e) {
    alert("下载失败：" + (e && e.message ? e.message : e));
  } finally {
    setInfiniteTalkDownloadBusy(false);
  }
}

/** 将 FastAPI 422 等返回的 detail 转为可读多行文本 */
function formatFastApiDetail(detail) {
  if (detail == null) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = [];
    for (const e of detail) {
      if (typeof e === "string") {
        parts.push(e);
        continue;
      }
      if (e && typeof e === "object") {
        const loc = Array.isArray(e.loc)
          ? e.loc.filter((x) => x !== "body").join(".")
          : "";
        const m = e.msg || e.message;
        if (typeof m === "string" && m.trim()) {
          parts.push(loc ? `${loc}: ${m}` : m);
        } else {
          parts.push(JSON.stringify(e));
        }
      }
    }
    return parts.join("\n");
  }
  if (typeof detail === "object") {
    try {
      return JSON.stringify(detail);
    } catch (_) {
      return String(detail);
    }
  }
  return String(detail);
}

async function api(path, opt = {}) {
  const r = await fetchWithRetry(path, {
    ...opt,
    headers: {
      "Content-Type": "application/json",
      ...(opt.headers && typeof opt.headers === "object" ? opt.headers : {}),
    },
  });
  if (!r.ok) {
    const t = await r.text();
    let msg = t || r.statusText;
    if (t) {
      try {
        const o = JSON.parse(t);
        if (o && typeof o === "object") {
          if (typeof o.detail === "string" && o.detail.trim()) msg = o.detail.trim();
          else if (o.detail != null) msg = formatFastApiDetail(o.detail);
          else if (typeof o.message === "string" && o.message.trim()) msg = o.message.trim();
        }
      } catch (_) {}
    }
    if (r.status === 405 && String(path || "").startsWith("/api/")) {
      msg =
        (msg || r.statusText || "Method Not Allowed").trim() +
        "\n\n提示：请重启 Web Studio 后端进程（python3 gui/web-studio/server.py）。未加载新路由时，POST /api/… 可能被静态资源处理并返回 405。";
    }
    throw new Error(msg || r.statusText);
  }
  const ct = r.headers.get("content-type") || "";
  if (ct.includes("application/json")) return r.json();
  return r.text();
}

async function apiForm(path, formData, opt = {}) {
  const r = await fetchWithRetry(path, {
    method: opt.method || "POST",
    body: formData,
    ...opt,
  });
  if (!r.ok) {
    const t = await r.text();
    let msg = t || r.statusText;
    if (t) {
      try {
        const o = JSON.parse(t);
        if (o && typeof o === "object") {
          if (typeof o.detail === "string" && o.detail.trim()) msg = o.detail.trim();
          else if (o.detail != null) msg = formatFastApiDetail(o.detail);
          else if (typeof o.message === "string" && o.message.trim()) msg = o.message.trim();
        }
      } catch (_) {}
    }
    throw new Error(msg || r.statusText);
  }
  const ct = r.headers.get("content-type") || "";
  if (ct.includes("application/json")) return r.json();
  return r.text();
}

/**
 * 开发态热刷新：轮询后端 token，gui/web-studio 下代码变更时自动刷新页面。
 * 仅影响当前控制台，不改动业务配置文件。
 */
function installDevAutoReload() {
  if (devReloadTimer) return;
  const tick = async () => {
    if (devReloadBusy) return;
    devReloadBusy = true;
    try {
      const r = await api("/api/dev/reload-token");
      const enabled = !!(r && r.enabled);
      if (devReloadEnabled === null) {
        devReloadEnabled = enabled;
      }
      if (!enabled) {
        if (devReloadTimer) {
          clearInterval(devReloadTimer);
          devReloadTimer = null;
        }
        return;
      }
      const token = r && r.token != null ? String(r.token) : "";
      if (!token) return;
      if (!devReloadToken) {
        devReloadToken = token;
        return;
      }
      if (token !== devReloadToken) {
        devReloadToken = token;
        // 开发态热刷新会打断 <audio> 的 HTTP Range 缓冲，长口播试听表现为随机断播
        if (isPreviewMediaPlaying()) return;
        window.location.reload();
      }
    } catch (e) {
      // 服务重启或短暂网络抖动时忽略，下次轮询会自动恢复
    } finally {
      devReloadBusy = false;
    }
  };
  void tick();
  devReloadTimer = window.setInterval(tick, DEV_RELOAD_POLL_MS);
  window.addEventListener("beforeunload", () => {
    if (!devReloadTimer) return;
    clearInterval(devReloadTimer);
    devReloadTimer = null;
  });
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

const BRIDGE_FORM_KEYS = new Set([
  "video",
  "path",
  "subtitle",
  "text",
  "use_video_audio",
  "mix_tts_with_video_audio",
  "mix_tts_gain_db",
  "mix_video_gain_db",
  "bridge_tts_gain_db",
  "bridge_video_gain_db",
  "max_duration_sec",
  "source_start_sec",
  "fade_seconds",
  "fit_mode",
  "foreground_scale",
  "motion",
  "image_motion",
  "pause_before_sec",
  "pause_after_sec",
  "mute_bgm",
]);

function parseOptionalNumberFromInput(el) {
  if (!el) return null;
  const raw = String(el.value || "").trim();
  if (!raw) return null;
  const n = parseFloat(raw);
  return Number.isFinite(n) ? n : NaN;
}

function buildBridgeAfterFromRow(row) {
  if (!row) return null;
  const bridgePathRow = row.querySelector(".scene-bridge-path-row");
  const bridgeVideoExplicitOff =
    bridgePathRow && pathRowIsExplicitOff(bridgePathRow);
  const bridgeBase = trimMaterialSlashes(
    String(row.querySelector(".scene-bridge-mat-base")?.value || "")
  );
  const videoRel = String(
    row.querySelector(".scene-bridge-video")?.value || ""
  ).trim();
  const video = materialJoin(bridgeBase, videoRel);
  const subtitle = String(
    row.querySelector(".scene-bridge-subtitle")?.value || ""
  ).trim();
  const text = String(row.querySelector(".scene-bridge-text")?.value || "").trim();
  const fitMode = String(
    row.querySelector(".scene-bridge-fit-mode")?.value || ""
  ).trim();
  const motion = String(
    row.querySelector(".scene-bridge-motion")?.value || ""
  ).trim();
  const useVideoAudio =
    row.querySelector(".scene-bridge-use-video-audio")?.checked !== false;
  const mixTtsWithVideoAudio =
    row.querySelector(".scene-bridge-mix-tts")?.checked !== false;
  const muteBgm = row.querySelector(".scene-bridge-mute-bgm")?.checked !== false;
  const nMax = parseOptionalNumberFromInput(
    row.querySelector(".scene-bridge-max-duration")
  );
  const nStart = parseOptionalNumberFromInput(
    row.querySelector(".scene-bridge-source-start")
  );
  const nFade = parseOptionalNumberFromInput(
    row.querySelector(".scene-bridge-fade-seconds")
  );
  const nFg = parseOptionalNumberFromInput(
    row.querySelector(".scene-bridge-foreground-scale")
  );
  const nBefore = parseOptionalNumberFromInput(
    row.querySelector(".scene-bridge-pause-before")
  );
  const nAfter = parseOptionalNumberFromInput(
    row.querySelector(".scene-bridge-pause-after")
  );
  const nMixTts = parseOptionalNumberFromInput(
    row.querySelector(".scene-bridge-mix-tts-gain")
  );
  const nMixVideo = parseOptionalNumberFromInput(
    row.querySelector(".scene-bridge-mix-video-gain")
  );
  const extraRaw = String(
    row.querySelector(".scene-bridge-extra-json")?.value || ""
  ).trim();
  let extraObj = {};
  if (extraRaw) {
    try {
      extraObj = JSON.parse(extraRaw);
    } catch (e) {
      throw new Error("bridge_after 其他字段 JSON 无效：" + (e && e.message));
    }
    if (!extraObj || typeof extraObj !== "object" || Array.isArray(extraObj)) {
      throw new Error("bridge_after 其他字段须为 JSON 对象");
    }
  }
  Object.keys(extraObj).forEach((k) => {
    if (BRIDGE_FORM_KEYS.has(k)) delete extraObj[k];
  });
  const out = { ...extraObj };
  if (bridgeVideoExplicitOff && !video) {
    out.video = null;
    delete out.path;
  } else if (video) {
    out.video = video;
  }
  if (subtitle) out.subtitle = subtitle;
  if (text) out.text = text;
  if (!useVideoAudio) out.use_video_audio = false;
  if (!mixTtsWithVideoAudio) out.mix_tts_with_video_audio = false;
  if (nMixTts != null) {
    if (Number.isNaN(nMixTts)) {
      throw new Error("bridge_after mix_tts_gain_db 不是有效数字");
    }
    out.mix_tts_gain_db = nMixTts;
  }
  if (nMixVideo != null) {
    if (Number.isNaN(nMixVideo)) {
      throw new Error("bridge_after mix_video_gain_db 不是有效数字");
    }
    out.mix_video_gain_db = nMixVideo;
  }
  if (nMax != null) {
    if (Number.isNaN(nMax)) throw new Error("bridge_after max_duration_sec 不是有效数字");
    out.max_duration_sec = nMax;
  }
  if (nStart != null) {
    if (Number.isNaN(nStart)) throw new Error("bridge_after source_start_sec 不是有效数字");
    out.source_start_sec = nStart;
  }
  if (nFade != null) {
    if (Number.isNaN(nFade)) throw new Error("bridge_after fade_seconds 不是有效数字");
    out.fade_seconds = nFade;
  }
  if (fitMode && fitMode !== "cover") out.fit_mode = fitMode;
  if (nFg != null) {
    if (Number.isNaN(nFg)) throw new Error("bridge_after foreground_scale 不是有效数字");
    out.foreground_scale = nFg;
  }
  if (motion && motion !== "static") out.motion = motion;
  if (nBefore != null) {
    if (Number.isNaN(nBefore)) throw new Error("bridge_after pause_before_sec 不是有效数字");
    out.pause_before_sec = nBefore;
  }
  if (nAfter != null) {
    if (Number.isNaN(nAfter)) throw new Error("bridge_after pause_after_sec 不是有效数字");
    out.pause_after_sec = nAfter;
  }
  if (!muteBgm) out.mute_bgm = false;
  return Object.keys(out).length > 0 ? out : null;
}

function collectCurrentSceneFromEditor() {
  if (!cfg || !Array.isArray(cfg.scenes)) return;
  collectSceneTitleIntoCfg();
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
  const bridgeCfg = buildBridgeAfterFromRow(row);
  if (gap !== undefined && !Number.isNaN(gap)) o.gap_after_sec = gap;
  else delete o.gap_after_sec;
  if (bridgeCfg) o.bridge_after = bridgeCfg;
  else delete o.bridge_after;
  applySceneBgmSegmentFromInputs(o, row);
}

function updateHooksDefaultsCardVisibility() {
  const card = $("hooksDefaultsCard");
  if (!card) return;
  const has = !!(cfg && Array.isArray(cfg.scenes) && cfg.scenes.length > 0);
  card.hidden = !has;
}

function updateHotwordsDefaultsCardVisibility() {
  const card = $("hotwordsDefaultsCard");
  if (!card) return;
  const has = !!(cfg && Array.isArray(cfg.scenes) && cfg.scenes.length > 0);
  card.hidden = !has;
}

function updateSceneTitleCardVisibility() {
  const card = $("sceneTitleCard");
  if (!card) return;
  const has = !!(cfg && Array.isArray(cfg.scenes) && cfg.scenes.length > 0);
  card.hidden = !has;
}

function syncSceneTitleTextareaDisabled() {
  const en = $("sceneTitleEnabled");
  const tx = $("sceneTitleText");
  if (!en || !tx) return;
  const on = en.checked;
  tx.disabled = !on;
  tx.setAttribute("aria-disabled", on ? "false" : "true");
}

/** narration_pip.position / corner → select：left | center | right（与 pipeline_07 规范化一致） */
function narrationPipPositionSelectValueFromCfg(positionRaw, cornerRaw) {
  const pa =
    positionRaw != null && String(positionRaw).trim() !== ""
      ? String(positionRaw).trim().toLowerCase()
      : "";
  const pb =
    cornerRaw != null && String(cornerRaw).trim() !== ""
      ? String(cornerRaw).trim().toLowerCase()
      : "";
  const s = pa || pb;
  if (!s) return "";
  if (s === "center" || s === "middle" || s === "centre" || s === "mid") return "center";
  if (
    s === "right" ||
    s === "top_right" ||
    s === "upper_right" ||
    s === "right_top" ||
    s === "east" ||
    s === "bottom_right" ||
    s === "lower_right" ||
    s === "right_bottom"
  )
    return "right";
  return "left";
}

function clearHooksDefaultsNarrationPipFields() {
  const sr = $("hooksDefaultsNarrationPipSizeRatio");
  const pos = $("hooksDefaultsNarrationPipPosition");
  const iscale = $("hooksDefaultsNarrationPipInnerScale");
  const ox = $("hooksDefaultsNarrationPipOffsetX");
  const oy = $("hooksDefaultsNarrationPipOffsetY");
  const vid = $("hooksDefaultsNarrationPipVideo");
  if (sr) sr.value = "";
  if (pos) pos.value = "";
  if (iscale) iscale.value = "";
  if (ox) ox.value = "";
  if (oy) oy.value = "";
  if (vid) vid.value = "";
}

function applyHooksDefaultsNarrationPipFromCfg(defaults) {
  clearHooksDefaultsNarrationPipFields();
  if (!defaults || typeof defaults !== "object") return;
  const np = defaults.narration_pip;
  if (np === true) return;
  if (!np || typeof np !== "object" || Array.isArray(np)) return;
  const sr = $("hooksDefaultsNarrationPipSizeRatio");
  const pos = $("hooksDefaultsNarrationPipPosition");
  const iscale = $("hooksDefaultsNarrationPipInnerScale");
  const ox = $("hooksDefaultsNarrationPipOffsetX");
  const oy = $("hooksDefaultsNarrationPipOffsetY");
  const vid = $("hooksDefaultsNarrationPipVideo");
  if (sr && np.size_ratio != null && !Number.isNaN(Number(np.size_ratio)))
    sr.value = String(np.size_ratio);
  if (pos) {
    const pv = narrationPipPositionSelectValueFromCfg(np.position, np.corner);
    if (pv !== "") pos.value = pv;
  }
  if (iscale && np.inner_scale != null && !Number.isNaN(Number(np.inner_scale)))
    iscale.value = String(np.inner_scale);
  if (ox && np.inner_offset_x != null && !Number.isNaN(Number(np.inner_offset_x)))
    ox.value = String(np.inner_offset_x);
  if (oy && np.inner_offset_y != null && !Number.isNaN(Number(np.inner_offset_y)))
    oy.value = String(np.inner_offset_y);
  if (vid && np.video != null) vid.value = String(np.video);
}

function collectHooksDefaultsNarrationPipInto(defaults) {
  const sr = ($("hooksDefaultsNarrationPipSizeRatio") && String($("hooksDefaultsNarrationPipSizeRatio").value || "")).trim();
  const posEl = $("hooksDefaultsNarrationPipPosition");
  const pos = posEl && posEl.value ? String(posEl.value).trim() : "";
  const iscale = ($("hooksDefaultsNarrationPipInnerScale") && String($("hooksDefaultsNarrationPipInnerScale").value || "")).trim();
  const ox = ($("hooksDefaultsNarrationPipOffsetX") && String($("hooksDefaultsNarrationPipOffsetX").value || "")).trim();
  const oy = ($("hooksDefaultsNarrationPipOffsetY") && String($("hooksDefaultsNarrationPipOffsetY").value || "")).trim();
  const vid = ($("hooksDefaultsNarrationPipVideo") && String($("hooksDefaultsNarrationPipVideo").value || "")).trim();

  const pip = {};
  if (sr !== "") {
    const n = parseFloat(sr);
    if (!Number.isNaN(n)) pip.size_ratio = n;
  }
  if (pos) pip.position = pos;
  if (iscale !== "") {
    const n = parseFloat(iscale);
    if (!Number.isNaN(n)) pip.inner_scale = n;
  }
  if (ox !== "") {
    const n = parseInt(ox, 10);
    if (!Number.isNaN(n)) pip.inner_offset_x = n;
  }
  if (oy !== "") {
    const n = parseInt(oy, 10);
    if (!Number.isNaN(n)) pip.inner_offset_y = n;
  }
  if (vid) pip.video = vid;

  if (Object.keys(pip).length > 0) defaults.narration_pip = pip;
}

/** @returns {Record<string, unknown> | null} */
function hooksDefaultsNarrationPipObject() {
  const np =
    cfg && cfg.hooks_defaults && typeof cfg.hooks_defaults === "object"
      ? cfg.hooks_defaults.narration_pip
      : null;
  if (!np || typeof np !== "object" || Array.isArray(np)) return null;
  const out = { ...np };
  delete out.enabled;
  return Object.keys(out).length > 0 ? out : null;
}

/** 单钩 `scenes[].hooks[id].narration_pip` 原值（不合并 defaults）。 */
function rawHookNarrationPip(sceneIdx, hid) {
  const sc = cfg && cfg.scenes && cfg.scenes[sceneIdx];
  const hookCfg =
    sc && sc.hooks && typeof sc.hooks === "object" ? sc.hooks[hid] : null;
  if (!hookCfg || typeof hookCfg !== "object") return undefined;
  return hookCfg.narration_pip;
}

function isHookNarrationPipEnabled(pipRaw) {
  if (pipRaw === true) return true;
  if (pipRaw && typeof pipRaw === "object" && !Array.isArray(pipRaw)) {
    return pipRaw.enabled !== false;
  }
  return false;
}

/**
 * 与 pipeline `_normalized_hook_narration_pip` 一致：defaults 对象 + 单钩对象浅合并，供管理弹窗展示。
 * 仅当该钩已启用 narration_pip 时返回；`true` 时仅展示 defaults 中的键。
 */
function mergedNarrationPipDetailsForHookEditor(sceneIdx, hid) {
  const pipRaw = rawHookNarrationPip(sceneIdx, hid);
  if (!isHookNarrationPipEnabled(pipRaw)) return null;
  const base = hooksDefaultsNarrationPipObject() || {};
  if (pipRaw === true) return Object.keys(base).length > 0 ? { ...base } : null;
  if (typeof pipRaw === "object" && !Array.isArray(pipRaw)) {
    const rest = { ...pipRaw };
    delete rest.enabled;
    return { ...base, ...rest };
  }
  return null;
}

const _HOOK_LEVEL_NARRATION_PIP_FIELD_SUFFIXES = [
  "NarrationPipSizeRatio",
  "NarrationPipPosition",
  "NarrationPipInnerScale",
  "NarrationPipOffsetX",
  "NarrationPipOffsetY",
  "NarrationPipVideo",
];

function clearHookLevelNarrationPipDetailFields(prefix) {
  for (const s of _HOOK_LEVEL_NARRATION_PIP_FIELD_SUFFIXES) {
    const el = $(`${prefix}${s}`);
    if (!el) continue;
    el.value = "";
  }
}

function applyHookLevelNarrationPipDetailsFromObject(np, prefix) {
  clearHookLevelNarrationPipDetailFields(prefix);
  if (!np || typeof np !== "object" || Array.isArray(np)) return;
  const sr = $(`${prefix}NarrationPipSizeRatio`);
  const posEl = $(`${prefix}NarrationPipPosition`);
  const iscale = $(`${prefix}NarrationPipInnerScale`);
  const ox = $(`${prefix}NarrationPipOffsetX`);
  const oy = $(`${prefix}NarrationPipOffsetY`);
  const vid = $(`${prefix}NarrationPipVideo`);
  const sizeRaw =
    np.size_ratio != null && !Number.isNaN(Number(np.size_ratio))
      ? np.size_ratio
      : np.diameter_ratio;
  if (sr && sizeRaw != null && !Number.isNaN(Number(sizeRaw)))
    sr.value = String(sizeRaw);
  const pv = narrationPipPositionSelectValueFromCfg(np.position, np.corner);
  if (posEl && pv !== "") posEl.value = pv;
  if (iscale && np.inner_scale != null && !Number.isNaN(Number(np.inner_scale)))
    iscale.value = String(np.inner_scale);
  if (ox && np.inner_offset_x != null && !Number.isNaN(Number(np.inner_offset_x)))
    ox.value = String(np.inner_offset_x);
  if (oy && np.inner_offset_y != null && !Number.isNaN(Number(np.inner_offset_y)))
    oy.value = String(np.inner_offset_y);
  const vidRaw =
    np.video != null && String(np.video).trim() !== ""
      ? np.video
      : np.path;
  if (vid && vidRaw != null) vid.value = String(vidRaw);
}

function syncHookMgrNarrationPipOptsVisibility() {
  const cb = $("hookMgrNarrationPip");
  const wrap = $("hookMgrNarrationPipOpts");
  if (!wrap) return;
  const on = !!(cb && cb.checked);
  wrap.hidden = !on;
  wrap.setAttribute("aria-hidden", on ? "false" : "true");
}

function syncHookInsertNarrationPipOptsVisibility() {
  const cb = $("hookInsertNarrationPip");
  const wrap = $("hookInsertNarrationPipOpts");
  if (!wrap) return;
  const on = !!(cb && cb.checked);
  wrap.hidden = !on;
  wrap.setAttribute("aria-hidden", on ? "false" : "true");
}

/** @returns {undefined|true|Record<string, unknown>} */
function collectHookLevelNarrationPipFromForm(checkboxId, prefix) {
  const cb = $(checkboxId);
  if (!cb || !cb.checked) return undefined;
  const sr = (
    $(`${prefix}NarrationPipSizeRatio`) &&
    String($(`${prefix}NarrationPipSizeRatio`).value || "")
  ).trim();
  const posEl = $(`${prefix}NarrationPipPosition`);
  const pos = posEl && posEl.value ? String(posEl.value).trim() : "";
  const iscale = (
    $(`${prefix}NarrationPipInnerScale`) &&
    String($(`${prefix}NarrationPipInnerScale`).value || "")
  ).trim();
  const ox = (
    $(`${prefix}NarrationPipOffsetX`) &&
    String($(`${prefix}NarrationPipOffsetX`).value || "")
  ).trim();
  const oy = (
    $(`${prefix}NarrationPipOffsetY`) &&
    String($(`${prefix}NarrationPipOffsetY`).value || "")
  ).trim();
  const vid = (
    $(`${prefix}NarrationPipVideo`) &&
    String($(`${prefix}NarrationPipVideo`).value || "")
  ).trim();

  const pip = {};
  if (sr !== "") {
    const n = parseFloat(sr);
    if (!Number.isNaN(n)) pip.size_ratio = n;
  }
  if (pos) pip.position = pos;
  if (iscale !== "") {
    const n = parseFloat(iscale);
    if (!Number.isNaN(n)) pip.inner_scale = n;
  }
  if (ox !== "") {
    const n = parseInt(ox, 10);
    if (!Number.isNaN(n)) pip.inner_offset_x = n;
  }
  if (oy !== "") {
    const n = parseInt(oy, 10);
    if (!Number.isNaN(n)) pip.inner_offset_y = n;
  }
  if (vid) pip.video = vid;

  if (Object.keys(pip).length === 0) return true;
  return pip;
}

function fillHooksDefaultsFormFromCfg() {
  updateHooksDefaultsCardVisibility();
  updateHotwordsDefaultsCardVisibility();
  updateBackgroundCardVisibility();
  fillHotwordsDefaultsFormFromCfg();
  const fontSizeEl = $("hooksDefaultsFontSize");
  const fontColorEl = $("hooksDefaultsFontColor");
  const yEl = $("hooksDefaultsY");
  const boxEl = $("hooksDefaultsBox");
  const boxColorEl = $("hooksDefaultsBoxColor");
  const borderWEl = $("hooksDefaultsBorderW");
  const durationSecEl = $("hooksDefaultsDurationSec");
  const hookFontEl = $("hooksDefaultsHookFont");
  const mediaFillCanvasEl = $("hooksDefaultsMediaFillCanvas");
  const mediaSizeScaleEl = $("hooksDefaultsMediaSizeScale");
  const muteVideoEl = $("hooksDefaultsMuteVideo");
  const lowVolumeEl = $("hooksDefaultsLowVolume");
  const mediaPlaybackSpeedEl = $("hooksDefaultsMediaPlaybackSpeed");
  const mixinTimelineEl = $("hooksDefaultsMixinTimeline");
  const clearHotwordsEl = $("hooksDefaultsClearHotwords");
  const clearHooksEl = $("hooksDefaultsClearHooks");
  const muteBgmEl = $("hooksDefaultsMuteBgm");
  const hookEnterDefEl = $("hooksDefaultsHookEnter");
  const hookExitDefEl = $("hooksDefaultsHookExit");
  const hookAnimDurDefEl = $("hooksDefaultsHookAnimDur");
  const sfxEnterBaseDefEl = $("hooksDefaultsSfxEnterBase");
  const sfxExitBaseDefEl = $("hooksDefaultsSfxExitBase");
  const sfxEnterDefEl = $("hooksDefaultsSfxEnter");
  const sfxExitDefEl = $("hooksDefaultsSfxExit");
  const sfxEnterGainDefEl = $("hooksDefaultsSfxEnterGainDb");
  const sfxExitGainDefEl = $("hooksDefaultsSfxExitGainDb");

  if (!fontSizeEl || !fontColorEl || !yEl || !boxEl || !boxColorEl || 
      !borderWEl || !durationSecEl || !hookFontEl || !mediaFillCanvasEl || !mediaSizeScaleEl || 
      !muteVideoEl || !lowVolumeEl || !mediaPlaybackSpeedEl || !mixinTimelineEl || 
      !clearHotwordsEl || !clearHooksEl || !muteBgmEl || !hookEnterDefEl || !hookExitDefEl || !hookAnimDurDefEl ||
      !sfxEnterBaseDefEl || !sfxExitBaseDefEl || !sfxEnterDefEl || !sfxExitDefEl || !sfxEnterGainDefEl || !sfxExitGainDefEl) return;

  if (!cfg || !cfg.hooks_defaults || typeof cfg.hooks_defaults !== "object") {
    fontSizeEl.value = "";
    fontColorEl.value = "";
    yEl.value = "";
    boxEl.checked = false;
    boxColorEl.value = "";
    borderWEl.value = "";
    durationSecEl.value = "";
    hookFontEl.value = "";
    mediaFillCanvasEl.checked = false;
    mediaSizeScaleEl.value = "";
    muteVideoEl.checked = true;
    lowVolumeEl.value = "";
    mediaPlaybackSpeedEl.value = "";
    mixinTimelineEl.checked = false;
    clearHotwordsEl.checked = false;
    clearHooksEl.checked = false;
    const spanNextDef0 = $("hooksDefaultsSpanNextScene");
    if (spanNextDef0) spanNextDef0.checked = false;
    muteBgmEl.checked = false;
    setHookMotionSelectValue(hookEnterDefEl, "none");
    setHookMotionSelectValue(hookExitDefEl, "none");
    hookAnimDurDefEl.value = "";
    sfxEnterBaseDefEl.value = "";
    sfxExitBaseDefEl.value = "";
    sfxEnterDefEl.value = "";
    sfxExitDefEl.value = "";
    sfxEnterGainDefEl.value = "";
    sfxExitGainDefEl.value = "";
    const pe = $("hooksDefaultsSfxEnter_picker");
    const px = $("hooksDefaultsSfxExit_picker");
    if (pe) pe.value = "";
    if (px) px.value = "";
    const hde0 = $("hooksDefaultsSfxEnterPathRow");
    const hdx0 = $("hooksDefaultsSfxExitPathRow");
    if (hde0) pathRowSetExplicitOff(hde0, false);
    if (hdx0) pathRowSetExplicitOff(hdx0, false);
    clearHooksDefaultsNarrationPipFields();
    return;
  }

  // 填充表单
  const defaults = cfg.hooks_defaults;
  if (typeof defaults === "object") {
    // 纯文案钩子默认
    fontSizeEl.value = defaults.font_size != null ? String(defaults.font_size) : "";
    fontColorEl.value = defaults.font_color != null ? String(defaults.font_color) : "";
    yEl.value = defaults.y != null ? String(defaults.y) : "";
    boxEl.checked = hookDrawtextBoxTruthy(defaults.box);
    boxColorEl.value = defaults.boxcolor != null ? String(defaults.boxcolor) : "";
    borderWEl.value = defaults.border_w != null ? String(defaults.border_w) : "";
    durationSecEl.value = defaults.duration_sec != null ? String(defaults.duration_sec) : "";
    hookFontEl.value = defaults.font != null ? String(defaults.font) : "";

    // 媒体钩子默认
    mediaFillCanvasEl.checked = !!defaults.media_fill_canvas;
    mediaSizeScaleEl.value = defaults.media_size?.scale != null ? String(defaults.media_size.scale) : "";
    muteVideoEl.checked = hookCfgPipelineFlag(defaults.mute_video);
    lowVolumeEl.value = defaults.low_volume != null ? String(defaults.low_volume) : "";
    mediaPlaybackSpeedEl.value = defaults.media_playback_speed != null ? String(defaults.media_playback_speed) : "";
    mixinTimelineEl.checked = !!defaults.is_mixin_timeline;
    clearHotwordsEl.checked = !!defaults.is_clear_before_hotwords;
    clearHooksEl.checked = !!defaults.is_clear_before_hooks;
    const spanNextDefEl = $("hooksDefaultsSpanNextScene");
    if (spanNextDefEl) spanNextDefEl.checked = !!defaults.span_next_scene;
    muteBgmEl.checked = hookCfgPipelineFlag(defaults.is_mute_bgm);

    setHookMotionSelectValue(hookEnterDefEl, hookMotionEnterFromCfg(defaults));
    setHookMotionSelectValue(hookExitDefEl, hookMotionExitFromCfg(defaults));
    const had = defaults.hook_anim_duration_sec;
    hookAnimDurDefEl.value =
      had != null && had !== "" && !Number.isNaN(Number(had)) ? String(had) : "";

    applyHookSfxPathToBaseRelInputs(
      hookSfxEnterPathFromCfg(defaults),
      "hooksDefaultsSfxEnterBase",
      "hooksDefaultsSfxEnter"
    );
    applyHookSfxPathToBaseRelInputs(
      hookSfxExitPathFromCfg(defaults),
      "hooksDefaultsSfxExitBase",
      "hooksDefaultsSfxExit"
    );
    const hde = $("hooksDefaultsSfxEnterPathRow");
    const hdx = $("hooksDefaultsSfxExitPathRow");
    if (hde) {
      pathRowSetExplicitOff(
        hde,
        Object.prototype.hasOwnProperty.call(defaults, "sfx_enter") &&
          defaults.sfx_enter == null
      );
    }
    if (hdx) {
      pathRowSetExplicitOff(
        hdx,
        Object.prototype.hasOwnProperty.call(defaults, "sfx_exit") &&
          defaults.sfx_exit == null
      );
    }
    sfxEnterGainDefEl.value = hookSfxGainFromCfg(defaults, "enter");
    sfxExitGainDefEl.value = hookSfxGainFromCfg(defaults, "exit");

    applyHooksDefaultsNarrationPipFromCfg(defaults);
  }
}

function collectHooksDefaultsIntoCfg() {
  if (!cfg) return;
  
  const fontSizeEl = $("hooksDefaultsFontSize");
  const fontColorEl = $("hooksDefaultsFontColor");
  const yEl = $("hooksDefaultsY");
  const boxEl = $("hooksDefaultsBox");
  const boxColorEl = $("hooksDefaultsBoxColor");
  const borderWEl = $("hooksDefaultsBorderW");
  const durationSecEl = $("hooksDefaultsDurationSec");
  const hookFontEl = $("hooksDefaultsHookFont");
  const mediaFillCanvasEl = $("hooksDefaultsMediaFillCanvas");
  const mediaSizeScaleEl = $("hooksDefaultsMediaSizeScale");
  const muteVideoEl = $("hooksDefaultsMuteVideo");
  const lowVolumeEl = $("hooksDefaultsLowVolume");
  const mediaPlaybackSpeedEl = $("hooksDefaultsMediaPlaybackSpeed");
  const mixinTimelineEl = $("hooksDefaultsMixinTimeline");
  const clearHotwordsEl = $("hooksDefaultsClearHotwords");
  const clearHooksEl = $("hooksDefaultsClearHooks");
  const muteBgmEl = $("hooksDefaultsMuteBgm");
  const hookEnterDefEl = $("hooksDefaultsHookEnter");
  const hookExitDefEl = $("hooksDefaultsHookExit");
  const hookAnimDurDefEl = $("hooksDefaultsHookAnimDur");
  const sfxEnterBaseDefEl = $("hooksDefaultsSfxEnterBase");
  const sfxExitBaseDefEl = $("hooksDefaultsSfxExitBase");
  const sfxEnterDefEl = $("hooksDefaultsSfxEnter");
  const sfxExitDefEl = $("hooksDefaultsSfxExit");
  const sfxEnterGainDefEl = $("hooksDefaultsSfxEnterGainDb");
  const sfxExitGainDefEl = $("hooksDefaultsSfxExitGainDb");

  if (!fontSizeEl || !fontColorEl || !yEl || !boxEl || !boxColorEl || 
      !borderWEl || !durationSecEl || !hookFontEl || !mediaFillCanvasEl || !mediaSizeScaleEl || 
      !muteVideoEl || !lowVolumeEl || !mediaPlaybackSpeedEl || !mixinTimelineEl || 
      !clearHotwordsEl || !clearHooksEl || !muteBgmEl || !hookEnterDefEl || !hookExitDefEl || !hookAnimDurDefEl ||
      !sfxEnterBaseDefEl || !sfxExitBaseDefEl || !sfxEnterDefEl || !sfxExitDefEl || !sfxEnterGainDefEl || !sfxExitGainDefEl) return;

  const defaults = {};

  // 纯文案钩子默认
  if (fontSizeEl.value.trim()) defaults.font_size = parseFloat(fontSizeEl.value);
  if (fontColorEl.value.trim()) defaults.font_color = fontColorEl.value.trim();
  if (yEl.value.trim()) defaults.y = yEl.value.trim();
  if (boxEl.checked) defaults.box = true;
  if (boxColorEl.value.trim()) defaults.boxcolor = boxColorEl.value.trim();
  if (borderWEl.value.trim()) defaults.border_w = parseInt(borderWEl.value);
  if (durationSecEl.value.trim()) defaults.duration_sec = parseFloat(durationSecEl.value);
  if (hookFontEl.value.trim()) defaults.font = hookFontEl.value.trim();

  // 媒体钩子默认（未勾选须显式 false，否则与根级 true 合并后会吞掉子项 media_size）
  defaults.media_fill_canvas = !!mediaFillCanvasEl.checked;
  if (mediaSizeScaleEl.value.trim()) {
    const scale = parseFloat(mediaSizeScaleEl.value);
    if (!isNaN(scale)) {
      defaults.media_size = { scale };
    }
  }
  defaults.mute_video = !!muteVideoEl.checked;
  if (lowVolumeEl.value.trim()) {
    const vol = parseFloat(lowVolumeEl.value);
    if (!isNaN(vol) && vol >= 0 && vol <= 1) {
      defaults.low_volume = vol;
    }
  }
  if (mediaPlaybackSpeedEl.value.trim()) {
    const speed = parseFloat(mediaPlaybackSpeedEl.value);
    if (!isNaN(speed) && speed > 0) {
      defaults.media_playback_speed = speed;
    }
  }
  defaults.is_mixin_timeline = !!mixinTimelineEl.checked;
  defaults.is_clear_before_hotwords = !!clearHotwordsEl.checked;
  defaults.is_clear_before_hooks = !!clearHooksEl.checked;
  const spanNextDefEl = $("hooksDefaultsSpanNextScene");
  if (spanNextDefEl) defaults.span_next_scene = !!spanNextDefEl.checked;
  defaults.is_mute_bgm = !!muteBgmEl.checked;

  const hEn = hookMotionReadSelect(hookEnterDefEl);
  const hEx = hookMotionReadSelect(hookExitDefEl);
  const hDurRaw = String(hookAnimDurDefEl.value || "").trim();
  if (hEn) defaults.hook_enter = hEn;
  if (hEx) defaults.hook_exit = hEx;
  if (hDurRaw !== "") {
    const n = parseFloat(hDurRaw);
    if (!Number.isNaN(n)) defaults.hook_anim_duration_sec = n;
  }

  applyHookSfxToCfgObject(defaults, {
    sfxEnterBase: "hooksDefaultsSfxEnterBase",
    sfxExitBase: "hooksDefaultsSfxExitBase",
    enter: "hooksDefaultsSfxEnter",
    exit: "hooksDefaultsSfxExit",
    enterGain: "hooksDefaultsSfxEnterGainDb",
    exitGain: "hooksDefaultsSfxExitGainDb",
    sfxEnterRowId: "hooksDefaultsSfxEnterPathRow",
    sfxExitRowId: "hooksDefaultsSfxExitPathRow",
  });

  collectHooksDefaultsNarrationPipInto(defaults);

  cfg.hooks_defaults = defaults;
}

function fillHotwordsDefaultsFormFromCfg() {
  const es = $("hotwordsDefaultsEmphasisScale");
  const ebp = $("hotwordsDefaultsEmphasisBoostPx");
  const ink = $("hotwordsDefaultsInkColor");
  const ip = $("hotwordsDefaultsInkProgress");
  const ipd = $("hotwordsDefaultsInkProgressDurSec");
  const sfxBase = $("hotwordsDefaultsSfxBase");
  const sfxIn = $("hotwordsDefaultsSfx");
  const sfxG = $("hotwordsDefaultsSfxGainDb");
  const sfxM = $("hotwordsDefaultsSfxMaxDurSec");
  const ex = $("hotwordsDefaultsExtraJson");
  const pk = $("hotwordsDefaultsSfx_picker");
  if (
    !es ||
    !ebp ||
    !ink ||
    !ip ||
    !ipd ||
    !sfxBase ||
    !sfxIn ||
    !sfxG ||
    !sfxM ||
    !ex
  )
    return;

  if (!cfg) {
    es.value = "";
    ebp.value = "";
    ink.value = "";
    ip.value = "";
    ipd.value = "";
    sfxBase.value = "";
    sfxIn.value = "";
    sfxG.value = "";
    sfxM.value = "";
    ex.value = "";
    const sfxR0 = $("hotwordsDefaultsSfxPathRow");
    if (sfxR0) pathRowSetExplicitOff(sfxR0, false);
    if (pk) pk.value = "";
    return;
  }

  const d =
    cfg.hotwords_defaults &&
    typeof cfg.hotwords_defaults === "object" &&
    !Array.isArray(cfg.hotwords_defaults)
      ? cfg.hotwords_defaults
      : {};

  es.value =
    d.emphasis_scale != null && d.emphasis_scale !== ""
      ? String(d.emphasis_scale)
      : "";
  ebp.value =
    d.emphasis_boost_px != null && d.emphasis_boost_px !== ""
      ? String(d.emphasis_boost_px)
      : "";
  ink.value = d.ink_color != null ? String(d.ink_color) : "";
  const prog =
    d.ink_progress != null && String(d.ink_progress).trim() !== ""
      ? String(d.ink_progress).trim()
      : "";
  ip.value = ["karaoke", "smooth"].includes(prog) ? prog : "";
  ipd.value =
    d.ink_progress_duration_sec != null && d.ink_progress_duration_sec !== ""
      ? String(d.ink_progress_duration_sec)
      : "";

  const sfxRowEl = $("hotwordsDefaultsSfxPathRow");
  if (Object.prototype.hasOwnProperty.call(d, "sfx") && d.sfx == null) {
    sfxBase.value = "";
    sfxIn.value = "";
    if (sfxRowEl) pathRowSetExplicitOff(sfxRowEl, true);
  } else if (d.sfx != null && String(d.sfx).trim()) {
    const { base, rel } = splitMediaPathForForm(
      String(d.sfx).trim(),
      getHotwordsDefaultsSfxBaseFromUi
    );
    sfxBase.value = base;
    sfxIn.value = rel;
    if (sfxRowEl) pathRowSetExplicitOff(sfxRowEl, false);
  } else {
    sfxBase.value = "";
    sfxIn.value = "";
    if (sfxRowEl) pathRowSetExplicitOff(sfxRowEl, false);
  }
  sfxG.value =
    d.sfx_gain_db != null && d.sfx_gain_db !== ""
      ? String(d.sfx_gain_db)
      : "";
  sfxM.value =
    d.sfx_max_duration_sec != null && d.sfx_max_duration_sec !== ""
      ? String(d.sfx_max_duration_sec)
      : "";
  if (pk) pk.value = "";

  const rest = {};
  for (const [k, v] of Object.entries(d)) {
    if (HW_HOTWORDS_DEFAULTS_MANAGED.has(k)) continue;
    rest[k] = v;
  }
  ex.value =
    Object.keys(rest).length > 0 ? JSON.stringify(rest, null, 2) + "\n" : "";
}

function collectHotwordsDefaultsIntoCfg() {
  if (!cfg) return;
  const es = $("hotwordsDefaultsEmphasisScale");
  const ebp = $("hotwordsDefaultsEmphasisBoostPx");
  const ink = $("hotwordsDefaultsInkColor");
  const ip = $("hotwordsDefaultsInkProgress");
  const ipd = $("hotwordsDefaultsInkProgressDurSec");
  const sfxBase = $("hotwordsDefaultsSfxBase");
  const sfxIn = $("hotwordsDefaultsSfx");
  const sfxG = $("hotwordsDefaultsSfxGainDb");
  const sfxM = $("hotwordsDefaultsSfxMaxDurSec");
  const ex = $("hotwordsDefaultsExtraJson");
  if (
    !es ||
    !ebp ||
    !ink ||
    !ip ||
    !ipd ||
    !sfxBase ||
    !sfxIn ||
    !sfxG ||
    !sfxM ||
    !ex
  )
    return;

  let extra = {};
  const rawEx = String(ex.value || "").trim();
  if (rawEx) {
    let parsed;
    try {
      parsed = JSON.parse(rawEx);
    } catch (e) {
      throw new Error("热词默认「其他字段」JSON 无效：" + (e && e.message));
    }
    if (
      typeof parsed !== "object" ||
      parsed === null ||
      Array.isArray(parsed)
    ) {
      throw new Error("热词默认「其他字段」须为 JSON 对象");
    }
    extra = { ...parsed };
  }
  for (const k of HW_HOTWORDS_DEFAULTS_MANAGED) delete extra[k];

  const out = { ...extra };

  const esRaw = String(es.value || "").trim();
  if (esRaw !== "") {
    const n = parseFloat(esRaw);
    if (!Number.isNaN(n)) out.emphasis_scale = n;
  } else delete out.emphasis_scale;

  const ebpRaw = String(ebp.value || "").trim();
  if (ebpRaw !== "") {
    const n = parseFloat(ebpRaw);
    if (!Number.isNaN(n)) out.emphasis_boost_px = n;
  } else delete out.emphasis_boost_px;

  const inkRaw = String(ink.value || "").trim();
  if (inkRaw) out.ink_color = inkRaw;
  else delete out.ink_color;

  const ipRaw = String(ip.value || "").trim();
  if (ipRaw === "karaoke" || ipRaw === "smooth") out.ink_progress = ipRaw;
  else delete out.ink_progress;

  const ipdRaw = String(ipd.value || "").trim();
  if (ipdRaw !== "") {
    const n = parseFloat(ipdRaw);
    if (!Number.isNaN(n)) out.ink_progress_duration_sec = n;
  } else delete out.ink_progress_duration_sec;

  const sfxRel = String(sfxIn.value || "").trim();
  const sfxPathRow = $("hotwordsDefaultsSfxPathRow");
  if (sfxPathRow && pathRowIsExplicitOff(sfxPathRow)) {
    out.sfx = null;
  } else if (sfxRel) {
    out.sfx = materialJoin(getHotwordsDefaultsSfxBaseFromUi(), sfxRel);
  } else delete out.sfx;

  const sfxGRaw = String(sfxG.value || "").trim();
  if (sfxGRaw !== "") {
    const n = parseFloat(sfxGRaw);
    if (!Number.isNaN(n)) out.sfx_gain_db = n;
  } else delete out.sfx_gain_db;

  const sfxMRaw = String(sfxM.value || "").trim();
  if (sfxMRaw !== "") {
    const n = parseFloat(sfxMRaw);
    if (!Number.isNaN(n)) out.sfx_max_duration_sec = n;
  } else delete out.sfx_max_duration_sec;

  if (Object.keys(out).length === 0) delete cfg.hotwords_defaults;
  else cfg.hotwords_defaults = out;
}

function fillSceneTitleFormFromCfg() {
  updateSceneTitleCardVisibility();
  const enabled = $("sceneTitleEnabled");
  const text = $("sceneTitleText");
  const lab = $("sceneTitleSceneHint");
  if (!enabled || !text) return;
  if (!cfg || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    enabled.checked = false;
    text.value = "";
    if (lab) lab.textContent = "";
    syncSceneTitleTextareaDisabled();
    return;
  }
  let i = selectedSceneIdx;
  if (i < 0 || i >= cfg.scenes.length) i = 0;
  const sc = cfg.scenes[i];
  if (lab) {
    lab.textContent =
      "当前分镜：第 " + (i + 1) + " / 共 " + cfg.scenes.length + " 镜（与「当前编辑」一致）";
  }
  const st = sc && sc.scene_title;
  if (st && typeof st === "object") {
    enabled.checked = true;
    text.value = st.text != null ? String(st.text) : "";
  } else {
    enabled.checked = false;
    text.value = "";
  }
  syncSceneTitleTextareaDisabled();
}

/** 将「分镜标题」卡片写入当前选中分镜的 `scene_title`（就地合并，保留 JSON 里其它键）。 */
function collectSceneTitleIntoCfg() {
  const enabled = $("sceneTitleEnabled");
  const textEl = $("sceneTitleText");
  if (!enabled || !textEl || !cfg || !Array.isArray(cfg.scenes)) return;
  const i = selectedSceneIdx;
  if (i < 0 || i >= cfg.scenes.length) return;
  const o = cfg.scenes[i];
  if (!o || typeof o !== "object") return;
  if (!enabled.checked) {
    delete o.scene_title;
    return;
  }
  const raw = String(textEl.value || "").trim();
  if (!raw) {
    delete o.scene_title;
    return;
  }
  const prev =
    o.scene_title && typeof o.scene_title === "object" ? { ...o.scene_title } : {};
  prev.text = raw;
  o.scene_title = prev;
}

/**
 * 分镜 `bgm_segment`：本镜 bed 覆盖根级 `bgm.global`（路径有效时）；见 pipeline_07 `parse_scene_bgm_segment`。
 */
function applySceneBgmSegmentFromInputs(o, row) {
  if (!o || !row) return;
  const pathRow = row.querySelector(".scene-bgm-path-row");
  const explicitOff = pathRow && pathRowIsExplicitOff(pathRow);
  const baseEl = row.querySelector("input.scene-bgm-mat-base");
  const pathEl = row.querySelector("input.scene-bgm-path");
  const base =
    baseEl && baseEl.value != null ? trimMaterialSlashes(baseEl.value) : "";
  const rel =
    pathEl && pathEl.value != null ? trimMaterialSlashes(pathEl.value) : "";
  const fullPath = materialJoin(base, rel);
  if (!fullPath && !explicitOff) {
    delete o.bgm_segment;
    return;
  }
  const seg = {};
  if (explicitOff && !fullPath) {
    seg.path = null;
  } else {
    seg.path = fullPath;
  }
  const gainEl = row.querySelector("input.scene-bgm-gain");
  if (gainEl && gainEl.value !== "") {
    const g = parseFloat(gainEl.value);
    if (!Number.isNaN(g)) seg.gain_db = g;
  }
  const loopEl = row.querySelector("input.scene-bgm-loop");
  if (loopEl && !loopEl.checked) seg.loop = false;
  const xfIn = row.querySelector("input.scene-bgm-xfade-in");
  const xfOut = row.querySelector("input.scene-bgm-xfade-out");
  const xfAl = row.querySelector("input.scene-bgm-xfade");
  if (xfIn && xfIn.value !== "") {
    const v = parseFloat(xfIn.value);
    if (!Number.isNaN(v)) seg.crossfade_in_sec = v;
  }
  if (xfOut && xfOut.value !== "") {
    const v = parseFloat(xfOut.value);
    if (!Number.isNaN(v)) seg.crossfade_out_sec = v;
  }
  if (xfAl && xfAl.value !== "") {
    const v = parseFloat(xfAl.value);
    if (!Number.isNaN(v)) seg.crossfade_sec = v;
  }
  o.bgm_segment = seg;
}

/**
 * 在仅改动了内存中 `cfg.scenes[i].text` 时，把口播框内容与之一致，否则 `persistTemplate` 里
 * 的 `collectCurrentSceneFromEditor` 仍会从 textarea 把旧正文写回（参见 commitHookDelete 注释）。
 */
function syncSceneTextareaFromCfgText(sceneIdx) {
  if (!cfg || sceneIdx < 0 || sceneIdx >= cfg.scenes.length) return;
  const row = document.querySelector("#sceneEditor .scene-row");
  if (!row || String(row.dataset.index || "") !== String(sceneIdx)) return;
  const sc = cfg.scenes[sceneIdx];
  const ta = row.querySelector("textarea.scene-text");
  if (!ta || !sc) return;
  const want = sc.text != null ? String(sc.text) : "";
  ta.value = want;
  ta.dispatchEvent(new Event("input", { bubbles: true }));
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

/**
 * 仅从后向前批量插入钩子后，正文中 hook id 常为「先见 hook_5 后见 hook_1」；
 * 将 **阅读顺序首轮出现**的 id 重排为 hook_1、hook_2…并同步改写 scenes[].hooks 下对应条目键。
 */
function orderedUniqueHookIdsByReading(sceneText) {
  const out = [];
  const seen = new Set();
  const re = /<hook\s+id\s*=\s*['"]([^'"]+)['"]\s*>/gi;
  let m;
  const body = sceneText != null ? String(sceneText) : "";
  while ((m = re.exec(body)) !== null) {
    const id = m[1].trim();
    if (!id || seen.has(id)) continue;
    seen.add(id);
    out.push(id);
  }
  return out;
}

/** 正文里包含偏移 ``pos``（落在 `<hook`…`</hook>` 内或边界）的那一块钩子为第几个（0-based）；找不到返回 -1 */
function hookBlockIndexContainingPos(sceneText, pos) {
  const p = typeof pos === "number" ? pos : -1;
  const body = sceneText != null ? String(sceneText) : "";
  if (p < 0 || !body) return -1;
  const re = /<hook\s+id\s*=\s*['"]([^'"]+)['"]\s*>[\s\S]*?<\/hook\s*>/gi;
  let m;
  let i = 0;
  while ((m = re.exec(body)) !== null) {
    const end = m.index + m[0].length;
    if (p >= m.index && p < end) return i;
    i += 1;
  }
  return -1;
}

/** 第 ``nZeroBased`` 个（0-based）`<hook>…</hook>` 整块之后的字符偏移；找不到返回 -1 */
function hookFullBlockEndAfterNth(sceneText, nZeroBased) {
  const body = sceneText != null ? String(sceneText) : "";
  const re = /<hook\s+id\s*=\s*['"]([^'"]+)['"]\s*>[\s\S]*?<\/hook\s*>/gi;
  let m;
  let i = 0;
  while ((m = re.exec(body)) !== null) {
    if (i === nZeroBased) return m.index + m[0].length;
    i += 1;
  }
  return -1;
}

/** @returns {{ text: string, hooks: object }} */
function remapSceneHooksToReadingOrderIds(sceneText, hooksObj) {
  const textIn = sceneText != null ? String(sceneText) : "";
  const orderedIds = orderedUniqueHookIdsByReading(textIn);
  if (!orderedIds.length) {
    return { text: textIn, hooks: hooksObj };
  }
  let needRemap = false;
  for (let i = 0; i < orderedIds.length; i++) {
    if (orderedIds[i] !== `hook_${i + 1}`) {
      needRemap = true;
      break;
    }
  }
  if (!needRemap) {
    return { text: textIn, hooks: hooksObj };
  }
  /** @type {Record<string, string>} */
  const idMap = {};
  for (let i = 0; i < orderedIds.length; i++) {
    idMap[orderedIds[i]] = `hook_${i + 1}`;
  }
  const newText = textIn.replace(
    /(<hook\s+id\s*=\s*)(["'])([^"']+)(\2)/gi,
    (_, pre, quote, oid, qq) => {
      const nid = idMap[String(oid).trim()];
      return nid ? pre + quote + nid + qq : pre + quote + oid + qq;
    },
  );

  const src = hooksObj && typeof hooksObj === "object" ? hooksObj : {};
  const appearing = new Set(orderedIds);
  const out = {};
  for (const [k, v] of Object.entries(src)) {
    if (appearing.has(k)) continue;
    out[k] = v;
  }
  for (let i = 0; i < orderedIds.length; i++) {
    const oid = orderedIds[i];
    const nid = idMap[oid];
    const v = src[oid];
    if (
      nid &&
      v != null &&
      typeof v === "object" &&
      !Array.isArray(v)
    ) {
      out[nid] = { ...v };
    }
  }
  return { text: newText, hooks: out };
}

/** 与 pipeline `_merged_hook_cfg_for_id` 一致：顶层标量 + 每 id 对象合并。 */
function getMergedHookCfg(sceneIdx, hid) {
  const root =
    cfg && cfg.hooks_defaults && typeof cfg.hooks_defaults === "object"
      ? cfg.hooks_defaults
      : null;
  const sc = cfg && cfg.scenes[sceneIdx];
  const hooks =
    sc && sc.hooks && typeof sc.hooks === "object" ? sc.hooks : null;
  const hidv = String(hid || "");
  const scalarOf = (o) => {
    if (!o || typeof o !== "object") return {};
    const out = {};
    for (const [k, v] of Object.entries(o)) {
      if (v != null && typeof v === "object" && !Array.isArray(v)) continue;
      out[k] = v;
    }
    return out;
  };
  const perOf = (o, id) => {
    if (!o || typeof o !== "object") return {};
    const inner = o[id];
    return inner != null && typeof inner === "object" && !Array.isArray(inner)
      ? { ...inner }
      : {};
  };
  const rg = scalarOf(root);
  const rp = perOf(root, hidv);
  const sg = scalarOf(hooks);
  const sp = perOf(hooks, hidv);
  return { ...rg, ...rp, ...sg, ...sp };
}

/** 口播人物左右分栏叠字板式（与 `hook_lr_layout.py` 一致）。 */
const HOOK_LR_LAYOUT_PRESET_IDS = [
  "lr_big_emphasis",
  "lr_segmented",
  "lr_grouped_points",
  "lr_contrast",
  "lr_steps",
  "lr_summary",
];

const HOOK_LR_LAYOUT_COPY_DEMOS = {
  "": {
    text: "单条重点文案",
    hint: "经典单条：直接写要显示的一句话或多行。",
  },
  lr_big_emphasis: {
    text: "核心观点\n非常重要||一定要\n记住这点",
    hint: "样式1：左右两栏都是同级大字，适合短句强强调。",
  },
  lr_segmented: {
    text: "第一部分\n为什么\n这个问题\n很重要||第二部分\n如何\n解决这个\n问题",
    hint: "样式2：每栏第 1 行是小标题小字，后面 3 行是主体大字。",
  },
  lr_grouped_points: {
    text: "关键要点\n认知层面\n方法层面\n应用层面||记住这\n重点一\n重点二\n重点三",
    hint: "样式3：每栏第 1 行是标题大字，后面是较小列表并自动编号。",
  },
  lr_contrast: {
    text: "错误做法\n效率低\n结果差\n很被动||正确做法\n效率高\n结果好\n更主动",
    hint: "样式4：第 1 行是对比标签中号字，后面 3 行是对比主体大字。",
  },
  lr_steps: {
    text: "明确目标\n制定计划\n执行落地\n复盘优化||四步搞定\n轻松解决\n复杂问题",
    hint: "样式5：左侧步骤是中号字并自动加 01/02，右侧结论是大字。",
  },
  lr_summary: {
    text: "总结来说\n这三个\n关键点||理解底层逻辑\n掌握核心方法\n持续刻意练习",
    hint: "样式6：左侧总结是大字，右侧 3 条要点是中号列表并自动编号。",
  },
};

function hookLrPresetRadioName(prefix) {
  return prefix === "hookMgr" ? "hookMgrLrPreset" : "hookInsertLrPreset";
}

function normalizeHookLrLayoutPresetId(raw) {
  const s = String(raw || "")
    .trim()
    .toLowerCase()
    .replace(/-/g, "_");
  if (!s || s === "none" || s === "off") return "";
  const aliases = {
    style1: "lr_big_emphasis",
    style2: "lr_segmented",
    style3: "lr_grouped_points",
    style4: "lr_contrast",
    style5: "lr_steps",
    style6: "lr_summary",
  };
  if (aliases[s]) return aliases[s];
  return HOOK_LR_LAYOUT_PRESET_IDS.includes(s) ? s : "";
}

function getHookLrPresetFromForm(prefix) {
  const name = hookLrPresetRadioName(prefix);
  const el = document.querySelector(`input[name="${name}"]:checked`);
  return normalizeHookLrLayoutPresetId(el && el.value);
}

function setHookLrPresetOnForm(prefix, presetId) {
  const name = hookLrPresetRadioName(prefix);
  const val = normalizeHookLrLayoutPresetId(presetId) || "";
  document.querySelectorAll(`input[name="${name}"]`).forEach((inp) => {
    inp.checked = String(inp.value) === val;
  });
  syncHookLrLayoutFormUI(prefix);
}

function syncHookLrLayoutFormUI(prefix) {
  const pk = getHookLrPresetFromForm(prefix);
  const isClassic = !pk;
  const blockId = prefix === "hookMgr" ? "hookMgrBlockText" : "hookInsertBlockText";
  const block = $(blockId);
  if (block) {
    block.querySelectorAll(".hook-lr-classic-only").forEach((el) => {
      el.hidden = !isClassic;
      el.setAttribute("aria-hidden", isClassic ? "false" : "true");
    });
  }
  const adv = $(`${prefix}LrDrawtextAdvanced`);
  if (adv && !isClassic) adv.open = false;
  syncHookLrCopyDemo(prefix);
}

function syncHookLrCopyDemo(prefix) {
  const pk = getHookLrPresetFromForm(prefix);
  const demo = HOOK_LR_LAYOUT_COPY_DEMOS[pk] || HOOK_LR_LAYOUT_COPY_DEMOS[""];
  const textEl = $(`${prefix}LrCopyDemoText`);
  const hintEl = $(`${prefix}LrCopyDemoHint`);
  if (textEl) textEl.textContent = demo.text;
  if (hintEl) hintEl.textContent = demo.hint;
}

function fillHookLrCopyDemo(prefix) {
  const pk = getHookLrPresetFromForm(prefix);
  const demo = HOOK_LR_LAYOUT_COPY_DEMOS[pk] || HOOK_LR_LAYOUT_COPY_DEMOS[""];
  const target = $(hookOverlayTextInputId(prefix));
  if (!target) return;
  target.value = demo.text;
  target.dispatchEvent(new Event("input", { bubbles: true }));
  target.focus();
}

function applyHookLrLayoutFieldsToCfg(o, prefix) {
  const pk = getHookLrPresetFromForm(prefix);
  if (pk) {
    o.hook_lr_layout_preset = pk;
    delete o.font_size;
    delete o.font_color;
    delete o.border_w;
    delete o.x;
    delete o.y;
    delete o.box;
    delete o.boxcolor;
    delete o.boxborderw;
  } else {
    delete o.hook_lr_layout_preset;
  }
}

function hookOverlayTextInputId(prefix) {
  return prefix === "hookMgr" ? "hookMgrOverlayText" : "hookInsertOverlayText";
}

function hookInnerNameInputId(prefix) {
  return prefix === "hookMgr" ? "hookMgrInnerName" : "hookInsertInnerName";
}

function getHookOverlayTextFromForm(prefix) {
  const el = $(hookOverlayTextInputId(prefix));
  return el ? String(el.value || "").trim() : "";
}

/** 写入 hooks 配置：有叠层文案则写 text，空则删除键（管线可回退钩内名称）。 */
function applyHookOverlayTextToCfg(o, prefix) {
  const ov = getHookOverlayTextFromForm(prefix);
  if (ov) o.text = ov;
  else delete o.text;
}

/** 更新分镜口播正文中某 hook 的沟内名称。 */
function setHookInnerNameInSceneText(sceneIdx, hid, innerName) {
  if (!cfg || sceneIdx < 0 || !hid) return false;
  const esc = escapeRegExp(hid);
  const re = new RegExp(
    `(<hook\\s+id\\s*=\\s*['"])${esc}(['"]\\s*>)([\\s\\S]*?)(<\\/hook\\s*>)`,
    "i"
  );
  const replaceOne = (raw) => {
    const text = String(raw ?? "");
    if (!re.test(text)) return text;
    let replaced = false;
    return text.replace(re, (m, a, b, _old, c) => {
      if (replaced) return m;
      replaced = true;
      return `${a}${hid}${b}${innerName}${c}`;
    });
  };
  const row = document.querySelector("#sceneEditor .scene-row");
  if (row && String(row.dataset.index || "") === String(sceneIdx)) {
    const ta = row.querySelector("textarea.scene-text");
    if (ta) ta.value = replaceOne(ta.value);
  }
  const sc = cfg.scenes[sceneIdx];
  if (sc) sc.text = replaceOne(sc.text != null ? String(sc.text) : "");
  return true;
}

function bindHookLrPresetGrid(prefix) {
  const name = hookLrPresetRadioName(prefix);
  document.querySelectorAll(`input[name="${name}"]`).forEach((inp) => {
    if (inp.dataset.hookLrBound === "1") return;
    inp.dataset.hookLrBound = "1";
    inp.tabIndex = -1;
    inp.addEventListener("change", () => {
      const body = inp.closest(".hw-dlg-body");
      const prevTop = body ? body.scrollTop : null;
      syncHookLrLayoutFormUI(prefix);
      if (body && prevTop != null) {
        requestAnimationFrame(() => {
          body.scrollTop = prevTop;
        });
      }
    });
  });
}

function bindHookLrCopyDemoButtons() {
  document.querySelectorAll("[data-hook-lr-fill-demo]").forEach((btn) => {
    if (btn.dataset.hookLrFillBound === "1") return;
    btn.dataset.hookLrFillBound = "1";
    btn.addEventListener("click", () => {
      fillHookLrCopyDemo(btn.dataset.hookLrFillDemo || "");
    });
  });
}

/** 钩子 drawtext 是否画 box（与 pipeline `_hook_drawtext_use_box` 一致：仅显式真为开）。 */
function hookDrawtextBoxTruthy(v) {
  if (v === true || v === 1) return true;
  if (v === false || v === 0 || v === null || v === undefined) return false;
  if (typeof v === "string") return /^(1|true|yes|on)$/i.test(v.trim());
  return false;
}

/** 与 pipeline `_hook_is_clear_before_hotwords_flag` / `_hook_is_clear_before_hooks_flag` 一致。 */
function hookCfgPipelineFlag(v) {
  if (v === true) return true;
  if (v === false || v === null || v === undefined) return false;
  if (typeof v === "number") return v !== 0;
  if (typeof v === "string") return /^(1|true|yes|on)$/i.test(v.trim());
  return false;
}

/** 本分镜 `scenes[i].hooks[id]`（管理窗展示本条 JSON，不掺 hooks_defaults）。 */
function getPerHookCfg(sceneIdx, hid) {
  if (!cfg || sceneIdx < 0) return {};
  const sc = cfg.scenes[sceneIdx];
  const h = sc && sc.hooks && sc.hooks[hid];
  return h && typeof h === "object" && !Array.isArray(h) ? { ...h } : {};
}

function perHookHasKey(per, key) {
  return !!(per && Object.prototype.hasOwnProperty.call(per, key));
}

function perHookFormBool(per, key) {
  if (!perHookHasKey(per, key)) return false;
  return hookCfgPipelineFlag(per[key]);
}

function perHookFormNumberStr(per, key) {
  if (!perHookHasKey(per, key)) return "";
  const x = per[key];
  return x != null && x !== "" && !Number.isNaN(Number(x)) ? String(x) : "";
}

function perHookFormStr(per, key) {
  if (!perHookHasKey(per, key)) return "";
  return per[key] != null ? String(per[key]) : "";
}

/** 管理窗「保留 BGM」：仅本条显式 `is_mute_bgm: false` 时勾选。 */
function perHookKeepBgmChecked(per) {
  return perHookHasKey(per, "is_mute_bgm") && per.is_mute_bgm === false;
}

/** 与 pipeline `_hook_media_fill_canvas` 展示：本条显式键优先，否则有素材且无 media_size 小框时默认铺满。 */
function perHookMediaFillCanvasChecked(per) {
  if (perHookHasKey(per, "media_fill_canvas")) {
    return hookCfgPipelineFlag(per.media_fill_canvas);
  }
  const ms =
    per.media_size && typeof per.media_size === "object" ? per.media_size : {};
  if (Object.keys(ms).length > 0) return false;
  const vk = (x) => x != null && String(x).trim() !== "";
  return !!(
    vk(per.video) ||
    vk(per.path) ||
    vk(per.image) ||
    vk(per.img)
  );
}

/** 与 `scripts/render/hook_overlay_motion.py` 中预设 id 一致（供 Web 下拉框）。 */
const HOOK_MOTION_PRESET_ENTRIES = [
  ["none", "无"],
  ["fade_in", "淡入"],
  ["fade_out", "淡出（离场渐隐）"],
  ["slide_up", "上滑入 / 下滑出"],
  ["slide_down", "下滑入 / 上滑出"],
  ["slide_left", "左滑入 / 右滑出"],
  ["slide_right", "右滑入 / 左滑出"],
  ["slide_up_light", "上滑入（轻）"],
  ["slide_down_light", "下滑入（轻）"],
  ["slide_left_light", "左滑入（轻）"],
  ["slide_right_light", "右滑入（轻）"],
  ["slide_up_wide", "上滑入（幅度大）"],
  ["slide_down_wide", "下滑入（幅度大）"],
  ["slide_left_wide", "左滑入（幅度大）"],
  ["slide_right_wide", "右滑入（幅度大）"],
  ["zoom_in", "缩放弹入（媒体为主）"],
  ["zoom_out", "缩小离场（媒体缩放 / 文字淡出）"],
  ["pop_in", "弹入"],
  ["pop_in_soft", "轻弹入"],
  ["pop_in_strong", "强弹入"],
  ["pop_out", "弹出（离场）"],
  ["pop_out_soft", "轻弹出（离场）"],
  ["pop_out_strong", "强弹出（离场）"],
  ["paste", "贴纸落下"],
  ["paste_soft", "轻贴纸落下"],
];

function ensureHookMotionSelectOptions(el) {
  if (!el || el.getAttribute("data-hook-motion-options") === "1") return;
  el.setAttribute("data-hook-motion-options", "1");
  el.innerHTML = "";
  for (const [val, label] of HOOK_MOTION_PRESET_ENTRIES) {
    const o = document.createElement("option");
    o.value = val;
    o.textContent = label;
    el.appendChild(o);
  }
}

function setHookMotionSelectValue(el, raw) {
  ensureHookMotionSelectOptions(el);
  if (!el) return;
  const want =
    raw != null && String(raw).trim() !== "" ? String(raw).trim() : "none";
  el.value = [...el.options].some((op) => op.value === want) ? want : "none";
}

function hookMotionReadSelect(el) {
  if (!el) return "";
  ensureHookMotionSelectOptions(el);
  const v = el.value;
  return v && v !== "none" ? v : "";
}

function hookMotionEnterFromCfg(d) {
  if (!d || typeof d !== "object") return "";
  const v = d.hook_enter ?? d.hook_enter_preset ?? d.enter_preset;
  return v != null && String(v).trim() !== "" ? String(v).trim() : "";
}

function hookMotionExitFromCfg(d) {
  if (!d || typeof d !== "object") return "";
  const v = d.hook_exit ?? d.hook_exit_preset ?? d.exit_preset;
  return v != null && String(v).trim() !== "" ? String(v).trim() : "";
}

/** 写入配置对象：仅非空 / 非 none 落盘。 */
function applyHookMotionToCfgObject(o, enterId, exitId, durId) {
  if (!o || typeof o !== "object") return;
  const he = hookMotionReadSelect($(enterId));
  const hx = hookMotionReadSelect($(exitId));
  const durEl = $(durId);
  const dRaw = durEl && String(durEl.value || "").trim();
  if (he) o.hook_enter = he;
  if (hx) o.hook_exit = hx;
  if (dRaw !== "") {
    const n = parseFloat(dRaw);
    if (!Number.isNaN(n)) o.hook_anim_duration_sec = n;
  }
}

function fillHookMotionFieldsFromCfg(d) {
  setHookMotionSelectValue($("hookInsertHookEnter"), hookMotionEnterFromCfg(d));
  setHookMotionSelectValue($("hookInsertHookExit"), hookMotionExitFromCfg(d));
  const ad = $("hookInsertHookAnimDur");
  if (ad) {
    const x = d && d.hook_anim_duration_sec;
    ad.value =
      x != null && x !== "" && !Number.isNaN(Number(x)) ? String(x) : "";
  }
  fillHookInsertSfxFromCfg(d);
}

function hookSfxEnterPathFromCfg(d) {
  if (!d || typeof d !== "object") return "";
  const hs = d.hook_sfx;
  if (hs && typeof hs === "object") {
    const e = hs.enter;
    if (typeof e === "string") return e.trim();
    if (e && typeof e === "object")
      return String(e.path || e.sfx || e.audio || "").trim();
  }
  return String(d.sfx_enter ?? d.hook_sfx_enter ?? "").trim();
}

function hookSfxExitPathFromCfg(d) {
  if (!d || typeof d !== "object") return "";
  const hs = d.hook_sfx;
  if (hs && typeof hs === "object") {
    const x = hs.exit;
    if (typeof x === "string") return x.trim();
    if (x && typeof x === "object")
      return String(x.path || x.sfx || x.audio || "").trim();
  }
  return String(d.sfx_exit ?? d.hook_sfx_exit ?? "").trim();
}

function hookSfxGainFromCfg(d, side) {
  if (!d || typeof d !== "object") return "";
  const hs = d.hook_sfx;
  if (hs && typeof hs === "object") {
    const blk = hs[side === "enter" ? "enter" : "exit"];
    if (blk && typeof blk === "object") {
      const g = blk.gain_db ?? blk.sfx_gain_db;
      if (g != null && g !== "") return String(g);
    }
  }
  const key =
    side === "enter" ? "sfx_enter_gain_db" : "sfx_exit_gain_db";
  const alt =
    side === "enter" ? "hook_sfx_enter_gain_db" : "hook_sfx_exit_gain_db";
  const v = d[key] ?? d[alt];
  if (v != null && v !== "") return String(v);
  return "";
}

function hookSfxMaxDurFromCfg(d, side) {
  if (!d || typeof d !== "object") return "";
  const hs = d.hook_sfx;
  if (hs && typeof hs === "object") {
    const blk = hs[side === "enter" ? "enter" : "exit"];
    if (blk && typeof blk === "object") {
      const m =
        blk.max_duration_sec ?? blk.sfx_max_duration_sec;
      if (m != null && m !== "") return String(m);
    }
  }
  const key =
    side === "enter"
      ? "sfx_enter_max_duration_sec"
      : "sfx_exit_max_duration_sec";
  const v = d[key];
  if (v != null && v !== "") return String(v);
  return "";
}

/**
 * fields：sfxEnterBase / sfxExitBase 与 enter/exit 分别拼接；可选遗留 sfxBase（入场/离场共用）；
 * enter/exit/enterGain/exitGain 为元素 id；enterMax/exitMax 可选。
 */
function applyHookSfxToCfgObject(o, fields) {
  if (!o || typeof o !== "object" || !fields) return;
  const legacyEl = fields.sfxBase ? $(fields.sfxBase) : null;
  const enterBaseEl = fields.sfxEnterBase ? $(fields.sfxEnterBase) : null;
  const exitBaseEl = fields.sfxExitBase ? $(fields.sfxExitBase) : null;
  const enterRow = fields.sfxEnterRowId ? $(fields.sfxEnterRowId) : null;
  const exitRow = fields.sfxExitRowId ? $(fields.sfxExitRowId) : null;
  const baseEnter = trimMaterialSlashes(
    String(
      (enterBaseEl && enterBaseEl.value) ||
        (legacyEl && legacyEl.value) ||
        ""
    )
  );
  const baseExit = trimMaterialSlashes(
    String(
      (exitBaseEl && exitBaseEl.value) ||
        (legacyEl && legacyEl.value) ||
        ""
    )
  );
  const fe = fields.enter ? $(fields.enter) : null;
  const fx = fields.exit ? $(fields.exit) : null;
  const se = fe && String(fe.value || "").trim();
  const sx = fx && String(fx.value || "").trim();
  if (enterRow && pathRowIsExplicitOff(enterRow)) {
    o.sfx_enter = null;
  } else if (se) {
    const joined = baseEnter ? materialJoin(baseEnter, se) : se;
    if (joined) o.sfx_enter = joined;
  }
  if (exitRow && pathRowIsExplicitOff(exitRow)) {
    o.sfx_exit = null;
  } else if (sx) {
    const joined = baseExit ? materialJoin(baseExit, sx) : sx;
    if (joined) o.sfx_exit = joined;
  }
  if (fields.enterGain) {
    const g = String($(fields.enterGain).value || "").trim();
    if (g !== "") {
      const n = parseFloat(g);
      if (!Number.isNaN(n)) o.sfx_enter_gain_db = n;
    }
  }
  if (fields.exitGain) {
    const g = String($(fields.exitGain).value || "").trim();
    if (g !== "") {
      const n = parseFloat(g);
      if (!Number.isNaN(n)) o.sfx_exit_gain_db = n;
    }
  }
  if (fields.enterMax) {
    const t = String($(fields.enterMax).value || "").trim();
    if (t !== "") {
      const n = parseFloat(t);
      if (!Number.isNaN(n)) o.sfx_enter_max_duration_sec = n;
    }
  }
  if (fields.exitMax) {
    const t = String($(fields.exitMax).value || "").trim();
    if (t !== "") {
      const n = parseFloat(t);
      if (!Number.isNaN(n)) o.sfx_exit_max_duration_sec = n;
    }
  }
}

/** 钩子音效完整路径 → 最后一级目录 + 文件名（各行独立目录）。 */
function splitHookSfxDirAndFile(fullPath) {
  const full = trimMaterialSlashes(String(fullPath || ""));
  if (!full) return { base: "", rel: "" };
  const i = full.lastIndexOf("/");
  if (i < 0) return { base: "", rel: full };
  return { base: full.slice(0, i), rel: full.slice(i + 1) };
}

/** 将完整 sfx 路径拆到「目录 + 文件名」输入框。 */
function applyHookSfxPathToBaseRelInputs(fullPath, baseInputId, relInputId) {
  const baseEl = baseInputId ? $(baseInputId) : null;
  const relEl = relInputId ? $(relInputId) : null;
  if (!relEl) return;
  const raw = String(fullPath || "").trim();
  if (!raw) {
    relEl.value = "";
    if (baseEl) baseEl.value = "";
    return;
  }
  const { base, rel } = splitHookSfxDirAndFile(raw);
  if (baseEl) baseEl.value = base;
  relEl.value = rel;
}

function fillHookInsertSfxFromCfg(d) {
  applyHookSfxPathToBaseRelInputs(
    hookSfxEnterPathFromCfg(d),
    "hookInsertSfxEnterBase",
    "hookInsertSfxEnter"
  );
  applyHookSfxPathToBaseRelInputs(
    hookSfxExitPathFromCfg(d),
    "hookInsertSfxExitBase",
    "hookInsertSfxExit"
  );
  const re = $("hookInsertSfxEnterPathRow");
  const rx = $("hookInsertSfxExitPathRow");
  if (re && d && typeof d === "object") {
    pathRowSetExplicitOff(
      re,
      Object.prototype.hasOwnProperty.call(d, "sfx_enter") && d.sfx_enter == null
    );
  }
  if (rx && d && typeof d === "object") {
    pathRowSetExplicitOff(
      rx,
      Object.prototype.hasOwnProperty.call(d, "sfx_exit") && d.sfx_exit == null
    );
  }
  const ge = $("hookInsertSfxEnterGainDb");
  const gx = $("hookInsertSfxExitGainDb");
  if (ge) ge.value = hookSfxGainFromCfg(d, "enter");
  if (gx) gx.value = hookSfxGainFromCfg(d, "exit");
  if ($("hookInsertSfxEnterMaxDur"))
    $("hookInsertSfxEnterMaxDur").value = hookSfxMaxDurFromCfg(d, "enter");
  if ($("hookInsertSfxExitMaxDur"))
    $("hookInsertSfxExitMaxDur").value = hookSfxMaxDurFromCfg(d, "exit");
}

function fillHookMgrSfxFromCfg(m) {
  applyHookSfxPathToBaseRelInputs(
    hookSfxEnterPathFromCfg(m),
    "hookMgrSfxEnterBase",
    "hookMgrSfxEnter"
  );
  applyHookSfxPathToBaseRelInputs(
    hookSfxExitPathFromCfg(m),
    "hookMgrSfxExitBase",
    "hookMgrSfxExit"
  );
  const re = $("hookMgrSfxEnterPathRow");
  const rx = $("hookMgrSfxExitPathRow");
  if (re && m && typeof m === "object") {
    pathRowSetExplicitOff(
      re,
      Object.prototype.hasOwnProperty.call(m, "sfx_enter") && m.sfx_enter == null
    );
  }
  if (rx && m && typeof m === "object") {
    pathRowSetExplicitOff(
      rx,
      Object.prototype.hasOwnProperty.call(m, "sfx_exit") && m.sfx_exit == null
    );
  }
  if ($("hookMgrSfxEnterGainDb"))
    $("hookMgrSfxEnterGainDb").value = hookSfxGainFromCfg(m, "enter");
  if ($("hookMgrSfxExitGainDb"))
    $("hookMgrSfxExitGainDb").value = hookSfxGainFromCfg(m, "exit");
  if ($("hookMgrSfxEnterMaxDur"))
    $("hookMgrSfxEnterMaxDur").value = hookSfxMaxDurFromCfg(m, "enter");
  if ($("hookMgrSfxExitMaxDur"))
    $("hookMgrSfxExitMaxDur").value = hookSfxMaxDurFromCfg(m, "exit");
}

function clearHookMgrSfxFields() {
  const ids = [
    "hookMgrSfxEnterBase",
    "hookMgrSfxExitBase",
    "hookMgrSfxEnter",
    "hookMgrSfxExit",
    "hookMgrSfxEnterGainDb",
    "hookMgrSfxExitGainDb",
    "hookMgrSfxEnterMaxDur",
    "hookMgrSfxExitMaxDur",
  ];
  for (const id of ids) {
    const el = $(id);
    if (el) el.value = "";
  }
  for (const id of ["hookMgrSfxEnter_picker", "hookMgrSfxExit_picker"]) {
    const el = $(id);
    if (el) el.value = "";
  }
  const re = $("hookMgrSfxEnterPathRow");
  const rx = $("hookMgrSfxExitPathRow");
  if (re) pathRowSetExplicitOff(re, false);
  if (rx) pathRowSetExplicitOff(rx, false);
}

function removeHookMarkersForId(text, id) {
  const esc = escapeRegExp(id);
  const re = new RegExp(
    `<hook\\s+id\\s*=\\s*['"]${esc}['"]\\s*>[\\s\\S]*?<\\/hook\\s*>`,
    "gi"
  );
  return String(text || "").replace(re, "");
}

/** 与 scripts/common/hook_markers.strip_hook_markers 一致：去掉全部 &lt;hook&gt; 块及钩内（TTS/去钩字数统计、清除钩子用） */
function stripAllHookMarkersFromText(text) {
  return String(text || "").replace(
    /<hook\s+id\s*=\s*['"][^'"]+['"]\s*>[\s\S]*?<\/hook\s*>/gi,
    ""
  );
}

/** 与 pipeline_06 _scene_narration 一致：有 tts_text 用其，否则用正文（当前分镜可来自 textarea） */
function narratorRawStringForSceneStats(sc, sceneIdx) {
  if (!sc || typeof sc !== "object") return "";
  const tt = sc.tts_text;
  if (typeof tt === "string" && tt.trim()) return tt;
  if (
    typeof sceneIdx === "number" &&
    sceneIdx === selectedSceneIdx &&
    typeof document !== "undefined"
  ) {
    const row = document.querySelector("#sceneEditor .scene-row");
    const ta = row && row.querySelector("textarea.scene-text");
    if (ta) return String(ta.value ?? "");
  }
  return sc.text != null ? String(sc.text) : "";
}

function strippedNarrationCharCountForScene(sc, sceneIdx) {
  return stripAllHookMarkersFromText(narratorRawStringForSceneStats(sc, sceneIdx)).trim()
    .length;
}

let _tplStrippedStatsTimer = null;
function scheduleUpdateTemplateStrippedTextStats() {
  if (_tplStrippedStatsTimer) clearTimeout(_tplStrippedStatsTimer);
  _tplStrippedStatsTimer = setTimeout(() => {
    _tplStrippedStatsTimer = null;
    updateTemplateStrippedTextStats();
  }, 280);
}

function updateTemplateStrippedTextStats() {
  const el = $("tplStrippedCharCount");
  if (!el) return;
  if (!cfg || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    el.textContent = "";
    el.hidden = true;
    return;
  }
  let total = 0;
  cfg.scenes.forEach((sc, i) => {
    total += strippedNarrationCharCountForScene(sc, i);
  });
  el.textContent = `（去钩口播共 ${total} 字）`;
  el.hidden = false;
}

async function clearSceneHotwordsConfirm(sceneIdx) {
  const ok = await showSiteConfirm(
    "一键清除本分镜全部热词\n\n" +
      "将删除 hotwords[] 中的全部条目，并立即保存到模版文件；口播正文不会改动。\n\n" +
      "确定清除请点「确定」，放弃请点「取消」。",
    { title: "清除热词", okText: "确认清除", danger: true }
  );
  if (!ok) return;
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
  const ok = await showSiteConfirm(
    "一键清除本分镜全部钩子\n\n" +
      "将删除本分镜 hooks 配置，并从口播中移除整块 `<hook>`…`</hook>`（沟内提要一并移除）。`<hook>` 标签**之外**的字面保持不变；不会因本操作删减口播可读句子。\n\n" +
      "若往日曾用过「整块替换字面」的旧版回填，`</hook>` 外的句子可能早已被那时改掉，一键清除也无法自动恢复。\n\n" +
      "确定清除请点「确定」，放弃请点「取消」。",
    { title: "清除钩子", okText: "确认清除", danger: true }
  );
  if (!ok) return;
  if (!cfg || sceneIdx < 0 || sceneIdx >= cfg.scenes.length) return;
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const sc = cfg.scenes[sceneIdx];
  sc.text = stripAllHookMarkersFromText(
    sc.text != null ? String(sc.text) : "",
  );
  delete sc.hooks;
  syncSceneTextareaFromCfgText(sceneIdx);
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

/** hooks 管理弹窗打开时优先读口播 textarea（尚未 collect 的编辑也在内）。 */
function sceneTextForHookMgrScene(sceneIdx) {
  if (!cfg || sceneIdx < 0) return "";
  const row = document.querySelector("#sceneEditor .scene-row");
  if (row && String(row.dataset.index || "") === String(sceneIdx)) {
    const ta = row.querySelector("textarea.scene-text");
    if (ta) return ta.value;
  }
  const sc = cfg.scenes[sceneIdx];
  return sc && sc.text != null ? String(sc.text) : "";
}

function isHookMgrDialogOpen() {
  const dlg = $("hookMgrDlg");
  return !!(dlg && dlg.open);
}

/** 管理窗「真实叠层文案」：仅 hooks[id].text（及合并默认），不自动填入钩内名称。 */
function resolveHookMgrOverlayTextValue(sceneIdx, hid) {
  const sc = cfg && cfg.scenes[sceneIdx];
  const per =
    sc && sc.hooks && typeof sc.hooks === "object" ? sc.hooks[hid] : null;
  if (per && Object.prototype.hasOwnProperty.call(per, "text")) {
    return per.text != null ? String(per.text) : "";
  }
  const m = getMergedHookCfg(sceneIdx, hid);
  if (m && m.text != null && String(m.text).trim() !== "") {
    return String(m.text);
  }
  return "";
}

function applyHookMgrInnerNameUi(sceneIdx, hid) {
  const inp = $("hookMgrInnerName");
  if (!inp) return;
  inp.value = extractHookInnerById(sceneTextForHookMgrScene(sceneIdx), hid);
}

function applyHookMgrOverlayTextUi(sceneIdx, hid) {
  const tt = $(hookOverlayTextInputId("hookMgr"));
  if (!tt) return;
  tt.value = resolveHookMgrOverlayTextValue(sceneIdx, hid);
  delete tt.dataset.hookTextFollowsInner;
}

function refreshHookMgrSelectLabelsFromSceneText(sceneIdx) {
  const sel = $("hookMgrSelect");
  if (!sel) return;
  const text = sceneTextForHookMgrScene(sceneIdx);
  for (const opt of sel.options) {
    if (!opt.value) continue;
    opt.textContent = formatHookMgrOptionLabel(
      opt.value,
      extractHookInnerById(text, opt.value)
    );
  }
}

/** 口播正文变更时刷新管理窗下拉摘要与钩内名称输入框。 */
function refreshHookMgrLiveFromSceneText() {
  if (!isHookMgrDialogOpen() || hookMgrSceneIdx < 0) return;
  const sceneIdx = hookMgrSceneIdx;
  refreshHookMgrSelectLabelsFromSceneText(sceneIdx);
  const sel = $("hookMgrSelect");
  const hid = sel && sel.value;
  if (!hid) return;
  applyHookMgrInnerNameUi(sceneIdx, hid);
}

let hookInsertTa = null;
let hookInsertSceneIdx = -1;
/** 打开插入钩子弹窗瞬间的选区；失焦后 selectionStart/End 不可靠，插入时必须用这个。 */
let hookInsertSavedStart = 0;
let hookInsertSavedEnd = 0;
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
  const showText = kind === "text";
  const showMedia = kind === "media";
  const bt = $("hookInsertBlockText");
  const bm = $("hookInsertBlockMedia");
  if (bt) {
    bt.hidden = !showText;
    bt.setAttribute("aria-hidden", showText ? "false" : "true");
  }
  if (bm) {
    bm.hidden = !showMedia;
    bm.setAttribute("aria-hidden", showMedia ? "false" : "true");
  }
  const lbl = $("hookInsertInnerLbl");
  if (lbl) {
    lbl.textContent = showText
      ? "钩内文案名称（写入正文标记，必填）"
      : "钩内文案名称（可选备忘）";
  }
  const mhFs = $("hookInsertFsMaterialHint");
  if (mhFs) {
    mhFs.hidden = !showMedia;
    mhFs.setAttribute("aria-hidden", showMedia ? "false" : "true");
  }
  refreshHookFormMediaVideoOnlyUI("hookInsert");
  refreshHookFormMediaFillCanvasVisibility("hookInsert");
  refreshHookFormMediaOverlayDurationVisibility("hookInsert");
  refreshHookFormTimelineBgmFieldsetLegend("hookInsert");
  syncHookInsertMsModeUI();
  syncHookInsertNarrationPipOptsVisibility();
  if (showText) syncHookLrLayoutFormUI("hookInsert");
}

function syncHookInsertMsModeUI() {
  syncHookFormMsModeUI("hookInsert");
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
  const showText = kind === "text";
  const showMedia = kind === "media";
  if (bt) {
    bt.hidden = !showText;
    bt.setAttribute("aria-hidden", showText ? "false" : "true");
  }
  if (bm) {
    bm.hidden = !showMedia;
    bm.setAttribute("aria-hidden", showMedia ? "false" : "true");
  }
  const mhFs = $("hookMgrFsMaterialHint");
  if (mhFs) {
    mhFs.hidden = !showMedia;
    mhFs.setAttribute("aria-hidden", showMedia ? "false" : "true");
  }
  const innerFs = $("hookMgrFsInnerMark");
  if (innerFs) {
    innerFs.hidden = false;
    innerFs.setAttribute("aria-hidden", "false");
  }
  refreshHookFormMediaVideoOnlyUI("hookMgr");
  refreshHookFormMediaFillCanvasVisibility("hookMgr");
  refreshHookFormMediaOverlayDurationVisibility("hookMgr");
  refreshHookFormTimelineBgmFieldsetLegend("hookMgr");
  syncHookMgrMsModeUI();
  syncHookMgrNarrationPipOptsVisibility();
  if (showText) syncHookLrLayoutFormUI("hookMgr");
}

function hookFormGetKind(prefix) {
  return prefix === "hookMgr" ? getHookMgrKind() : getHookInsertKind();
}

function hookFormGetMaterialBase(prefix) {
  return prefix === "hookMgr"
    ? getHookMgrMaterialBaseFromUi()
    : getHookInsertMaterialBaseFromUi();
}

/**
 * 纯文案：仅 is_clear_before_hotwords 有意义 →「与前一个热词 、钩子的叠层关系」。
 * 图/视频素材：按拼接路径判断；仅视频时显示口播时间线 / mixin BGM 项，Legend 用全标题。
 */
function refreshHookFormTimelineBgmFieldsetLegend(prefix) {
  const fs = $(`${prefix}FieldsetTimelineBgmHw`);
  if (!fs) return;
  const leg = fs.querySelector("legend");
  if (!leg) return;
  const kind = hookFormGetKind(prefix);
  if (kind === "text") {
    leg.textContent = "与前一个热词 、钩子的叠层关系";
    return;
  }
  const pathRaw = ($(`${prefix}Video`) && $(`${prefix}Video`).value || "").trim();
  const full = materialJoin(hookFormGetMaterialBase(prefix), pathRaw);
  const isVid = !!(full && isVideoPath(full));
  leg.textContent = isVid ? "口播时间线 · BGM · 热词" : "与前一个热词 、钩子的叠层关系";
}

function refreshHookMgrTimelineBgmFieldsetLegend() {
  refreshHookFormTimelineBgmFieldsetLegend("hookMgr");
}

function syncHookFormMsModeUI(prefix) {
  const mode =
    document.querySelector(
      `input[name="${prefix}MsMode"]:checked`
    )?.value || "scale";
  const rs = $(`${prefix}RowMsScale`);
  const rw = $(`${prefix}RowMsWh`);
  const hideScale = mode !== "scale";
  const hideWh = mode !== "wh";
  if (rs) {
    rs.hidden = hideScale;
    rs.setAttribute("aria-hidden", hideScale ? "true" : "false");
  }
  if (rw) {
    rw.hidden = hideWh;
    rw.setAttribute("aria-hidden", hideWh ? "true" : "false");
  }
}

function syncHookMgrMsModeUI() {
  syncHookFormMsModeUI("hookMgr");
}

/** 勾选「铺满画布」时隐藏 media_size 模式与数值行。 */
function refreshHookFormMediaFillCanvasVisibility(prefix) {
  const wrap = $(`${prefix}MediaSizeWrap`);
  const cb = $(`${prefix}_media_fill_canvas`);
  if (!wrap || !cb) return;
  if (hookFormGetKind(prefix) !== "media") {
    wrap.hidden = true;
    wrap.setAttribute("aria-hidden", "true");
    return;
  }
  const hide = !!cb.checked;
  wrap.hidden = hide;
  wrap.setAttribute("aria-hidden", hide ? "true" : "false");
}

function refreshHookInsertMediaFillCanvasVisibility() {
  refreshHookFormMediaFillCanvasVisibility("hookInsert");
}

function refreshHookMgrMediaFillCanvasVisibility() {
  refreshHookFormMediaFillCanvasVisibility("hookMgr");
}

/** 插入钩子弹窗：纯文案选项用根级 hooks_defaults 预填（与 hooks 卡片一致）。 */
function fillHookInsertTextOptionsFromDefaults() {
  if (!cfg) return;
  applyStoredHookSfxBaseIfEmpty($("hookInsertSfxEnterBase"));
  applyStoredHookSfxBaseIfEmpty($("hookInsertSfxExitBase"));
  const ds = $("hookInsertDurationSec");
  const fs = $("hookInsertFontSize");
  const yy = $("hookInsertY");
  const fc = $("hookInsertFontColor");
  const bw = $("hookInsertBorderW");
  const bc = $("hookInsertBoxcolor");
  const bbw = $("hookInsertBoxborderw");
  const boxEl = $("hookInsertBox");
  const cl = $("hookInsertClearHw");
  const d =
    cfg?.hooks_defaults && typeof cfg.hooks_defaults === "object"
      ? cfg.hooks_defaults
      : {};
  if (ds) ds.value = d.duration_sec != null ? String(d.duration_sec) : "";
  if (fs) fs.value = d.font_size != null ? String(d.font_size) : "";
  if (yy) yy.value = d.y != null ? String(d.y) : "";
  if (fc) fc.value = d.font_color != null ? String(d.font_color) : "";
  if (bw) bw.value = d.border_w != null ? String(d.border_w) : "";
  if (bc) bc.value = d.boxcolor != null ? String(d.boxcolor) : "";
  if (bbw) bbw.value = d.boxborderw != null ? String(d.boxborderw) : "";
  if (boxEl) boxEl.checked = hookDrawtextBoxTruthy(d.box);
  if (cl) cl.checked = hookCfgPipelineFlag(d.is_clear_before_hotwords);
  const ch = $("hookInsertClearHooks");
  if (ch) ch.checked = hookCfgPipelineFlag(d.is_clear_before_hooks);
  const spanIns = $("hookInsertSpanNextScene");
  if (spanIns) spanIns.checked = !!d.span_next_scene;
  const ovIns = $("hookInsertOverlayText");
  if (ovIns) ovIns.value = "";
  const lvIns = $("hookInsertLowVol");
  if (lvIns) {
    const lv = d.low_volume;
    lvIns.value =
      lv != null && !Number.isNaN(Number(lv)) ? String(lv) : "";
  }
  const mxIns = $("hookInsertMixin");
  if (mxIns) mxIns.checked = !!d.is_mixin_timeline;
  const kbIns = $("hookInsertKeepBgm");
  if (kbIns) kbIns.checked = d.is_mute_bgm === false;
  const mhIns = $("hookInsertMaterialHintAi");
  if (mhIns) mhIns.value = "";
  const scM = document.querySelector(
    'input[name="hookInsertMsMode"][value="scale"]'
  );
  if (scM) scM.checked = true;
  const mwIns = $("hookInsertMsW");
  const mhIns2 = $("hookInsertMsH");
  const scIns = $("hookInsertScale");
  if (mwIns) mwIns.value = "";
  if (mhIns2) mhIns2.value = "";
  if (scIns) scIns.value = "";
  const insMediaRow = $("hookInsertMediaPathRow");
  if (insMediaRow) pathRowSetExplicitOff(insMediaRow, false);
  const hf = $("hookInsertHookFont");
  if (hf) hf.value = d.font != null ? String(d.font) : "";
  setHookLrPresetOnForm("hookInsert", d.hook_lr_layout_preset || "");
  fillHookMotionFieldsFromCfg(d);
}

/** 从钩子表单（插入 / 管理）收集图·视频 media 配置。 */
function buildHookMediaCfgFromForm(prefix) {
  const o = {};
  const mediaRow = $(`${prefix}MediaPathRow`);
  const explicitNoMedia = mediaRow && pathRowIsExplicitOff(mediaRow);
  const fullBleed =
    $(`${prefix}_media_fill_canvas`) &&
    $(`${prefix}_media_fill_canvas`).checked;
  if (fullBleed) {
    o.media_fill_canvas = true;
  } else {
    o.media_fill_canvas = false;
    const msMode =
      document.querySelector(`input[name="${prefix}MsMode"]:checked`)
        ?.value || "scale";
    if (msMode === "wh") {
      const wRaw = ($(`${prefix}MsW`) && $(`${prefix}MsW`).value || "").trim();
      const hRaw = ($(`${prefix}MsH`) && $(`${prefix}MsH`).value || "").trim();
      const w = parseFloat(wRaw);
      const h = parseFloat(hRaw);
      o.media_size = {};
      if (!Number.isNaN(w) && w > 0) o.media_size.width = w;
      if (!Number.isNaN(h) && h > 0) o.media_size.height = h;
      if (
        o.media_size.width == null &&
        o.media_size.height == null
      ) {
        const scaleRaw = ($(`${prefix}Scale`) && $(`${prefix}Scale`).value) || "";
        const scale = scaleRaw === "" ? 100 : parseFloat(scaleRaw);
        o.media_size = {
          scale: Number.isNaN(scale) ? 100 : scale,
        };
      }
    } else {
      const scaleRaw = ($(`${prefix}Scale`) && $(`${prefix}Scale`).value) || "";
      const scale = scaleRaw === "" ? 100 : parseFloat(scaleRaw);
      o.media_size = {
        scale: Number.isNaN(scale) ? 100 : scale,
      };
    }
  }
  const pathRaw = (($(`${prefix}Video`) && $(`${prefix}Video`).value) || "").trim();
  const pathFinal = materialJoin(hookFormGetMaterialBase(prefix), pathRaw);
  if (explicitNoMedia && !pathFinal) {
    o.video = null;
    o.image = null;
  } else if (pathFinal) {
    o[hookMediaFieldKeyFromPath(pathFinal)] = pathFinal;
  }
  if (fullBleed) {
    o.is_clear_before_hotwords = true;
  } else if ($(`${prefix}ClearHw`)) {
    o.is_clear_before_hotwords = !!$(`${prefix}ClearHw`).checked;
  }
  if ($(`${prefix}ClearHooks`)) {
    o.is_clear_before_hooks = !!$(`${prefix}ClearHooks`).checked;
  }
  if ($(`${prefix}SpanNextScene`)) {
    o.span_next_scene = !!$(`${prefix}SpanNextScene`).checked;
  }
  if (pathFinal && isVideoPath(pathFinal)) {
    const lvRaw = ($(`${prefix}LowVol`) && $(`${prefix}LowVol`).value) || "";
    if (lvRaw.trim() !== "") {
      const lv = parseFloat(lvRaw);
      if (!Number.isNaN(lv)) o.low_volume = lv;
    }
    if ($(`${prefix}MuteVideo`)) {
      o.mute_video = !!$(`${prefix}MuteVideo`).checked;
    }
    if ($(`${prefix}Mixin`)) {
      o.is_mixin_timeline = !!$(`${prefix}Mixin`).checked;
    }
    if ($(`${prefix}KeepBgm`)) {
      o.is_mute_bgm = !$(`${prefix}KeepBgm`).checked;
    }
    const pbsEl = $(`${prefix}_media_playback_speed`);
    const spdRaw =
      pbsEl && pbsEl.value != null ? String(pbsEl.value).trim() : "";
    if (spdRaw !== "") {
      const n = parseFloat(spdRaw);
      if (!Number.isNaN(n)) o.media_playback_speed = n;
    }
  }
  if (pathFinal) {
    const mdRaw =
      $(`${prefix}MediaDurationSec`) &&
      String($(`${prefix}MediaDurationSec`).value || "").trim();
    if (mdRaw !== "") {
      const x = parseFloat(mdRaw);
      if (!Number.isNaN(x)) o.duration_sec = x;
    }
  }
  applyHookMotionToCfgObject(
    o,
    `${prefix}HookEnter`,
    `${prefix}HookExit`,
    `${prefix}HookAnimDur`
  );
  applyHookSfxToCfgObject(o, {
    sfxEnterBase: `${prefix}SfxEnterBase`,
    sfxExitBase: `${prefix}SfxExitBase`,
    enter: `${prefix}SfxEnter`,
    exit: `${prefix}SfxExit`,
    enterGain: `${prefix}SfxEnterGainDb`,
    exitGain: `${prefix}SfxExitGainDb`,
    enterMax: `${prefix}SfxEnterMaxDur`,
    exitMax: `${prefix}SfxExitMaxDur`,
    sfxEnterRowId: `${prefix}SfxEnterPathRow`,
    sfxExitRowId: `${prefix}SfxExitPathRow`,
  });
  const pipKey = prefix === "hookMgr" ? "hookMgr" : "hookInsert";
  const pipCollected = collectHookLevelNarrationPipFromForm(
    `${prefix}NarrationPip`,
    pipKey
  );
  if (pipCollected !== undefined) o.narration_pip = pipCollected;
  const mhEl = $(`${prefix}MaterialHintAi`);
  applyMaterialHintToObject(o, mhEl && mhEl.value != null ? mhEl.value : "");
  return o;
}

/** 从插入弹窗收集纯文案 hook 配置（与 pipeline drawtext 一致）。 */
function buildHookInsertTextCfgObject(sceneIdx, hid) {
  const o = {};
  applyHookOverlayTextToCfg(o, "hookInsert");
  const lrPk = getHookLrPresetFromForm("hookInsert");
  const ds = (
    $("hookInsertDurationSec") &&
    String($("hookInsertDurationSec").value || "")
  ).trim();
  if (ds !== "") {
    const x = parseFloat(ds);
    if (!Number.isNaN(x)) o.duration_sec = x;
  }
  const fs = (
    $("hookInsertFontSize") && String($("hookInsertFontSize").value || "")
  ).trim();
  if (fs !== "") {
    const x = parseInt(fs, 10);
    if (!Number.isNaN(x)) o.font_size = x;
  }
  if (!lrPk) {
    const yv = ($("hookInsertY") && String($("hookInsertY").value || "")).trim();
    if (yv) o.y = yv;
    const bc = (
      $("hookInsertBoxcolor") && String($("hookInsertBoxcolor").value || "")
    ).trim();
    if (bc) o.boxcolor = bc;
    const bbw = (
      $("hookInsertBoxborderw") &&
      String($("hookInsertBoxborderw").value || "")
    ).trim();
    if (bbw !== "") {
      const x = parseInt(bbw, 10);
      if (!Number.isNaN(x)) o.boxborderw = x;
    }
    const boxEl = $("hookInsertBox");
    if (boxEl && cfg && sceneIdx >= 0 && hid) {
      const m = getMergedHookCfg(sceneIdx, hid);
      const defBox = hookDrawtextBoxTruthy(m?.box);
      if (!!boxEl.checked !== defBox) o.box = !!boxEl.checked;
    }
  }
  const fcv = (
    $("hookInsertFontColor") &&
    String($("hookInsertFontColor").value || "")
  ).trim();
  if (fcv) o.font_color = fcv;
  const bw = (
    $("hookInsertBorderW") && String($("hookInsertBorderW").value || "")
  ).trim();
  if (bw !== "") {
    const x = parseInt(bw, 10);
    if (!Number.isNaN(x)) o.border_w = x;
  }
  const hf = ($("hookInsertHookFont") && String($("hookInsertHookFont").value || "")).trim();
  if (hf) o.font = hf;
  applyHookLrLayoutFieldsToCfg(o, "hookInsert");
  if ($("hookInsertClearHw")) {
    o.is_clear_before_hotwords = !!$("hookInsertClearHw").checked;
  }
  if ($("hookInsertClearHooks")) {
    o.is_clear_before_hooks = !!$("hookInsertClearHooks").checked;
  }
  applyHookMotionToCfgObject(
    o,
    "hookInsertHookEnter",
    "hookInsertHookExit",
    "hookInsertHookAnimDur"
  );
  applyHookSfxToCfgObject(o, {
    sfxEnterBase: "hookInsertSfxEnterBase",
    sfxExitBase: "hookInsertSfxExitBase",
    enter: "hookInsertSfxEnter",
    exit: "hookInsertSfxExit",
    enterGain: "hookInsertSfxEnterGainDb",
    exitGain: "hookInsertSfxExitGainDb",
    enterMax: "hookInsertSfxEnterMaxDur",
    exitMax: "hookInsertSfxExitMaxDur",
    sfxEnterRowId: "hookInsertSfxEnterPathRow",
    sfxExitRowId: "hookInsertSfxExitPathRow",
  });
  const pipIns = collectHookLevelNarrationPipFromForm(
    "hookInsertNarrationPip",
    "hookInsert"
  );
  if (pipIns !== undefined) o.narration_pip = pipIns;
  return o;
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
  const innerInp = $("hookInsertInnerName");
  const mediaR = document.querySelector(
    'input[name="hookInsertKind"][value="media"]'
  );
  if (mediaR) mediaR.checked = true;
  const vidInp = $("hookInsertVideo");
  const scaleInp = $("hookInsertScale");
  if (vidInp) vidInp.value = "";
  if (scaleInp) scaleInp.value = "";
  const pbsIns = $("hookInsert_media_playback_speed");
  if (pbsIns) pbsIns.value = "";
  const durIns = $("hookInsertMediaDurationSec");
  if (durIns) durIns.value = "";
  const muteIns = $("hookInsertMuteVideo");
  if (muteIns) muteIns.checked = false;
  const pbsIns2 = $("hookInsert_media_playback_speed");
  if (pbsIns2) pbsIns2.value = "";
  const lvOpen = $("hookInsertLowVol");
  if (lvOpen) lvOpen.value = "";
  const mxOpen = $("hookInsertMixin");
  const kbOpen = $("hookInsertKeepBgm");
  if (mxOpen) mxOpen.checked = false;
  if (kbOpen) kbOpen.checked = false;
  const mhOpen = $("hookInsertMaterialHintAi");
  if (mhOpen) mhOpen.value = "";
  const ovOpen = $("hookInsertOverlayText");
  if (ovOpen) ovOpen.value = "";
  const nameOpen = $("hookInsertInnerName");
  if (nameOpen) nameOpen.value = "";
  const scaleMOpen = document.querySelector(
    'input[name="hookInsertMsMode"][value="scale"]'
  );
  if (scaleMOpen) scaleMOpen.checked = true;
  const mwOpen = $("hookInsertMsW");
  const msHOpen = $("hookInsertMsH");
  if (mwOpen) mwOpen.value = "";
  if (msHOpen) msHOpen.value = "";
  const baseInp = $("hookInsert_material_base");
  if (baseInp) applyStoredMaterialBaseIfEmpty(baseInp);
  fillHookInsertTextOptionsFromDefaults();
  if (idInp) idInp.value = nextHookIdForSceneText(ta.value, sc);
  const ss = ta.selectionStart;
  const se = ta.selectionEnd;
  hookInsertSavedStart = ss;
  hookInsertSavedEnd = se;
  if (innerInp) innerInp.value = ss !== se ? ta.value.slice(ss, se) : "";
  const hifc = $("hookInsert_media_fill_canvas");
  if (hifc) hifc.checked = false;
  const pipIns = $("hookInsertNarrationPip");
  if (pipIns) {
    const hd =
      cfg.hooks_defaults && typeof cfg.hooks_defaults === "object"
        ? cfg.hooks_defaults
        : {};
    const np = hd.narration_pip;
    pipIns.checked =
      np === true ||
      (np &&
        typeof np === "object" &&
        !Array.isArray(np) &&
        np.enabled !== false);
    if (
      pipIns.checked &&
      np &&
      typeof np === "object" &&
      !Array.isArray(np)
    ) {
      applyHookLevelNarrationPipDetailsFromObject(np, "hookInsert");
    } else {
      clearHookLevelNarrationPipDetailFields("hookInsert");
    }
  }
  syncHookInsertNarrationPipOptsVisibility();
  syncHookInsertKindUI();
  applyHookInsertValidation(null);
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
  let inner = ($("hookInsertInnerName") && $("hookInsertInnerName").value) || "";
  const innerErrs = validateHookInnerText(inner);
  if (innerErrs.length) {
    applyHookInsertValidation(innerErrs, ["hookInsertInnerName"]);
    return;
  }
  if (!String(inner).trim()) {
    applyHookInsertValidation(
      ["请填写钩内文案名称（写入正文 &lt;hook&gt; 标记内）。"],
      ["hookInsertInnerName"]
    );
    return;
  }
  if (kind === "text" && !getHookOverlayTextFromForm("hookInsert")) {
    applyHookInsertValidation(
      [
        "纯文案叠层须填写「真实叠层文案」；若只需叠素材请选「图/视频素材」。",
      ],
      ["hookInsertOverlayText"]
    );
    return;
  }
  if (kind === "media") {
    const insRow = $("hookInsertMediaPathRow");
    const explicitNoMedia = insRow && pathRowIsExplicitOff(insRow);
    if (!explicitNoMedia) {
      const pathErrs = validateHookMediaResourcePath(
        "hookInsertVideo",
        getHookInsertMaterialBaseFromUi
      );
      if (pathErrs.length) {
        applyHookInsertValidation(pathErrs, [
          "hookInsert_material_base",
          "hookInsertVideo",
        ]);
        return;
      }
    }
    applyHookInsertValidation(null);
  } else {
    applyHookInsertValidation(null);
  }
  const v = ta.value;
  const n = v.length;
  let ss = hookInsertSavedStart;
  let se = hookInsertSavedEnd;
  if (!Number.isFinite(ss) || !Number.isFinite(se)) {
    ss = ta.selectionStart;
    se = ta.selectionEnd;
  }
  ss = Math.max(0, Math.min(Math.floor(ss), n));
  se = Math.max(0, Math.min(Math.floor(se), n));
  if (se < ss) {
    const t = ss;
    ss = se;
    se = t;
  }
  const tag = formatHookMarkupTag(id, inner);
  ta.value = v.slice(0, ss) + tag + v.slice(se);
  let hookIdx = hookBlockIndexContainingPos(ta.value, ss);
  if (hookIdx < 0) {
    hookIdx = orderedUniqueHookIdsByReading(ta.value).indexOf(id);
  }

  const sc = cfg.scenes[sceneIdx];
  if (!sc.hooks || typeof sc.hooks !== "object") sc.hooks = {};
  const pipInsCollected = collectHookLevelNarrationPipFromForm(
    "hookInsertNarrationPip",
    "hookInsert"
  );
  if (!sc.hooks[id]) {
    if (kind === "text") {
      sc.hooks[id] = buildHookInsertTextCfgObject(sceneIdx, id);
    } else {
      sc.hooks[id] = buildHookMediaCfgFromForm("hookInsert");
    }
  } else if (pipInsCollected !== undefined) {
    const prev =
      sc.hooks[id] && typeof sc.hooks[id] === "object" && !Array.isArray(sc.hooks[id])
        ? { ...sc.hooks[id] }
        : {};
    prev.narration_pip = pipInsCollected;
    sc.hooks[id] = prev;
  }

  const remapped = remapSceneHooksToReadingOrderIds(ta.value, sc.hooks);
  ta.value = remapped.text;
  sc.hooks = remapped.hooks;

  let caretPos = ta.value.length;
  if (hookIdx >= 0) {
    const endBlk = hookFullBlockEndAfterNth(ta.value, hookIdx);
    if (endBlk >= 0) caretPos = endBlk;
  }
  ta.setSelectionRange(caretPos, caretPos);
  ta.dispatchEvent(new Event("input", { bubbles: true }));
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  applyHookInsertValidation(null);
  if (dlg) dlg.close();
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
  }
}

function fillHookMgrForm(sceneIdx, hid) {
  applyHookMgrValidation(null);
  const clearIds = [
    "hookMgr_material_base",
    "hookMgrVideo",
    "hookMgrScale",
    "hookMgrLowVol",
    "hookMgrInnerName",
    "hookMgrOverlayText",
    "hookMgrDurationSec",
    "hookMgrFontSize",
    "hookMgrY",
    "hookMgrHookFont",
    "hookMgrFontColor",
    "hookMgrBorderW",
    "hookMgrBoxcolor",
    "hookMgrBoxborderw",
    "hookMgrMsW",
    "hookMgrMsH",
    "hookMgr_media_playback_speed",
    "hookMgrMediaDurationSec",
  ];
  if (!hid) {
    clearIds.forEach((id) => {
      const el = $(id);
      if (el) el.value = "";
    });
    const ovClear = $("hookMgrOverlayText");
    if (ovClear) delete ovClear.dataset.hookTextFollowsInner;
    const mx = $("hookMgrMixin");
    const cl = $("hookMgrClearHw");
    const ch = $("hookMgrClearHooks");
    const mv = $("hookMgrMuteVideo");
    const kb = $("hookMgrKeepBgm");
    const hmf = $("hookMgr_media_fill_canvas");
    const bx = $("hookMgrBox");
    if (mx) mx.checked = false;
    if (cl) cl.checked = false;
    if (ch) ch.checked = false;
    const span0 = $("hookMgrSpanNextScene");
    if (span0) span0.checked = false;
    if (mv) mv.checked = false;
    if (kb) kb.checked = false;
    if (hmf) hmf.checked = false;
    if (bx) bx.checked = false;
    const np0 = $("hookMgrNarrationPip");
    if (np0) np0.checked = false;
    clearHookLevelNarrationPipDetailFields("hookMgr");
    syncHookMgrNarrationPipOptsVisibility();
    const hmMediaRow = $("hookMgrMediaPathRow");
    if (hmMediaRow) pathRowSetExplicitOff(hmMediaRow, false);
    setHookMotionSelectValue($("hookMgrHookEnter"), "none");
    setHookMotionSelectValue($("hookMgrHookExit"), "none");
    const hmad = $("hookMgrHookAnimDur");
    if (hmad) hmad.value = "";
    clearHookMgrSfxFields();
    applyStoredHookSfxBaseIfEmpty($("hookMgrSfxEnterBase"));
    applyStoredHookSfxBaseIfEmpty($("hookMgrSfxExitBase"));
    const mediaR = document.querySelector(
      'input[name="hookMgrKind"][value="media"]'
    );
    if (mediaR) mediaR.checked = true;
    const scaleM = document.querySelector(
      'input[name="hookMgrMsMode"][value="scale"]'
    );
    if (scaleM) scaleM.checked = true;
    const mhAiClear = $("hookMgrMaterialHintAi");
    if (mhAiClear) mhAiClear.value = "";
    syncHookMgrKindUI();
    return;
  }
  const per = getPerHookCfg(sceneIdx, hid);
  const mhAiLoad = $("hookMgrMaterialHintAi");
  if (mhAiLoad) mhAiLoad.value = readMaterialHintFromObject(per);
  const kind = inferHookMgrKind(per);
  const kindEl = document.querySelector(
    `input[name="hookMgrKind"][value="${kind}"]`
  );
  if (kindEl) kindEl.checked = true;

  applyHookMgrInnerNameUi(sceneIdx, hid);
  applyHookMgrOverlayTextUi(sceneIdx, hid);
  setHookLrPresetOnForm("hookMgr", per.hook_lr_layout_preset || "");
  const fs = $("hookMgrFontSize");
  if (fs) fs.value = perHookFormNumberStr(per, "font_size");
  const yy = $("hookMgrY");
  if (yy) yy.value = perHookFormStr(per, "y");
  const hkf = $("hookMgrHookFont");
  if (hkf) hkf.value = perHookFormStr(per, "font");
  const fco = $("hookMgrFontColor");
  if (fco) fco.value = perHookFormStr(per, "font_color");
  const brw = $("hookMgrBorderW");
  if (brw) brw.value = perHookFormNumberStr(per, "border_w");
  const bxc = $("hookMgrBoxcolor");
  if (bxc) bxc.value = perHookFormStr(per, "boxcolor");
  const bbw = $("hookMgrBoxborderw");
  if (bbw) bbw.value = perHookFormNumberStr(per, "boxborderw");
  const boxCh = $("hookMgrBox");
  if (boxCh) boxCh.checked = perHookFormBool(per, "box");

  setHookMotionSelectValue($("hookMgrHookEnter"), hookMotionEnterFromCfg(per));
  setHookMotionSelectValue($("hookMgrHookExit"), hookMotionExitFromCfg(per));
  const hmad = $("hookMgrHookAnimDur");
  if (hmad) hmad.value = perHookFormNumberStr(per, "hook_anim_duration_sec");
  fillHookMgrSfxFromCfg(per);

  const ms =
    per.media_size && typeof per.media_size === "object" ? per.media_size : {};
  const hasMs = Object.keys(ms).length > 0;
  const hmf = $("hookMgr_media_fill_canvas");
  if (hmf) hmf.checked = perHookMediaFillCanvasChecked(per);

  if (!hasMs) {
    const scM = document.querySelector(
      'input[name="hookMgrMsMode"][value="scale"]'
    );
    if (scM) scM.checked = true;
    const mw = $("hookMgrMsW");
    const mh = $("hookMgrMsH");
    const sc = $("hookMgrScale");
    if (mw) mw.value = "";
    if (mh) mh.value = "";
    if (sc) sc.value = "";
  } else {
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
  }

  const v = $("hookMgrVideo");
  const lv = $("hookMgrLowVol");
  const mx = $("hookMgrMixin");
  const cl = $("hookMgrClearHw");
  const chHooks = $("hookMgrClearHooks");
  const mv = $("hookMgrMuteVideo");
  const kb = $("hookMgrKeepBgm");
  if (v) {
    const vs =
      per.video != null && String(per.video).trim() !== ""
        ? String(per.video)
        : "";
    const is =
      per.image != null && String(per.image).trim() !== ""
        ? String(per.image)
        : per.img != null && String(per.img).trim() !== ""
          ? String(per.img)
          : "";
    const pk =
      per.path != null && String(per.path).trim() !== ""
        ? String(per.path)
        : "";
    const full = (vs || is || pk).trim();
    const baseInp = $("hookMgr_material_base");
    if (baseInp) applyStoredMaterialBaseIfEmpty(baseInp);
    const { base, rel } = splitMediaPathForForm(full, getHookMgrMaterialBaseFromUi);
    if (baseInp) baseInp.value = base;
    v.value = rel;
    const mediaRow = $("hookMgrMediaPathRow");
    if (mediaRow) {
      const anyMediaKeyNull = [per.video, per.image, per.img, per.path].some(
        (x) => x === null
      );
      pathRowSetExplicitOff(mediaRow, !full && anyMediaKeyNull);
    }
  }
  if (lv) lv.value = perHookFormNumberStr(per, "low_volume");
  if (mx) mx.checked = perHookFormBool(per, "is_mixin_timeline");
  if (cl) cl.checked = perHookFormBool(per, "is_clear_before_hotwords");
  if (chHooks) chHooks.checked = perHookFormBool(per, "is_clear_before_hooks");
  const spanMgr = $("hookMgrSpanNextScene");
  if (spanMgr) spanMgr.checked = perHookFormBool(per, "span_next_scene");
  if (mv) mv.checked = perHookFormBool(per, "mute_video");
  if (kb) kb.checked = perHookKeepBgmChecked(per);

  const npm = $("hookMgrNarrationPip");
  const pipRaw = rawHookNarrationPip(sceneIdx, hid);
  if (npm) npm.checked = isHookNarrationPipEnabled(pipRaw);
  if (npm && npm.checked) {
    applyHookLevelNarrationPipDetailsFromObject(
      mergedNarrationPipDetailsForHookEditor(sceneIdx, hid),
      "hookMgr"
    );
  } else {
    clearHookLevelNarrationPipDetailFields("hookMgr");
  }
  syncHookMgrNarrationPipOptsVisibility();

  const pbs = $("hookMgr_media_playback_speed");
  if (pbs) {
    if (perHookHasKey(per, "media_playback_speed")) {
      pbs.value = perHookFormNumberStr(per, "media_playback_speed");
    } else if (perHookHasKey(per, "playback_speed")) {
      pbs.value = perHookFormNumberStr(per, "playback_speed");
    } else {
      pbs.value = "";
    }
  }

  const du = $("hookMgrDurationSec");
  const mud = $("hookMgrMediaDurationSec");
  const dStr = perHookFormNumberStr(per, "duration_sec");
  if (kind === "text") {
    if (du) du.value = dStr;
    if (mud) mud.value = "";
  } else {
    if (du) du.value = "";
    if (mud) mud.value = dStr;
  }

  syncHookMgrKindUI();
}

/** 刷新管理 hooks 弹窗内的 id 下拉与表单（不关弹窗）。 */
function refreshHookMgrDialogContents(sceneIdx) {
  if (!cfg || sceneIdx < 0) return;
  applyHookMgrValidation(null);
  const sc = cfg.scenes[sceneIdx];
  const text = sceneTextForHookMgrScene(sceneIdx);
  const fromText = collectHookIdsFromText(text);
  const fromObj =
    sc && sc.hooks && typeof sc.hooks === "object" ? Object.keys(sc.hooks) : [];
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
    const prev = sel.value;
    ids.forEach((id) => {
      const o = document.createElement("option");
      o.value = id;
      o.textContent = formatHookMgrOptionLabel(
        id,
        extractHookInnerById(text, id)
      );
      sel.appendChild(o);
    });
    sel.value = prev && ids.includes(prev) ? prev : ids[0];
    fillHookMgrForm(sceneIdx, sel.value);
  }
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
  refreshHookMgrDialogContents(sceneIdx);
  const sel = $("hookMgrSelect");
  if (sel) {
    sel.onchange = () => {
      const hid = sel.value;
      if (hid) fillHookMgrForm(hookMgrSceneIdx, hid);
    };
  }
  const dlg = $("hookMgrDlg");
  if (dlg && typeof dlg.showModal === "function") dlg.showModal();
  else alert("当前浏览器不支持 dialog。");
}

function applyMaterialHintAiFromHookMgrForm(o) {
  const el = $("hookMgrMaterialHintAi");
  applyMaterialHintToObject(o, el && el.value != null ? el.value : "");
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
    const innerNameRaw = (
      $("hookMgrInnerName") && $("hookMgrInnerName").value || ""
    ).trim();
    const innerNameErrs = validateHookInnerText(innerNameRaw);
    if (innerNameErrs.length) {
      applyHookMgrValidation(innerNameErrs, ["hookMgrInnerName"]);
      return;
    }
    if (!innerNameRaw) {
      applyHookMgrValidation(
        ["请填写钩内文案名称。"],
        ["hookMgrInnerName"]
      );
      return;
    }
    applyHookOverlayTextToCfg(o, "hookMgr");
    if (!getHookOverlayTextFromForm("hookMgr")) {
      applyHookMgrValidation(
        ["纯文案叠层须填写「真实叠层文案」。"],
        ["hookMgrOverlayText"]
      );
      return;
    }
    const lrPkMgr = getHookLrPresetFromForm("hookMgr");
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
    if (!lrPkMgr) {
      const yv = ($("hookMgrY") && $("hookMgrY").value || "").trim();
      if (yv) o.y = yv;
      const bxcol = ($("hookMgrBoxcolor") && $("hookMgrBoxcolor").value || "").trim();
      if (bxcol) o.boxcolor = bxcol;
      const bbwv = ($("hookMgrBoxborderw") && $("hookMgrBoxborderw").value || "").trim();
      if (bbwv !== "") {
        const x = parseInt(bbwv, 10);
        if (!Number.isNaN(x)) o.boxborderw = x;
      }
      const boxMgr = $("hookMgrBox");
      if (boxMgr && cfg) {
        const defBox = hookDrawtextBoxTruthy(
          getMergedHookCfg(sceneIdx, hid).box
        );
        if (!!boxMgr.checked !== defBox) o.box = !!boxMgr.checked;
      }
    }
    const hkf = ($("hookMgrHookFont") && $("hookMgrHookFont").value || "").trim();
    if (hkf) o.font = hkf;
    const fcv = ($("hookMgrFontColor") && $("hookMgrFontColor").value || "").trim();
    if (fcv) o.font_color = fcv;
    const brw = ($("hookMgrBorderW") && $("hookMgrBorderW").value || "").trim();
    if (brw !== "") {
      const x = parseInt(brw, 10);
      if (!Number.isNaN(x)) o.border_w = x;
    }
    applyHookLrLayoutFieldsToCfg(o, "hookMgr");
    setHookInnerNameInSceneText(sceneIdx, hid, innerNameRaw);
    if ($("hookMgrClearHw")) {
      o.is_clear_before_hotwords = !!$("hookMgrClearHw").checked;
    }
    if ($("hookMgrClearHooks")) {
      o.is_clear_before_hooks = !!$("hookMgrClearHooks").checked;
    }
    applyHookMotionToCfgObject(
      o,
      "hookMgrHookEnter",
      "hookMgrHookExit",
      "hookMgrHookAnimDur"
    );
    applyHookSfxToCfgObject(o, {
      sfxEnterBase: "hookMgrSfxEnterBase",
      sfxExitBase: "hookMgrSfxExitBase",
      enter: "hookMgrSfxEnter",
      exit: "hookMgrSfxExit",
      enterGain: "hookMgrSfxEnterGainDb",
      exitGain: "hookMgrSfxExitGainDb",
      enterMax: "hookMgrSfxEnterMaxDur",
      exitMax: "hookMgrSfxExitMaxDur",
      sfxEnterRowId: "hookMgrSfxEnterPathRow",
      sfxExitRowId: "hookMgrSfxExitPathRow",
    });
    const pipMgrT = collectHookLevelNarrationPipFromForm(
      "hookMgrNarrationPip",
      "hookMgr"
    );
    if (pipMgrT !== undefined) o.narration_pip = pipMgrT;
    const prevHookCfg = sc.hooks[hid];
    sc.hooks[hid] = o;
    if (
      !("overlay_segments" in o) &&
      prevHookCfg &&
      typeof prevHookCfg === "object" &&
      Array.isArray(prevHookCfg.overlay_segments) &&
      prevHookCfg.overlay_segments.length
    ) {
      const clean = prevHookCfg.overlay_segments
        .map((x) => String(x != null ? x : "").trim())
        .filter(Boolean);
      if (clean.length) sc.hooks[hid].overlay_segments = clean;
    }
  } else {
    const mediaRow = $("hookMgrMediaPathRow");
    const explicitNoMedia = mediaRow && pathRowIsExplicitOff(mediaRow);
    if (!explicitNoMedia) {
      const pathErrs = validateHookMediaResourcePath(
        "hookMgrVideo",
        getHookMgrMaterialBaseFromUi
      );
      if (pathErrs.length) {
        applyHookMgrValidation(pathErrs, [
          "hookMgr_material_base",
          "hookMgrVideo",
        ]);
        return;
      }
    }
    applyHookMgrValidation(null);
    const o = buildHookMediaCfgFromForm("hookMgr");
    const prevHookCfgMedia = sc.hooks[hid];
    sc.hooks[hid] = o;
    if (
      !("overlay_segments" in o) &&
      prevHookCfgMedia &&
      typeof prevHookCfgMedia === "object" &&
      Array.isArray(prevHookCfgMedia.overlay_segments) &&
      prevHookCfgMedia.overlay_segments.length
    ) {
      const clean = prevHookCfgMedia.overlay_segments
        .map((x) => String(x != null ? x : "").trim())
        .filter(Boolean);
      if (clean.length) sc.hooks[hid].overlay_segments = clean;
    }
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
  applyHookMgrValidation(null);
  const dlg = $("hookMgrDlg");
  if (dlg) dlg.close();
}

async function commitHookDelete() {
  const sceneIdx = hookMgrSceneIdx;
  const sel = $("hookMgrSelect");
  if (!cfg || sceneIdx < 0 || !sel || !sel.value) return;
  const hid = sel.value;
  if (
    !(await showSiteConfirm(
      "将从口播中删除该 id 的整块 &lt;hook&gt;…&lt;/hook&gt;（**含沟内**），并从 hooks." +
        escapeHtmlPlain(hid) +
        " 移除配置。沟内为叠层提要，非须念出口的口播句子。",
      { title: "删除钩子", okText: "确认删除", danger: true }
    ))
  ) {
    return;
  }
  const sc = cfg.scenes[sceneIdx];
  sc.text = removeHookMarkersForId(sc.text != null ? String(sc.text) : "", hid);
  if (sc.hooks && typeof sc.hooks === "object") {
    delete sc.hooks[hid];
  }
  /** 必须先重绘口播框：否则 persist 里的 collect 会用旧 textarea 覆盖已去钩的 sc.text */
  renderSingleSceneEditor();
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  refreshHookMgrDialogContents(sceneIdx);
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
  };
}

/** 与热词编辑表单字段一致；其余键走「其他字段」JSON。纯文案热词叠层键已删，旧键会出现在「其他字段」直至保存剔除。 */
const HW_KNOWN_KEYS = new Set([
  "text",
  "subtitle_match",
  "duration_sec",
  "offset_sec",
  "subtitle_match_occurrence",
  "timing_mode",
  "ink_color",
  "ink_progress",
  "ink_progress_duration_sec",
  "subtitle_ink_progress",
  "subtitle_ink_sync_speech",
  "emphasis_scale",
  "emphasis_boost_px",
  "subtitle_emphasis_scale",
  "subtitle_emphasis_boost_px",
  "sfx",
  "sfx_gain_db",
  "sfx_max_duration_sec",
  "media",
  "media_fill_canvas",
  "media_placement",
  "center_media_max_w_px",
  "center_media_max_h_px",
  "media_playback_speed",
  "mute_video",
  "t_in_sec",
  "t_out_sec",
  "x",
  "y",
  "media_group",
  "material_hint",
]);

/** 与模版字段 material_hint 对应；渲染忽略；兼容旧键 _material_hint_ai。 */
const MATERIAL_HINT_KEY = "material_hint";
const MATERIAL_HINT_LEGACY_KEYS = ["_material_hint_ai"];

function readMaterialHintFromObject(obj) {
  if (!obj || typeof obj !== "object") return "";
  const cur = obj[MATERIAL_HINT_KEY];
  if (cur != null && String(cur).trim()) return String(cur).trim();
  for (let i = 0; i < MATERIAL_HINT_LEGACY_KEYS.length; i++) {
    const k = MATERIAL_HINT_LEGACY_KEYS[i];
    if (obj[k] != null && String(obj[k]).trim()) return String(obj[k]).trim();
  }
  return "";
}

function applyMaterialHintToObject(o, rawText) {
  if (!o || typeof o !== "object") return;
  for (let i = 0; i < MATERIAL_HINT_LEGACY_KEYS.length; i++) {
    delete o[MATERIAL_HINT_LEGACY_KEYS[i]];
  }
  const t = String(rawText || "").trim();
  if (t) o[MATERIAL_HINT_KEY] = t;
  else delete o[MATERIAL_HINT_KEY];
}

/** MiniMax hooks[] 回填时忽略的编排键（非管线落盘字段）。 */
const HOOK_AI_RESPONSE_META_KEYS = new Set([
  "wrap_phrase",
  "insert_before_text",
  "insert_after_text",
  "occurrence",
  "inner_overlay",
  "suggested_hook_id",
  "kind",
]);

/** 管线 + 钩子管理表单（纯文案钩）可用的标准键 — 取自合并配置与 AI 分项。含 overlay_segments：顺序叠层建议文案（string[]），与 material_hint 并列供后续分段动画。 */
const HOOK_TEXT_PIPELINE_FIELD_KEYS = new Set([
  "duration_sec",
  "font_size",
  "y",
  "font",
  "font_color",
  "border_w",
  "boxcolor",
  "boxborderw",
  "box",
  "is_clear_before_hotwords",
  "is_clear_before_hooks",
  "hook_enter",
  "hook_exit",
  "hook_anim_duration_sec",
  "hook_enter_duration_sec",
  "hook_exit_duration_sec",
  "hook_enter_preset",
  "hook_exit_preset",
  "enter_preset",
  "exit_preset",
  "sfx_enter",
  "sfx_exit",
  "sfx_enter_gain_db",
  "sfx_exit_gain_db",
  "sfx_enter_max_duration_sec",
  "sfx_exit_max_duration_sec",
  "hook_sfx_enter",
  "hook_sfx_exit",
  "hook_sfx_enter_gain_db",
  "hook_sfx_exit_gain_db",
  "hook_sfx_enter_max_duration_sec",
  "hook_sfx_exit_max_duration_sec",
  "is_mute_bgm",
  "overlay_segments",
  "overlay_stack_preset",
  "hook_lr_layout_preset",
]);

/** 媒体钩标准键（与 hook 管理表单 / pipeline 对齐）。 */
const HOOK_MEDIA_PIPELINE_FIELD_KEYS = new Set([
  "video",
  "image",
  "path",
  "duration_sec",
  "media_fill_canvas",
  "media_size",
  "media_playback_speed",
  "mute_video",
  "low_volume",
  "is_mixin_timeline",
  "is_mute_bgm",
  "is_clear_before_hotwords",
  "is_clear_before_hooks",
  "span_next_scene",
  "hook_enter",
  "hook_exit",
  "hook_anim_duration_sec",
  "hook_enter_duration_sec",
  "hook_exit_duration_sec",
  "hook_enter_preset",
  "hook_exit_preset",
  "enter_preset",
  "exit_preset",
  "sfx_enter",
  "sfx_exit",
  "sfx_enter_gain_db",
  "sfx_exit_gain_db",
  "sfx_enter_max_duration_sec",
  "sfx_exit_max_duration_sec",
  "hook_sfx_enter",
  "hook_sfx_exit",
  "narration_pip",
  "overlay_segments",
  "overlay_stack_preset",
]);

/** MiniMax 回填：text 钩与 media 叠层字段互斥（对齐 pipeline_07 append_scene_hooks_to_visual_bundle）。 */
const HOOK_AI_STRIP_MEDIA_KEYS_FROM_TEXT = new Set([
  "video",
  "image",
  "path",
  "img",
  "media_fill_canvas",
  "media_size",
  "mute_video",
  "media_playback_speed",
  "low_volume",
  "is_mixin_timeline",
]);

/** media 钩：沟内字面已写入正文 &lt;hook&gt;，不写 hooks.text，也不带纯 drawtext 排版键除非用户手改模版。 */
const HOOK_AI_STRIP_TEXT_LAYOUT_KEYS_FROM_MEDIA = new Set([
  "text",
  "font",
  "font_size",
  "font_family",
  "font_name",
  "fontfile",
  "font_color",
  "y",
  "border_w",
  "boxcolor",
  "boxborderw",
  "box",
]);

function finalizeAiHookConfigByKind(kind, hookObj) {
  if (!hookObj || typeof hookObj !== "object") return;
  const media = String(kind || "text").toLowerCase() === "media";
  if (!media) {
    for (const k of HOOK_AI_STRIP_MEDIA_KEYS_FROM_TEXT) {
      delete hookObj[k];
    }
    delete hookObj.text;
    return;
  }
  for (const k of HOOK_AI_STRIP_TEXT_LAYOUT_KEYS_FROM_MEDIA) {
    delete hookObj[k];
  }
}

/**
 * 纠正常见错位：audio/foo/audio/bar → audio/bar（管线按仓库根解析）。
 */
function normalizeAiRelativeAudioPathStr(s) {
  const t = s != null ? String(s).trim() : "";
  if (!t) return "";
  let x = t.replace(/^\/+/g, "");
  x = x.replace(/\baudio\/([\w.-]+\/)?audio\//g, "audio/");
  return x;
}

function normalizeHookSfxBlockPaths(blk) {
  if (!blk || typeof blk !== "object" || Array.isArray(blk)) return blk;
  const o = { ...blk };
  for (const nk of ["path", "sfx", "audio"]) {
    if (o[nk] != null && typeof o[nk] === "string")
      o[nk] = normalizeAiRelativeAudioPathStr(o[nk]);
  }
  return o;
}

function normalizeHookSfxNestedPaths(hs) {
  if (!hs || typeof hs !== "object" || Array.isArray(hs)) return hs;
  const o = {};
  for (const side of ["enter", "exit"]) {
    const b = hs[side];
    if (!b) continue;
    if (typeof b === "string")
      o[side] = normalizeAiRelativeAudioPathStr(b);
    else if (typeof b === "object" && !Array.isArray(b))
      o[side] = normalizeHookSfxBlockPaths(b);
  }
  return o;
}

/** 拷贝合并后的纯文案钩子标量字段（新作 hook id 时已含 hooks_defaults + 本分镜 hooks 顶层标量）。 */
function copyTextHookBaselineFromMerged(sceneIdx, hid) {
  const m = getMergedHookCfg(sceneIdx, hid);
  const o = {};
  if (!m || typeof m !== "object") return o;
  for (const k of HOOK_TEXT_PIPELINE_FIELD_KEYS) {
    if (!Object.prototype.hasOwnProperty.call(m, k)) continue;
    const v = m[k];
    if (v === undefined) continue;
    if (v === null) {
      if (
        k === "sfx_enter" ||
        k === "sfx_exit" ||
        k === "video" ||
        k === "image"
      )
        continue;
      o[k] = null;
      continue;
    }
    const t = typeof v;
    if (t === "string" || t === "number" || t === "boolean") {
      o[k] =
        k === "sfx_enter" || k === "sfx_exit" || String(k).includes("hook_sfx_")
          ? normalizeAiRelativeAudioPathStr(v) ||
            (k === "sfx_enter" || k === "sfx_exit" ? v : "")
          : v;
      continue;
    }
  }
  if (Array.isArray(m.overlay_segments) && m.overlay_segments.length) {
    const clean = m.overlay_segments
      .map((x) => String(x != null ? x : "").trim())
      .filter(Boolean);
    if (clean.length) o.overlay_segments = clean;
  }
  if (m.hook_sfx != null && typeof m.hook_sfx === "object" && !Array.isArray(m.hook_sfx)) {
    try {
      o.hook_sfx = normalizeHookSfxNestedPaths(JSON.parse(JSON.stringify(m.hook_sfx)));
    } catch (e) {
      /* ignore */
    }
  }
  const np = m.narration_pip;
  if (np === true || (np && typeof np === "object" && !Array.isArray(np))) {
    o.narration_pip =
      typeof np === "object" ? { ...np } : true;
  }
  return o;
}

/** 媒体钩 baseline：同上，偏 video/image/sfx / 叠层共用键。 */
function copyMediaHookBaselineFromMerged(sceneIdx, hid) {
  const m = getMergedHookCfg(sceneIdx, hid);
  const o = {};
  if (!m || typeof m !== "object") return o;
  for (const k of HOOK_MEDIA_PIPELINE_FIELD_KEYS) {
    if (!Object.prototype.hasOwnProperty.call(m, k)) continue;
    const v = m[k];
    if (v === undefined) continue;
    if (v === null) {
      o[k] = null;
      continue;
    }
    if (
      k === "video" ||
      k === "image" ||
      k === "path" ||
      (typeof v === "string" &&
        (k === "sfx_enter" ||
          k === "sfx_exit" ||
          String(k).startsWith("hook_sfx")))
    ) {
      if (typeof v === "string")
        o[k] =
          k === "sfx_enter" || k === "sfx_exit"
            ? normalizeAiRelativeAudioPathStr(v) || v
            : v;
      else o[k] = v;
      continue;
    }
    if (typeof v === "number" || typeof v === "boolean") {
      o[k] = v;
      continue;
    }
    if (k === "media_size" && typeof v === "object" && !Array.isArray(v)) {
      o.media_size = { ...v };
      continue;
    }
  }
  if (Array.isArray(m.overlay_segments) && m.overlay_segments.length) {
    const clean = m.overlay_segments
      .map((x) => String(x != null ? x : "").trim())
      .filter(Boolean);
    if (clean.length) o.overlay_segments = clean;
  }
  if (
    typeof m.overlay_stack_preset === "string" &&
    m.overlay_stack_preset.trim()
  )
    o.overlay_stack_preset = m.overlay_stack_preset.trim();
  if (m.hook_sfx != null && typeof m.hook_sfx === "object" && !Array.isArray(m.hook_sfx)) {
    try {
      o.hook_sfx = normalizeHookSfxNestedPaths(JSON.parse(JSON.stringify(m.hook_sfx)));
    } catch (e) {
      /* ignore */
    }
  }
  const np = m.narration_pip;
  if (np === true || (np && typeof np === "object" && !Array.isArray(np))) {
    o.narration_pip = typeof np === "object" ? { ...np } : true;
  }
  return o;
}

/** 仅从 AI hooks[] 分项提取管线标准键（含音效路径规整）。 */
function pickPipelineHookFieldsFromAi(kind, item) {
  const out = {};
  if (!item || typeof item !== "object") return out;
  const allow =
    String(kind || "text").toLowerCase() === "media"
      ? HOOK_MEDIA_PIPELINE_FIELD_KEYS
      : HOOK_TEXT_PIPELINE_FIELD_KEYS;
  for (const [kRaw, raw] of Object.entries(item)) {
    if (HOOK_AI_RESPONSE_META_KEYS.has(kRaw)) continue;
    if (MATERIAL_HINT_LEGACY_KEYS.includes(kRaw) || kRaw === MATERIAL_HINT_KEY)
      continue;
    if (kRaw === "hook_sfx") {
      if (raw != null && typeof raw === "object" && !Array.isArray(raw)) {
        out.hook_sfx = normalizeHookSfxNestedPaths(
          JSON.parse(JSON.stringify(raw))
        );
      }
      continue;
    }
    if (!allow.has(kRaw)) continue;
    if (raw === undefined) continue;
    if (
      raw === null &&
      !(
        kRaw === "sfx_enter" ||
        kRaw === "sfx_exit" ||
        kRaw === "video" ||
        kRaw === "image"
      )
    ) {
      out[kRaw] = null;
      continue;
    }
    if (raw !== null && typeof raw === "object" && !Array.isArray(raw)) {
      if (kRaw === "media_size") {
        const ms = {};
        for (const [sk, sv] of Object.entries(raw)) {
          let n = sv;
          if (typeof sv === "string") {
            const p = parseFloat(sv);
            if (Number.isNaN(p)) continue;
            n = p;
          }
          if (typeof n === "number" && !Number.isNaN(n)) ms[sk] = n;
        }
        if (Object.keys(ms).length > 0) out.media_size = ms;
      } else if (kRaw === "narration_pip") out.narration_pip = { ...raw };
      continue;
    }
    if (
      typeof raw === "string" &&
      (kRaw === "sfx_enter" ||
        kRaw === "sfx_exit" ||
        String(kRaw).includes("hook_sfx_"))
    ) {
      const n = normalizeAiRelativeAudioPathStr(raw);
      if (n) out[kRaw] = n;
      continue;
    }
    if (kRaw === "overlay_segments") {
      if (Array.isArray(raw)) {
        const clean = raw
          .map((x) => String(x != null ? x : "").trim())
          .filter(Boolean);
        if (clean.length) out.overlay_segments = clean;
      }
      continue;
    }
    if (
      typeof raw === "string" ||
      typeof raw === "boolean" ||
      typeof raw === "number"
    ) {
      const numKeys = new Set([
        "duration_sec",
        "font_size",
        "border_w",
        "boxborderw",
        "hook_anim_duration_sec",
        "hook_enter_duration_sec",
        "hook_exit_duration_sec",
        "sfx_enter_gain_db",
        "sfx_exit_gain_db",
        "sfx_enter_max_duration_sec",
        "sfx_exit_max_duration_sec",
        "low_volume",
        "media_playback_speed",
      ]);
      if (numKeys.has(kRaw) && typeof raw === "string") {
        const n = parseFloat(raw);
        if (!Number.isNaN(n)) out[kRaw] = n;
        continue;
      }
      if (numKeys.has(kRaw) && typeof raw === "number") out[kRaw] = raw;
      else if (
        typeof raw === "string" ||
        typeof raw === "boolean" ||
        typeof raw === "number"
      )
        out[kRaw] = raw;
      continue;
    }
  }
  return out;
}

/** 仅从 AI hotwords[] 分项提取模版标准键（不覆盖 phrase → text/subtitle_match）。 */
function pickPipelineHotwordFieldsFromAi(item) {
  const out = {};
  if (!item || typeof item !== "object") return out;
  for (const [kRaw, raw] of Object.entries(item)) {
    if (
      kRaw === "phrase" ||
      kRaw === "occurrence" ||
      kRaw === "kind" ||
      kRaw === MATERIAL_HINT_KEY
    )
      continue;
    if (!HW_KNOWN_KEYS.has(kRaw)) continue;
    if (kRaw === "text" || kRaw === "subtitle_match") continue;
    if (raw === undefined) continue;
    if (kRaw === "sfx" && typeof raw === "string") {
      const n = normalizeAiRelativeAudioPathStr(raw);
      if (n) out.sfx = n;
      continue;
    }
    if (
      raw !== null &&
      typeof raw === "object" &&
      !Array.isArray(raw) &&
      kRaw !== "media_group"
    )
      continue;
    if (
      typeof raw === "string" ||
      typeof raw === "boolean" ||
      typeof raw === "number" ||
      Array.isArray(raw)
    ) {
      if (
        (kRaw === "duration_sec" ||
          kRaw === "offset_sec" ||
          kRaw === "sfx_gain_db" ||
          kRaw === "sfx_max_duration_sec" ||
          kRaw === "media_playback_speed" ||
          kRaw === "subtitle_match_occurrence" ||
          kRaw === "t_in_sec" ||
          kRaw === "t_out_sec" ||
          kRaw === "subtitle_emphasis_scale" ||
          kRaw === "emphasis_scale") &&
        typeof raw === "number"
      ) {
        out[kRaw] = raw;
        continue;
      }
      if (
        typeof raw === "string" &&
        (kRaw === "duration_sec" ||
          kRaw === "offset_sec" ||
          kRaw === "sfx_gain_db" ||
          kRaw === "sfx_max_duration_sec" ||
          kRaw === "media_playback_speed" ||
          kRaw === "subtitle_match_occurrence" ||
          kRaw === "t_in_sec" ||
          kRaw === "t_out_sec")
      ) {
        const n = parseFloat(raw);
        if (!Number.isNaN(n)) out[kRaw] = n;
        continue;
      }
      out[kRaw] = raw;
    }
  }
  return out;
}

/** 热词默认配置卡片：表单直接编辑的键；其余留在「其他字段 JSON」。 */
const HW_HOTWORDS_DEFAULTS_MANAGED = new Set([
  "ink_color",
  "emphasis_scale",
  "emphasis_boost_px",
  "ink_progress",
  "ink_progress_duration_sec",
  "sfx",
  "sfx_gain_db",
  "sfx_max_duration_sec",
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
      "当前：纯文案热词 — 匹配串在本行字幕内高亮（默认相对字幕约 1.1 倍字号、可改 emphasis_scale；颜色与 KTV 染色）。下方「字幕行内高亮」可编辑。可选词级音效。",
    media:
      "当前：单条画中素材 — 素材根与 media 路径同一行（前根后相对路径/浏览）；不显示纯文案高亮与多格列表。",
    media_group:
      "当前：多格素材 — 仅编辑 media_group 各格；不显示单条 media 与纯文案高亮表单。",
  };
  el.textContent = lines[kind] || "";
}

/** 单条 media：根路径输入与 media 同行；多格：同一输入框移到多格区顶部。 */
function placeMaterialBaseInput(kind) {
  const wrap = $("hwMaterialBaseWrap");
  const hostMedia = $("hwMaterialBaseHostMedia");
  const hostGroup = $("hwMaterialBaseHostGroup");
  const mgWrap = $("hwMgMaterialBaseWrap");
  if (!wrap || !hostMedia || !hostGroup) return;
  if (kind === "media_group") {
    hostGroup.appendChild(wrap);
    if (mgWrap) mgWrap.hidden = false;
  } else {
    hostMedia.appendChild(wrap);
    if (mgWrap) mgWrap.hidden = true;
  }
}

function setHwKindUI(kind, mergedOpt) {
  document.querySelectorAll('#hwDlgForm input[name="hwKind"]').forEach((r) => {
    r.checked = r.value === kind;
  });
  document.querySelectorAll("#hwDlgForm .hw-panel[data-hwf-mode]").forEach((panel) => {
    const m = panel.getAttribute("data-hwf-mode");
    const show =
      m === "text" || m === "text_layout"
        ? kind === "text"
        : m === "media_timing"
          ? kind === "media" || kind === "media_group"
          : m === kind;
    panel.hidden = !show;
    panel.classList.toggle("hw-panel--hidden", !show);
  });
  placeMaterialBaseInput(kind);
  updateHwKindContextHint(kind);
  let merged = mergedOpt;
  if (merged == null && hwEditSceneIdx >= 0 && hwEditHotwordIdx >= 0 && cfg) {
    const sc = cfg.scenes[hwEditSceneIdx];
    const item =
      sc && Array.isArray(sc.hotwords) ? sc.hotwords[hwEditHotwordIdx] : null;
    if (item) {
      const def = getEffectiveHotwordsDefaults(cfg, hwEditSceneIdx);
      merged = { ...def, ...item };
    }
  }
  if (merged) {
    fillHotwordForm(merged);
    if (kind === "media_group") {
      renderMediaGroupList(merged.media_group);
    } else {
      renderMediaGroupList(undefined);
    }
  }
  refreshHotwordSfxFieldsetVisibility();
  refreshHotwordAdvancedFieldsetVisibility();
  refreshHotwordMediaPlaybackSpeedVisibility();
  refreshHotwordMediaPlacementSizeVisibility();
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
    if (isVideoPath(path)) {
      const spdInp = row.querySelector(".hw-mg-playback-speed");
      const spdRaw = spdInp && spdInp.value != null ? String(spdInp.value).trim() : "";
      if (spdRaw !== "") {
        const n = parseFloat(spdRaw);
        if (!Number.isNaN(n)) o.media_playback_speed = n;
      }
    }
    out.push(o);
  });
  return out;
}

function addMediaGroupRow(path, sm, mediaPlaybackSpeed) {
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
  btnBr.title = "系统文件选择（可看预览）；通常只得到文件名";
  setButtonIconContent(btnBr, UI_ICONS.folder, "浏览…");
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
  inpSm.placeholder = "本格覆盖匹配，不写沿用父级 subtitle_match";
  inpSm.value = sm != null ? String(sm) : "";
  labSm.appendChild(spSm);
  labSm.appendChild(inpSm);

  const labSpd = document.createElement("label");
  labSpd.className = "hw-fld hw-mg-speed-fld";
  labSpd.hidden = true;
  labSpd.setAttribute("aria-hidden", "true");
  const spSpd = document.createElement("span");
  spSpd.className = "hw-lbl";
  spSpd.innerHTML = "视频倍速 <code>media_playback_speed</code>（仅视频）";
  const inpSpd = document.createElement("input");
  inpSpd.type = "number";
  inpSpd.className = "hw-mg-playback-speed";
  inpSpd.step = "any";
  inpSpd.min = "0.05";
  inpSpd.max = "20";
  inpSpd.placeholder = "1.0";
  const spdInit =
    mediaPlaybackSpeed != null && mediaPlaybackSpeed !== ""
      ? String(mediaPlaybackSpeed)
      : "";
  inpSpd.value = spdInit;
  labSpd.appendChild(spSpd);
  labSpd.appendChild(inpSpd);

  const btnDel = document.createElement("button");
  btnDel.type = "button";
  btnDel.className = "btn-mini hw-mg-del";
  setButtonIconContent(btnDel, UI_ICONS.trash, "删除本格");

  inner.appendChild(labPath);
  inner.appendChild(labSm);
  inner.appendChild(labSpd);
  inner.appendChild(btnDel);
  row.appendChild(inner);
  list.appendChild(row);

  const onPathMaybeVideo = () => {
    updateHwMgRowSpeedVisibility(row);
  };
  inpPath.addEventListener("input", onPathMaybeVideo);
  inpPath.addEventListener("change", onPathMaybeVideo);

  wireMediaPathPickerElements(
    inpPath,
    btnBr,
    inpFile,
    getHotwordMaterialBaseFromUi
  );
  btnDel.addEventListener("click", () => {
    row.remove();
    if (!list.querySelector(".hw-mg-row")) {
      addMediaGroupRow("", "", "");
    }
  });
  onPathMaybeVideo();
}

function renderMediaGroupList(arr, stripBaseGuess) {
  const list = $("hwMediaGroupList");
  if (!list) return;
  list.replaceChildren();
  const raw = Array.isArray(arr) ? arr : [];
  const guessStr =
    stripBaseGuess != null && String(stripBaseGuess).trim() !== ""
      ? trimMaterialSlashes(String(stripBaseGuess))
      : "";
  const getGuess = () => guessStr || getHotwordMaterialBaseFromUi();

  const items = [];
  raw.forEach((el) => {
    if (typeof el === "string" && el.trim()) {
      items.push({ fullPath: el.trim(), sm: "", spd: "" });
    } else if (el && typeof el === "object") {
      const p = String(
        el.path || el.media || el.image || el.video || ""
      ).trim();
      const sm = String(el.subtitle_match || "").trim();
      const spd =
        el.media_playback_speed != null
          ? el.media_playback_speed
          : el.playback_speed != null
            ? el.playback_speed
            : "";
      if (p) items.push({ fullPath: p, sm, spd });
    }
  });

  if (items.length === 0) {
    addMediaGroupRow("", "", "");
    return;
  }

  let sharedBase = "";
  let established = false;
  items.forEach((it) => {
    const full = trimMaterialSlashes(String(it.fullPath || ""));
    if (!full) return;
    let relOut;
    if (!established) {
      const s = splitMediaPathForForm(full, getGuess);
      sharedBase = s.base;
      relOut = s.rel;
      if (sharedBase) {
        const hb = $("hwf_material_base");
        if (hb) hb.value = sharedBase;
      }
      established = true;
    } else {
      relOut = stripMaterialBasePrefix(full, sharedBase);
      if (relOut === full && sharedBase) relOut = full;
    }
    addMediaGroupRow(relOut, it.sm, it.spd);
  });

  if (!list.querySelector(".hw-mg-row")) {
    addMediaGroupRow("", "", "");
  }
}

function wireMediaGroupAdd() {
  const b = $("hwGroupAdd");
  if (b) {
    b.addEventListener("click", () => addMediaGroupRow("", "", ""));
  }
}

const CS_MATERIAL_BASE_KEY = "videoWorkCsMaterialBase";
const CS_SFX_BASE_KEY = "videoWorkCsSfxBase";
/** 热词默认配置卡片「音效根」本地记忆（与弹窗内 hwf_sfx_base 分离）。 */
const CS_HOTWORDS_DEFAULTS_SFX_BASE_KEY = "videoWorkCsHotwordsDefaultsSfxBase";
/** 钩子叠层音效目录：各输入框 blur 时写入同一键作默认填充（与热词 sfx 的 videoWorkCsSfxBase 分离）。 */
const CS_HOOK_SFX_BASE_KEY = "videoWorkCsHookSfxBase";

/** 与管线常见视频后缀一致；用于 UI 是否展示 media_playback_speed。 */
function isVideoPath(pathStr) {
  const leaf = String(pathStr || "")
    .trim()
    .split(/[/\\]/)
    .pop();
  if (!leaf) return false;
  return /\.(mp4|mov|webm|mkv|m4v|avi)$/i.test(leaf);
}

/** 钩子素材路径是否为静态图（与管线 is_image_file / hookMediaFieldKeyFromPath 一致，用于叠层时长 UI）。 */
function isImagePath(pathStr) {
  const s = String(pathStr || "").trim().toLowerCase();
  if (!s || isVideoPath(pathStr)) return false;
  return /\.(png|jpe?g|gif|webp|bmp|tif|tiff|svg)$/.test(s);
}

function updateHwMgRowSpeedVisibility(row) {
  if (!row || !row.querySelector) return;
  const fld = row.querySelector(".hw-mg-speed-fld");
  if (!fld) return;
  const base = getMaterialBaseFromUi();
  const rawPath = row.querySelector(".hw-mg-path")?.value?.trim() ?? "";
  const path = materialJoin(base, rawPath);
  const show = isVideoPath(path);
  fld.hidden = !show;
  fld.setAttribute("aria-hidden", show ? "false" : "true");
}

/**
 * 图/视频（media）：仅当素材路径为视频时显示「音量与轨道」与 mixin/BGM 行。
 * 静态图无音轨，不显示音量 fieldset。
 */
function refreshHookFormMediaVideoOnlyUI(prefix) {
  const fs = $(`${prefix}FieldsetVolumeTrack`);
  const rowMix = $(`${prefix}RowMixinBgm`);
  const hintMix = $(`${prefix}MixinBgmHint`);
  const rowPbs = $(`${prefix}PlaybackSpeedRow`);
  const kind = hookFormGetKind(prefix);
  if (kind !== "media") {
    if (fs) {
      fs.hidden = true;
      fs.setAttribute("aria-hidden", "true");
    }
    if (rowMix) {
      rowMix.hidden = true;
      rowMix.setAttribute("aria-hidden", "true");
    }
    if (hintMix) hintMix.hidden = true;
    if (rowPbs) {
      rowPbs.hidden = true;
      rowPbs.setAttribute("aria-hidden", "true");
    }
    return;
  }
  const pathRaw = ($(`${prefix}Video`) && $(`${prefix}Video`).value || "").trim();
  const full = materialJoin(hookFormGetMaterialBase(prefix), pathRaw);
  const show = !!(full && isVideoPath(full));
  if (fs) {
    fs.hidden = !show;
    fs.setAttribute("aria-hidden", show ? "false" : "true");
  }
  if (rowMix) {
    rowMix.hidden = !show;
    rowMix.setAttribute("aria-hidden", show ? "false" : "true");
  }
  if (hintMix) hintMix.hidden = show;
  if (rowPbs) {
    rowPbs.hidden = !show;
    rowPbs.setAttribute("aria-hidden", show ? "false" : "true");
  }
}

function refreshHookMgrMediaVideoOnlyUI() {
  refreshHookFormMediaVideoOnlyUI("hookMgr");
}

function refreshHookInsertPlaybackSpeedVisibility() {
  refreshHookFormMediaVideoOnlyUI("hookInsert");
}

const HOOK_MEDIA_OVERLAY_DURATION_PLACEHOLDER_DEFAULT = "默认约 1.5";
const HOOK_MEDIA_PLAYBACK_SPEED_DEFAULT = 1;
const HOOK_MEDIA_PLAYBACK_SPEED_MIN = 0.05;
const HOOK_MEDIA_PLAYBACK_SPEED_MAX = 20;
let hookMgrMediaDurationPlaceholderTimer = 0;
let hookMgrMediaDurationProbeGen = 0;
let hookMgrMediaSourceDurationSec = null;
let hookMgrMediaSourceDurationPath = "";
let hookInsertMediaDurationPlaceholderTimer = 0;
let hookInsertMediaDurationProbeGen = 0;
let hookInsertMediaSourceDurationSec = null;
let hookInsertMediaSourceDurationPath = "";

/** 与管线 ``_resolve_hook_media_playback_speed`` 一致：空或无效为 1，钳制 0.05–20。 */
function parseHookMediaPlaybackSpeedInput(el) {
  const raw = el && el.value != null ? String(el.value).trim() : "";
  if (raw === "") return HOOK_MEDIA_PLAYBACK_SPEED_DEFAULT;
  const n = parseFloat(raw);
  if (!Number.isFinite(n) || n <= 0) return HOOK_MEDIA_PLAYBACK_SPEED_DEFAULT;
  return Math.max(
    HOOK_MEDIA_PLAYBACK_SPEED_MIN,
    Math.min(HOOK_MEDIA_PLAYBACK_SPEED_MAX, n)
  );
}

function readHookMgrMediaPlaybackSpeedFromUi() {
  return parseHookMediaPlaybackSpeedInput($("hookMgr_media_playback_speed"));
}

function readHookInsertMediaPlaybackSpeedFromUi() {
  return parseHookMediaPlaybackSpeedInput($("hookInsert_media_playback_speed"));
}

/** 未写 duration_sec 时叠层时间窗：源时长 ÷ media_playback_speed（见 pipeline_07）。 */
function hookOverlayDurationFromSourceSec(sourceSec, playbackSpeed) {
  if (!(typeof sourceSec === "number" && Number.isFinite(sourceSec) && sourceSec > 0)) {
    return null;
  }
  const spd =
    typeof playbackSpeed === "number" &&
    Number.isFinite(playbackSpeed) &&
    playbackSpeed > 0
      ? playbackSpeed
      : HOOK_MEDIA_PLAYBACK_SPEED_DEFAULT;
  return sourceSec / spd;
}

function formatHookMediaDurationSecLabel(sec) {
  if (!(typeof sec === "number" && Number.isFinite(sec) && sec > 0)) return "";
  return sec >= 100 ? sec.toFixed(1) : sec >= 10 ? sec.toFixed(2) : sec.toFixed(3);
}

function formatHookMediaPlaybackSpeedLabel(spd) {
  if (!(typeof spd === "number" && Number.isFinite(spd) && spd > 0)) return "1";
  return spd >= 10 ? spd.toFixed(1) : spd >= 1 ? spd.toFixed(2) : spd.toFixed(3);
}

function formatHookMediaVideoDurationPlaceholder(sourceSec, opts = {}) {
  const eff = hookOverlayDurationFromSourceSec(sourceSec, opts.playbackSpeed);
  if (eff == null) return "视频（未写则取全长）";
  const effLabel = formatHookMediaDurationSecLabel(eff);
  const src = opts.sourceSec;
  const spd = opts.playbackSpeed;
  if (
    typeof src === "number" &&
    Number.isFinite(src) &&
    src > 0 &&
    typeof spd === "number" &&
    Number.isFinite(spd) &&
    Math.abs(spd - HOOK_MEDIA_PLAYBACK_SPEED_DEFAULT) > 1e-6
  ) {
    const srcLabel = formatHookMediaDurationSecLabel(src);
    const spdLabel = formatHookMediaPlaybackSpeedLabel(spd);
    return `视频默认 ${effLabel}s（源 ${srcLabel}s ÷ ${spdLabel}x，未写则取全长）`;
  }
  return `视频默认 ${effLabel}s（未写则取全长）`;
}

function applyHookMgrMediaDurationPlaceholderFromSource(sourceSec) {
  const inp = $("hookMgrMediaDurationSec");
  if (!inp) return;
  const speed = readHookMgrMediaPlaybackSpeedFromUi();
  inp.placeholder = formatHookMediaVideoDurationPlaceholder(sourceSec, {
    sourceSec,
    playbackSpeed: speed,
  });
}

function applyHookInsertMediaDurationPlaceholderFromSource(sourceSec) {
  const inp = $("hookInsertMediaDurationSec");
  if (!inp) return;
  const speed = readHookInsertMediaPlaybackSpeedFromUi();
  inp.placeholder = formatHookMediaVideoDurationPlaceholder(sourceSec, {
    sourceSec,
    playbackSpeed: speed,
  });
}

function clearHookMgrMediaSourceDurationCache() {
  hookMgrMediaSourceDurationPath = "";
  hookMgrMediaSourceDurationSec = null;
  hookMgrMediaDurationProbeGen += 1;
}

async function refreshHookMgrMediaDurationPlaceholder() {
  const inp = $("hookMgrMediaDurationSec");
  if (!inp) return;
  if (getHookMgrKind() !== "media") {
    clearHookMgrMediaSourceDurationCache();
    inp.placeholder = HOOK_MEDIA_OVERLAY_DURATION_PLACEHOLDER_DEFAULT;
    return;
  }
  const pathRaw = ($("hookMgrVideo") && $("hookMgrVideo").value || "").trim();
  const full = materialJoin(getHookMgrMaterialBaseFromUi(), pathRaw);
  if (!full || !isVideoPath(full)) {
    clearHookMgrMediaSourceDurationCache();
    inp.placeholder = HOOK_MEDIA_OVERLAY_DURATION_PLACEHOLDER_DEFAULT;
    return;
  }
  const speed = readHookMgrMediaPlaybackSpeedFromUi();
  if (
    full === hookMgrMediaSourceDurationPath &&
    hookMgrMediaSourceDurationSec != null &&
    Number.isFinite(hookMgrMediaSourceDurationSec)
  ) {
    applyHookMgrMediaDurationPlaceholderFromSource(hookMgrMediaSourceDurationSec);
    return;
  }
  const gen = ++hookMgrMediaDurationProbeGen;
  inp.placeholder = "读取视频时长…";
  try {
    const j = await api(
      "/api/workspace/media/duration?path=" + encodeURIComponent(full)
    );
    if (gen !== hookMgrMediaDurationProbeGen) return;
    const src =
      j && typeof j.duration_sec === "number" && j.duration_sec > 0
        ? j.duration_sec
        : null;
    if (src != null) {
      hookMgrMediaSourceDurationPath = full;
      hookMgrMediaSourceDurationSec = src;
    } else {
      clearHookMgrMediaSourceDurationCache();
      hookMgrMediaSourceDurationPath = full;
    }
    applyHookMgrMediaDurationPlaceholderFromSource(src);
  } catch (_) {
    if (gen !== hookMgrMediaDurationProbeGen) return;
    clearHookMgrMediaSourceDurationCache();
    inp.placeholder = "视频（未写则取全长）";
  }
}

function scheduleRefreshHookMgrMediaDurationPlaceholder() {
  clearTimeout(hookMgrMediaDurationPlaceholderTimer);
  hookMgrMediaDurationPlaceholderTimer = setTimeout(() => {
    void refreshHookMgrMediaDurationPlaceholder();
  }, 280);
}

function clearHookInsertMediaSourceDurationCache() {
  hookInsertMediaSourceDurationPath = "";
  hookInsertMediaSourceDurationSec = null;
  hookInsertMediaDurationProbeGen += 1;
}

async function refreshHookInsertMediaDurationPlaceholder() {
  const inp = $("hookInsertMediaDurationSec");
  if (!inp) return;
  if (getHookInsertKind() !== "media") {
    clearHookInsertMediaSourceDurationCache();
    inp.placeholder = HOOK_MEDIA_OVERLAY_DURATION_PLACEHOLDER_DEFAULT;
    return;
  }
  const pathRaw =
    ($("hookInsertVideo") && $("hookInsertVideo").value || "").trim();
  const full = materialJoin(getHookInsertMaterialBaseFromUi(), pathRaw);
  if (!full || !isVideoPath(full)) {
    clearHookInsertMediaSourceDurationCache();
    inp.placeholder = HOOK_MEDIA_OVERLAY_DURATION_PLACEHOLDER_DEFAULT;
    return;
  }
  const speed = readHookInsertMediaPlaybackSpeedFromUi();
  if (
    full === hookInsertMediaSourceDurationPath &&
    hookInsertMediaSourceDurationSec != null &&
    Number.isFinite(hookInsertMediaSourceDurationSec)
  ) {
    applyHookInsertMediaDurationPlaceholderFromSource(
      hookInsertMediaSourceDurationSec
    );
    return;
  }
  const gen = ++hookInsertMediaDurationProbeGen;
  inp.placeholder = "读取视频时长…";
  try {
    const j = await api(
      "/api/workspace/media/duration?path=" + encodeURIComponent(full)
    );
    if (gen !== hookInsertMediaDurationProbeGen) return;
    const src =
      j && typeof j.duration_sec === "number" && j.duration_sec > 0
        ? j.duration_sec
        : null;
    if (src != null) {
      hookInsertMediaSourceDurationPath = full;
      hookInsertMediaSourceDurationSec = src;
    } else {
      clearHookInsertMediaSourceDurationCache();
      hookInsertMediaSourceDurationPath = full;
    }
    applyHookInsertMediaDurationPlaceholderFromSource(src);
  } catch (_) {
    if (gen !== hookInsertMediaDurationProbeGen) return;
    clearHookInsertMediaSourceDurationCache();
    inp.placeholder = "视频（未写则取全长）";
  }
}

function scheduleRefreshHookInsertMediaDurationPlaceholder() {
  clearTimeout(hookInsertMediaDurationPlaceholderTimer);
  hookInsertMediaDurationPlaceholderTimer = setTimeout(() => {
    void refreshHookInsertMediaDurationPlaceholder();
  }, 280);
}

function refreshHookFormMediaOverlayDurationVisibility(prefix) {
  const row = $(`${prefix}RowMediaOverlayDuration`);
  if (!row) return;
  if (hookFormGetKind(prefix) !== "media") {
    row.hidden = true;
    row.setAttribute("aria-hidden", "true");
    if (prefix === "hookMgr") scheduleRefreshHookMgrMediaDurationPlaceholder();
    else scheduleRefreshHookInsertMediaDurationPlaceholder();
    return;
  }
  const pathRaw = ($(`${prefix}Video`) && $(`${prefix}Video`).value || "").trim();
  const full = materialJoin(hookFormGetMaterialBase(prefix), pathRaw);
  const show = !!(
    full &&
    (isImagePath(full) || isVideoPath(full))
  );
  row.hidden = !show;
  row.setAttribute("aria-hidden", show ? "false" : "true");
  if (prefix === "hookMgr") scheduleRefreshHookMgrMediaDurationPlaceholder();
  else scheduleRefreshHookInsertMediaDurationPlaceholder();
}

function refreshHookMgrMediaOverlayDurationVisibility() {
  refreshHookFormMediaOverlayDurationVisibility("hookMgr");
}

function refreshHookInsertMediaOverlayDurationVisibility() {
  refreshHookFormMediaOverlayDurationVisibility("hookInsert");
}

function refreshHotwordMediaPlaybackSpeedVisibility() {
  const kind = getHwKindFromUI();
  const wrap = $("hwMediaSpeedRow");
  const wrapMute = $("hwMediaMuteVideoRow");
  if (wrap) {
    if (kind !== "media") {
      wrap.hidden = true;
      wrap.setAttribute("aria-hidden", "true");
    } else {
      const base = getMaterialBaseFromUi();
      const rel = ($("hwf_media") && $("hwf_media").value) || "";
      const full = materialJoin(base, String(rel).trim());
      const show = isVideoPath(full);
      wrap.hidden = !show;
      wrap.setAttribute("aria-hidden", show ? "false" : "true");
    }
  }
  if (wrapMute) {
    if (kind !== "media") {
      wrapMute.hidden = true;
      wrapMute.setAttribute("aria-hidden", "true");
    } else {
      const base = getMaterialBaseFromUi();
      const rel = ($("hwf_media") && $("hwf_media").value) || "";
      const full = materialJoin(base, String(rel).trim());
      const show = isVideoPath(full);
      wrapMute.hidden = !show;
      wrapMute.setAttribute("aria-hidden", show ? "false" : "true");
    }
  }
  const list = $("hwMediaGroupList");
  if (list) {
    list.querySelectorAll(".hw-mg-row").forEach((row) =>
      updateHwMgRowSpeedVisibility(row)
    );
  }
}

/** 单条 media：铺满画布时不收集/不展示画中位置与小框尺寸。 */
function refreshHotwordMediaPlacementSizeVisibility() {
  const wrap = $("hwMediaPlacementSizeWrap");
  const fill = $("hwf_media_fill_canvas");
  if (!wrap || !fill) return;
  const kind = getHwKindFromUI();
  if (kind !== "media") {
    wrap.hidden = true;
    wrap.setAttribute("aria-hidden", "true");
    return;
  }
  const hide = !!fill.checked;
  wrap.hidden = hide;
  wrap.setAttribute("aria-hidden", hide ? "true" : "false");
}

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

const WS_MEDIA_NAME_RE =
  /\.(mp4|mov|webm|mkv|m4v|avi|png|jpe?g|gif|webp)$/i;
const WS_AUDIO_NAME_RE =
  /\.(wav|mp3|m4a|aac|flac|ogg|opus|wma)$/i;

function workspaceBrowseEntryVisible(entry, fileFilter) {
  if (!entry || entry.type === "dir") return true;
  if (!fileFilter) return true;
  if (fileFilter === "media") return WS_MEDIA_NAME_RE.test(entry.name);
  if (fileFilter === "audio") return WS_AUDIO_NAME_RE.test(entry.name);
  return true;
}

function parentDirRelPath(rel) {
  const t = trimMaterialSlashes(String(rel || ""));
  if (!t) return "";
  const i = t.lastIndexOf("/");
  return i <= 0 ? "" : t.slice(0, i);
}

function notifyPathInputUpdated(el) {
  if (!el) return;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

function persistMaterialBaseToStorageFromEl(el) {
  if (!el) return;
  try {
    localStorage.setItem(CS_MATERIAL_BASE_KEY, String(el.value).trim());
  } catch (e) {
    /* ignore */
  }
}

let _wsBrowseCtx = null;
let _wsBrowseData = null;

function workspaceBrowseDefaultStartPath(ctx) {
  let s = trimMaterialSlashes(ctx.startPath || "");
  if (!s && ctx.baseEl) s = trimMaterialSlashes(ctx.baseEl.value || "");
  if (ctx.relEl) {
    const joined = materialJoin(
      ctx.baseEl ? trimMaterialSlashes(ctx.baseEl.value || "") : "",
      ctx.relEl.value || ""
    );
    if (joined) {
      const par = parentDirRelPath(joined);
      if (par) s = par;
    }
  }
  if (!s) s = "material";
  return s;
}

async function workspaceBrowseLoad(relPath) {
  const q = encodeURIComponent(relPath || "");
  const data = await api("/api/workspace/browse?path=" + q);
  _wsBrowseData = data;
  renderWorkspaceBrowseUi();
  return data;
}

function updateWorkspaceBrowseSceneHint() {
  const el = $("workspaceBrowseSceneHint");
  if (!el) return;
  if (
    typeof selectedSceneIdx === "number" &&
    selectedSceneIdx >= 0 &&
    cfg &&
    Array.isArray(cfg.scenes) &&
    cfg.scenes.length > 0
  ) {
    const n = cfg.scenes.length;
    const i = Math.min(Math.max(0, selectedSceneIdx), n - 1);
    el.textContent = " · 当前编辑：分镜 " + (i + 1) + " / 共 " + n + " 镜";
    el.removeAttribute("hidden");
  } else {
    el.textContent = "";
    el.setAttribute("hidden", "true");
  }
}

function renderWorkspaceBrowseUi() {
  const data = _wsBrowseData;
  const bc = $("workspaceBrowseBreadcrumb");
  const list = $("workspaceBrowseList");
  const st = $("workspaceBrowseStatus");
  const up = $("workspaceBrowseUp");
  if (!data || !bc || !list) return;
  const ctx = _wsBrowseCtx || {};
  const filter = ctx.fileFilter || null;
  const pathDisp = data.path ? data.path : "（项目根）";
  bc.replaceChildren();
  const rootA = document.createElement("a");
  rootA.href = "#";
  rootA.textContent = "video-work";
  rootA.addEventListener("click", (e) => {
    e.preventDefault();
    workspaceBrowseLoad("").catch((err) => alert(err.message || err));
  });
  bc.appendChild(rootA);
  if (data.path) {
    let acc = "";
    data.path.split("/").forEach((seg) => {
      if (!seg) return;
      acc = acc ? acc + "/" + seg : seg;
      const sep = document.createElement("span");
      sep.className = "bc-sep";
      sep.textContent = "/";
      bc.appendChild(sep);
      const a = document.createElement("a");
      a.href = "#";
      a.textContent = seg;
      const target = acc;
      a.addEventListener("click", (e) => {
        e.preventDefault();
        workspaceBrowseLoad(target).catch((err) => alert(err.message || err));
      });
      bc.appendChild(a);
    });
  }
  list.replaceChildren();
  const entries = Array.isArray(data.entries) ? data.entries : [];
  entries.forEach((en) => {
    if (!workspaceBrowseEntryVisible(en, filter)) return;
    const li = document.createElement("li");
    li.setAttribute("role", "option");
    if (en.type === "dir") {
      li.className = "is-dir";
      li.innerHTML =
        '<span class="wb-ico" aria-hidden="true">📁</span><span class="wb-name"></span>';
      li.querySelector(".wb-name").textContent = en.name + "/";
      li.addEventListener("click", () => {
        workspaceBrowseLoad(en.rel).catch((e) => alert(e.message || e));
      });
    } else {
      li.className = "is-file is-file--browse-only";
      li.title = "选文件请用表单「浏览…」打开系统文件框";
      li.innerHTML =
        '<span class="wb-ico" aria-hidden="true">📄</span><span class="wb-name"></span>';
      li.querySelector(".wb-name").textContent = en.name;
    }
    list.appendChild(li);
  });
  if (up) up.disabled = data.parent === null || data.parent === undefined;
  let hint =
    (data.truncated ? "条目过多已截断显示；请进入子目录。 " : "") +
    "当前：" +
    pathDisp;
  if (st) st.textContent = hint;
}

async function openWorkspacePathBrowser(ctx) {
  const dlg = $("workspaceBrowseDlg");
  if (!dlg || !dlg.showModal) {
    alert("当前浏览器不支持 dialog，请换用 Chrome / Edge / Safari 较新版本。");
    return;
  }
  _wsBrowseCtx = ctx || {};
  const start = workspaceBrowseDefaultStartPath(_wsBrowseCtx);
  try {
    await workspaceBrowseLoad(start);
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const setBase = $("workspaceBrowseSetBase");
  if (setBase) setBase.hidden = !(ctx && ctx.baseEl);
  updateWorkspaceBrowseSceneHint();
  dlg.showModal();
}

function installWorkspaceBrowseDialog() {
  const dlg = $("workspaceBrowseDlg");
  const up = $("workspaceBrowseUp");
  const ref = $("workspaceBrowseRefresh");
  const closeBtn = $("workspaceBrowseClose");
  const setBase = $("workspaceBrowseSetBase");
  if (up) {
    up.addEventListener("click", () => {
      const data = _wsBrowseData;
      if (!data || data.parent === null || data.parent === undefined) return;
      workspaceBrowseLoad(data.parent).catch((e) => alert(e.message || e));
    });
  }
  if (ref) {
    ref.addEventListener("click", () => {
      const data = _wsBrowseData;
      const p = data && data.path != null ? data.path : "";
      workspaceBrowseLoad(p).catch((e) => alert(e.message || e));
    });
  }
  if (setBase) {
    setBase.addEventListener("click", () => {
      const ctx = _wsBrowseCtx;
      const data = _wsBrowseData;
      if (!ctx || !ctx.baseEl || !data) return;
      const v = data.path != null ? String(data.path) : "";
      ctx.baseEl.value = v;
      notifyPathInputUpdated(ctx.baseEl);
      persistMaterialBaseToStorageFromEl(ctx.baseEl);
      if (dlg) dlg.close();
    });
  }
  if (closeBtn && dlg) {
    closeBtn.addEventListener("click", () => dlg.close());
  }
  if (dlg) {
    dlg.addEventListener("close", () => {
      _wsBrowseCtx = null;
      _wsBrowseData = null;
    });
  }
}

function wireMaterialBasePickButtons() {
  [
    ["hwf_material_base_browse", "hwf_material_base"],
    ["hwf_sfx_base_browse", "hwf_sfx_base"],
    ["hotwordsDefaultsSfxBase_browse", "hotwordsDefaultsSfxBase"],
    ["hooksDefaultsSfxEnterBase_browse", "hooksDefaultsSfxEnterBase"],
    ["hooksDefaultsSfxExitBase_browse", "hooksDefaultsSfxExitBase"],
    ["hookInsertSfxEnterBase_browse", "hookInsertSfxEnterBase"],
    ["hookInsertSfxExitBase_browse", "hookInsertSfxExitBase"],
    ["hookMgrSfxEnterBase_browse", "hookMgrSfxEnterBase"],
    ["hookMgrSfxExitBase_browse", "hookMgrSfxExitBase"],
    ["hookInsert_material_base_browse", "hookInsert_material_base"],
    ["hookMgr_material_base_browse", "hookMgr_material_base"],
  ].forEach(([bid, iid]) => {
    const b = $(bid);
    const inp = $(iid);
    if (b && inp) {
      b.addEventListener("click", () =>
        openWorkspacePathBrowser({ baseEl: inp, relEl: null, startPath: inp.value })
      );
    }
  });
}

/** 仅背景卡「素材根」；不因热词框有值而误用其根路径参与回显/保存。 */
function getBackgroundMediaBaseFromUi() {
  const el = $("backgroundMediaBase");
  return el && el.value != null ? trimMaterialSlashes(el.value) : "";
}

/** 热词弹窗 / media_group 共用「素材根」；与背景卡分离，避免回显串扰。 */
function getHotwordMaterialBaseFromUi() {
  const el = $("hwf_material_base");
  return el && el.value != null ? trimMaterialSlashes(el.value) : "";
}

function getMaterialBaseFromUi() {
  return getHotwordMaterialBaseFromUi();
}

/**
 * 与背景「素材根 + 媒体路径」一致：优先按 `/material/` 拆段，再按当前根 strip，否则整段在右侧、根置空。
 * @param {string} fullPath
 * @param {() => string} getBaseFromUi
 */
function splitMediaPathForForm(fullPath, getBaseFromUi) {
  const full = trimMaterialSlashes(String(fullPath || ""));
  if (!full) return { base: "", rel: "" };
  const lower = full.toLowerCase();
  const idx = lower.indexOf("/material/");
  if (idx >= 0) {
    return { base: full.slice(0, idx), rel: full.slice(idx + 1) };
  }
  if (lower.startsWith("material/")) {
    return { base: "", rel: full };
  }
  const uiB =
    typeof getBaseFromUi === "function"
      ? trimMaterialSlashes(getBaseFromUi() || "")
      : "";
  const rel = stripMaterialBasePrefix(full, uiB);
  if (rel === full) return { base: "", rel: full };
  return { base: uiB, rel: rel };
}

function getSfxBaseFromUi() {
  const el = $("hwf_sfx_base");
  return el && el.value != null ? trimMaterialSlashes(el.value) : "";
}

function getHotwordsDefaultsSfxBaseFromUi() {
  const el = $("hotwordsDefaultsSfxBase");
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

function wireSfxBaseField() {
  const el = $("hwf_sfx_base");
  if (!el) return;
  try {
    const v = localStorage.getItem(CS_SFX_BASE_KEY);
    if (v != null) el.value = v;
  } catch (e) {
    /* ignore */
  }
  const save = () => {
    try {
      localStorage.setItem(CS_SFX_BASE_KEY, String(el.value).trim());
    } catch (e) {
      /* ignore */
    }
  };
  el.addEventListener("change", save);
  el.addEventListener("blur", save);
}

function wireHotwordsDefaultsSfxBaseField() {
  const el = $("hotwordsDefaultsSfxBase");
  if (!el) return;
  try {
    const v = localStorage.getItem(CS_HOTWORDS_DEFAULTS_SFX_BASE_KEY);
    if (v != null) el.value = v;
  } catch (e) {
    /* ignore */
  }
  const save = () => {
    try {
      localStorage.setItem(
        CS_HOTWORDS_DEFAULTS_SFX_BASE_KEY,
        String(el.value).trim()
      );
    } catch (e) {
      /* ignore */
    }
  };
  el.addEventListener("change", save);
  el.addEventListener("blur", save);
}

function applyStoredMaterialBaseIfEmpty(el) {
  if (!el) return;
  if (String(el.value || "").trim()) return;
  try {
    const s = localStorage.getItem(CS_MATERIAL_BASE_KEY);
    if (s != null && String(s).trim()) el.value = String(s).trim();
  } catch (e) {
    /* ignore */
  }
}

function applyStoredHookSfxBaseIfEmpty(el) {
  if (!el) return;
  if (String(el.value || "").trim()) return;
  try {
    const s = localStorage.getItem(CS_HOOK_SFX_BASE_KEY);
    if (s != null && String(s).trim()) el.value = String(s).trim();
  } catch (e) {
    /* ignore */
  }
}

/** 分镜 BGM 素材根：与热词共用 localStorage，blur 写回 */
function wireSceneBgmMaterialBase(el) {
  if (!el) return;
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

function getHookMgrMaterialBaseFromUi() {
  const el = $("hookMgr_material_base");
  return el && el.value != null ? trimMaterialSlashes(el.value) : "";
}

function getHookInsertMaterialBaseFromUi() {
  const el = $("hookInsert_material_base");
  return el && el.value != null ? trimMaterialSlashes(el.value) : "";
}

function wireHookMaterialBaseFields() {
  ["hookMgr_material_base", "hookInsert_material_base"].forEach((id) => {
    const el = $(id);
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
  });
}

function applyMaterialBaseStripToForm(merged) {
  const baseEl = $("hwf_material_base");
  const m = $("hwf_media");
  const row = $("hwfMediaPathRow");
  if (!m || !baseEl || !merged || typeof merged !== "object") return;
  if (
    Object.prototype.hasOwnProperty.call(merged, "media") &&
    merged.media == null
  ) {
    baseEl.value = "";
    m.value = "";
    if (row) pathRowSetExplicitOff(row, true);
    return;
  }
  const med = merged.media;
  if (med != null && String(med).trim()) {
    const { base, rel } = splitMediaPathForForm(
      String(med).trim(),
      getHotwordMaterialBaseFromUi
    );
    baseEl.value = base;
    m.value = rel;
    if (row) pathRowSetExplicitOff(row, false);
  } else {
    baseEl.value = "";
    m.value = "";
    if (row) pathRowSetExplicitOff(row, false);
  }
}

function applySfxBaseStripToForm(merged) {
  const baseEl = $("hwf_sfx_base");
  const sfxIn = $("hwf_sfx");
  const row = $("hwfSfxPathRow");
  if (!sfxIn || !baseEl || !merged || typeof merged !== "object") return;
  if (Object.prototype.hasOwnProperty.call(merged, "sfx") && merged.sfx == null) {
    baseEl.value = "";
    sfxIn.value = "";
    if (row) pathRowSetExplicitOff(row, true);
    return;
  }
  const sfx = merged.sfx;
  if (sfx != null && String(sfx).trim()) {
    const { base, rel } = splitMediaPathForForm(
      String(sfx).trim(),
      getSfxBaseFromUi
    );
    baseEl.value = base;
    sfxIn.value = rel;
    if (row) pathRowSetExplicitOff(row, false);
  } else {
    baseEl.value = "";
    sfxIn.value = "";
    if (row) pathRowSetExplicitOff(row, false);
  }
}

/**
 * 热词 sfx：`text` / `media` / `media_group` 共用同一表单区；画中全幅 media（未 left_stack）不叠 sfx 时隐藏。
 * 隐藏时保存会剔除 sfx 相关键（见 saveHotwordDialog）。
 */
function shouldShowHotwordSfxFieldset() {
  const kind = getHwKindFromUI();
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

/** 纯文案热词无 drawtext 叠层，隐藏 x/y 等高级坐标区（时间窗覆盖仍可写「其他字段」）。 */
function refreshHotwordAdvancedFieldsetVisibility() {
  const fs = $("hwAdvancedFieldset");
  if (!fs) return;
  const kind = getHwKindFromUI();
  const show = kind !== "text";
  fs.hidden = !show;
  fs.setAttribute("aria-hidden", show ? "false" : "true");
}

function wireHotwordSfxFieldsetVisibility() {
  const go = () => {
    refreshHotwordSfxFieldsetVisibility();
    refreshHotwordAdvancedFieldsetVisibility();
    refreshHotwordMediaPlacementSizeVisibility();
  };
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

/** 纯文案热词已废弃的 FFmpeg 叠层 / 词级音效键；保存时剔除。 */
const HW_TEXT_OVERLAY_STRIP_KEYS = [
  "layout",
  "enter_preset",
  "enter_duration_sec",
  "font_color",
  "border_w",
  "paper_slip",
  "paper_fill_alpha",
  "paper_rotation_deg_max",
  "randomize_visual",
  "x",
  "y",
  "duration_sec",
  "offset_sec",
  "timing_mode",
];

function finalizeHotwordObject(merged, kind) {
  const o = { ...merged };
  delete o.image;
  delete o.video;
  if (kind === "text") {
    delete o.media;
    delete o.media_group;
    for (let i = 0; i < HW_TEXT_OVERLAY_STRIP_KEYS.length; i++) {
      delete o[HW_TEXT_OVERLAY_STRIP_KEYS[i]];
    }
  } else if (kind === "media") {
    delete o.media_group;
    if (Object.prototype.hasOwnProperty.call(o, "media") && o.media == null) {
      /* 显式 null：不写路径素材 */
    } else if (!String(o.media || "").trim()) {
      delete o.media;
    }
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

/** 热词 / 钩子等弹窗共用：errors 为空则清空红框。 */
function renderValidationBox(containerId, errors) {
  const el = $(containerId);
  if (!el) return;
  if (!errors || errors.length === 0) {
    el.hidden = true;
    el.replaceChildren();
    return;
  }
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

const HW_VALIDATION_ERR_CLASS = "hw-validation-error";

function clearValidationFieldHighlights(scopeSelector) {
  const root = scopeSelector ? document.querySelector(scopeSelector) : null;
  if (!root) return;
  root.querySelectorAll("." + HW_VALIDATION_ERR_CLASS).forEach((el) => {
    el.classList.remove(HW_VALIDATION_ERR_CLASS);
  });
}

/** fieldIds：表单控件 id；优先给外层 .hw-fld 加类，否则给控件自身。 */
function setValidationFieldHighlights(fieldIds, scopeSelector) {
  clearValidationFieldHighlights(scopeSelector);
  if (!fieldIds || !fieldIds.length) return;
  const uniq = [...new Set(fieldIds.filter(Boolean))];
  uniq.forEach((id) => {
    const el = $(id);
    if (!el) return;
    const fld = el.closest(".hw-fld");
    if (fld) fld.classList.add(HW_VALIDATION_ERR_CLASS);
    else el.classList.add(HW_VALIDATION_ERR_CLASS);
  });
}

function applyHookInsertValidation(errors, fieldIds) {
  renderValidationBox("hookInsertValidation", errors);
  if (!errors || errors.length === 0) {
    clearValidationFieldHighlights("#hookInsertDlg");
  } else {
    setValidationFieldHighlights(fieldIds || [], "#hookInsertDlg");
  }
}

function applyHookMgrValidation(errors, fieldIds) {
  renderValidationBox("hookMgrValidation", errors);
  if (!errors || errors.length === 0) {
    clearValidationFieldHighlights("#hookMgrDlg");
  } else {
    setValidationFieldHighlights(fieldIds || [], "#hookMgrDlg");
  }
}

function clearHwValidation() {
  renderValidationBox("hwDlgValidation", null);
  clearValidationFieldHighlights("#hwDlgForm");
}

function showHwValidation(errors, highlightIds) {
  renderValidationBox("hwDlgValidation", errors);
  if (!errors || errors.length === 0) {
    clearValidationFieldHighlights("#hwDlgForm");
  } else {
    setValidationFieldHighlights(highlightIds || [], "#hwDlgForm");
  }
}

/**
 * 素材根 + 目标资源（相对路径）拼接后须非空；与 materialJoin 语义一致。
 * getBaseFn 返回已 trim 的素材根字符串。
 */
function validateHookMediaResourcePath(relInputId, getBaseFn) {
  const relInp = $(relInputId);
  const rel = (relInp && relInp.value != null ? String(relInp.value) : "").trim();
  const base = typeof getBaseFn === "function" ? getBaseFn() : "";
  const pathFinal = materialJoin(base, rel);
  const errors = [];
  if (!trimMaterialSlashes(pathFinal)) {
    if (!rel) {
      errors.push(
        "请填写「文件名或子路径」目标资源；仅填素材根无法写入有效素材路径。"
      );
    } else {
      errors.push(
        "素材根与目标资源拼接后无效；若右侧为相对 video-work 的完整路径，可清空左侧素材根后再试。"
      );
    }
  }
  return errors;
}

/**
 * 正文标记 &lt;hook id=&quot;…&quot;&gt;…&lt;/hook&gt; 的钩内串：禁止破坏标签解析或管线模版的字符。
 * 空串通过（图/视频时可不写说明）。
 */
function validateHookInnerText(inner) {
  const t = String(inner ?? "");
  const errors = [];
  if (/<\/hook/i.test(t)) {
    errors.push("钩内文案不能包含字面量 </hook（大小写不敏感）。");
  }
  if (/[<>&\\]/.test(t)) {
    errors.push("钩内文案不能包含 <、>、&、\\ 等特殊符号。");
  }
  if (/[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(t)) {
    errors.push("钩内文案不能包含除换行、制表符以外的控制字符。");
  }
  if (/[\u200b-\u200f\ufeff\ufffc-\uffff]/.test(t)) {
    errors.push("钩内文案不能包含零宽字符或非法占位符。");
  }
  return errors;
}

function findSubstringNthIndex(haystack, needle, occurrence) {
  const h = haystack != null ? String(haystack) : "";
  const ned = needle != null ? String(needle) : "";
  const nth = occurrence != null ? parseInt(String(occurrence), 10) : 1;
  if (!ned || nth < 1) return -1;
  let from = 0;
  let pos = -1;
  for (let k = 0; k < nth; k++) {
    pos = h.indexOf(ned, from);
    if (pos < 0) return -1;
    from = pos + ned.length;
  }
  return pos;
}

function sanitizeHookInnerAi(raw) {
  let t = String(raw ?? "").trim();
  if (/<\/hook/i.test(t)) t = "叠层";
  t = t.replace(/[<>&\\]/g, "");
  t = t.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, "");
  t = t.replace(/[\u200b-\u200f\ufeff\ufffc-\uffff]/g, "");
  return t.slice(0, 120);
}

/** id 写入双引号属性时剔除非法 `"`，与 formatHookMarkupTag 一致。 */
function escapeHookIdForDoubleQuotedAttr(id) {
  return String(id ?? "").trim().replace(/"/g, "");
}

/**
 * MiniMax：沟内仅为叠层**编导提要**（inner_overlay 或 overlay_segments 用「 · 」拼接）；material_hint 不进沟。
 * 须念出口的口播定稿字面应始终在 &lt;hook&gt; 标签外，勿把口语原句整块只放在沟内。
 */
function mergeAiSuggestionsIntoHookInner(planItem, kind) {
  const k = String(kind || "text").toLowerCase() === "media" ? "media" : "text";
  const ovRaw =
    planItem && planItem.inner_overlay != null
      ? String(planItem.inner_overlay).trim()
      : "";
  const segArr =
    planItem &&
    Array.isArray(planItem.overlay_segments) &&
    planItem.overlay_segments.length
      ? planItem.overlay_segments
          .map((x) => String(x != null ? x : "").trim())
          .filter(Boolean)
      : [];
  const segJoined = segArr.length
    ? sanitizeHookInnerAi(segArr.join(" · "))
    : "";

  const mhRaw =
    planItem && planItem.material_hint != null
      ? String(planItem.material_hint).trim()
      : "";

  let inner = "";
  if (ovRaw) {
    inner = sanitizeHookInnerAi(ovRaw);
  } else if (segJoined) {
    inner = segJoined;
  } else if (k === "media" && mhRaw) {
    inner = sanitizeHookInnerAi(mhRaw);
  } else if (mhRaw && k !== "media") {
    inner = "";
  }

  if (k === "text") {
    if (!inner.trim()) inner = sanitizeHookInnerAi("本节要点");
    const innerErr = validateHookInnerText(inner);
    if (innerErr.length) inner = sanitizeHookInnerAi("要点");
  } else {
    if (!inner.trim() && mhRaw) inner = sanitizeHookInnerAi(mhRaw);
    else if (!inner.trim() && ovRaw) inner = sanitizeHookInnerAi(ovRaw);
    const innerErr = validateHookInnerText(inner);
    if (innerErr.length) inner = "";
  }
  return inner;
}

/**
 * 智能分析回填：沟内仅存关键信息时，一般以「 · 」切段写入 overlay_segments；若末段曾与 material_hint 相同（旧模版拼沟）则剔除末段。
 */
function deriveOverlaySegmentsForAiHook(inner, materialHint) {
  const mh = materialHint != null ? String(materialHint).trim() : "";
  const t = inner != null ? String(inner).trim() : "";
  if (!t) return [];
  const parts = t.split(/\s*·\s*/).map((s) => s.trim()).filter(Boolean);
  if (!parts.length) return [];
  if (parts.length === 1) {
    if (mh && parts[0] === mh) return [];
    return [parts[0]];
  }
  if (mh && parts[parts.length - 1] === mh) return parts.slice(0, -1);
  return parts;
}

function normalizeHookOverlaySegmentsArray(arr) {
  if (!Array.isArray(arr)) return [];
  return arr
    .map((x) => String(x != null ? x : "").trim())
    .filter(Boolean);
}

/** 成片与 scripts/common/hook_markers.py 一致：&lt;hook id="…"&gt;…&lt;/hook&gt;（须闭合，禁止自闭合）。 */
function formatHookMarkupTag(hid, innerText) {
  const idEsc = escapeHookIdForDoubleQuotedAttr(hid);
  const body = innerText != null ? String(innerText) : "";
  return `<hook id="${idEsc}">${body}</hook>`;
}

function phraseOverlapsHookBlock(pos, phraseLen, ranges) {
  const end = pos + phraseLen;
  return ranges.some((r) => !(end <= r.start || pos >= r.end));
}

/** true：插入点在既有 &lt;hook&gt; 块内部（禁止插入，否则破坏标签）。 */
function insertionSplitsExistingHook(pos, ranges) {
  const p = typeof pos === "number" ? pos : -1;
  if (p < 0 || !ranges || !ranges.length) return false;
  return ranges.some((r) => p > r.start && p < r.end);
}

function substringOverlapsExistingHookRanges(start, length, ranges) {
  const end = start + Math.max(0, length);
  return ranges.some((r) => !(end <= r.start || start >= r.end));
}

/**
 * MiniMax hooks[]：定位钩子在正文中的插入方式。
 * 仅 insert_before_text / insert_after_text。禁止 wrap_phrase：会删减口播原文，智能分析只允许「标点式」挂靠。
 */
function computeAiHookPlacement(body, ranges, rawItem) {
  const it = rawItem && typeof rawItem === "object" ? rawItem : {};
  const occ = clampOccurrencePositive(it.occurrence, 1);
  const before = String(it.insert_before_text != null ? it.insert_before_text : "").trim();
  const after = String(it.insert_after_text != null ? it.insert_after_text : "").trim();
  const wrap = String(it.wrap_phrase != null ? it.wrap_phrase : "").trim();
  /* wrap_phrase 仅向后兼容读出，一律不采纳（computeAiHookPlacement 内驳回） */
  const b = body != null ? String(body) : "";

  if (before) {
    const anchorPos = findSubstringNthIndex(b, before, occ);
    if (anchorPos < 0) return null;
    const ins = anchorPos;
    if (insertionSplitsExistingHook(ins, ranges)) return null;
    return {
      mode: "before",
      anchor: before,
      occ,
      consumeLen: 0,
      sortPos: ins,
    };
  }
  if (after) {
    const anchorPos = findSubstringNthIndex(b, after, occ);
    if (anchorPos < 0) return null;
    const ins = anchorPos + after.length;
    if (insertionSplitsExistingHook(ins, ranges)) return null;
    return {
      mode: "after",
      anchor: after,
      occ,
      consumeLen: 0,
      sortPos: ins,
    };
  }
  if (wrap) {
    return null;
  }
  return null;
}

function resolveAiHookInsertPos(mode, anchor, occ, body) {
  const b = body != null ? String(body) : "";
  if (!anchor) return -1;
  if (mode === "after") {
    const anchorPos = findSubstringNthIndex(b, anchor, occ);
    return anchorPos < 0 ? -1 : anchorPos + anchor.length;
  }
  if (mode === "before") {
    return findSubstringNthIndex(b, anchor, occ);
  }
  return -1;
}

function clampOccurrencePositive(n, fallback = 1) {
  const x = parseInt(String(n ?? ""), 10);
  if (!Number.isFinite(x) || x < 1) return fallback;
  return x;
}

/**
 * MiniMax：分析本分镜并写入钩子 markup + hotwords 占位（素材仅文字提示）。
 */
async function runMinimaxAiSuggestHooksHotwords(sceneIdx, triggerBtn) {
  if (!cfg || !Array.isArray(cfg.scenes) || sceneIdx < 0 || sceneIdx >= cfg.scenes.length) {
    return;
  }
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
    return;
  }
  const sc = cfg.scenes[sceneIdx];
  if (!sc || typeof sc !== "object") return;
  let textCur = String(sc.text ?? "");

  const hooksInText = collectHookIdsFromText(textCur);
  const hoKeys =
    sc.hooks && typeof sc.hooks === "object" ? Object.keys(sc.hooks) : [];
  const existingHookIds = [...new Set([...hooksInText, ...hoKeys])];

  ensureSceneHotwords(sc);
  const hwPhrases = [];
  for (let j = 0; j < sc.hotwords.length; j++) {
    const phrase = hotwordDisplayPhrase(sc.hotwords[j]);
    if (phrase) hwPhrases.push(phrase);
  }

  let prevTxt = "AI 钩子/热词";
  if (triggerBtn) {
    const texts = [...triggerBtn.childNodes].filter(
      (n) => n.nodeType === Node.TEXT_NODE,
    );
    if (texts.length) {
      const raw = String(texts[texts.length - 1].nodeValue || "").trim();
      if (raw) prevTxt = raw;
      texts[texts.length - 1].nodeValue = "分析中…";
    }
    triggerBtn.disabled = true;
  }

  let res;
  try {
    res = await api("/api/minimax/scene-suggest-hooks-hotwords", {
      method: "POST",
      body: JSON.stringify({
        scene_index: sceneIdx,
        current_scene_text: textCur,
        existing_hook_ids: existingHookIds,
        existing_hotword_phrases: hwPhrases,
      }),
    });
  } catch (e) {
    alert(String(e.message || e));
    return;
  } finally {
    if (triggerBtn) {
      triggerBtn.disabled = false;
      const texts = [...triggerBtn.childNodes].filter(
        (n) => n.nodeType === Node.TEXT_NODE,
      );
      if (texts.length) texts[texts.length - 1].nodeValue = prevTxt;
    }
  }

  const parsed =
    res && res.parsed && typeof res.parsed === "object" ? res.parsed : null;
  if (!parsed) {
    alert("MiniMax 返回结构异常（无 parsed）。");
    return;
  }

  const summary = parsed.summary != null ? String(parsed.summary).trim() : "";
  let hooksRaw = parsed.hooks;
  if (!Array.isArray(hooksRaw)) hooksRaw = [];
  let hwRaw = parsed.hotwords;
  if (!Array.isArray(hwRaw)) hwRaw = [];

  /** @type {{ mode: string, anchor: string, occ: number, consumeLen: number, sortPos: number, item: object }[]} */
  const hookPlans = [];
  const hookRangesProbe = collectHookBlockRanges(textCur);
  let skippedWrapOnly = 0;
  for (let k = 0; k < hooksRaw.length && k < 8; k++) {
    const it = hooksRaw[k];
    if (!it || typeof it !== "object") continue;
    const before = String(it.insert_before_text != null ? it.insert_before_text : "").trim();
    const after = String(it.insert_after_text != null ? it.insert_after_text : "").trim();
    const wrapOnly =
      !!(it.wrap_phrase != null && String(it.wrap_phrase).trim()) &&
      !before &&
      !after;
    const slot = computeAiHookPlacement(textCur, hookRangesProbe, it);
    if (!slot) {
      if (wrapOnly) skippedWrapOnly++;
      continue;
    }
    hookPlans.push({ ...slot, item: it });
  }
  hookPlans.sort((a, b) => b.sortPos - a.sortPos);

  if (!sc.hooks || typeof sc.hooks !== "object") sc.hooks = {};

  /** @type {string[]} */
  const notes = [];
  if (skippedWrapOnly > 0) {
    notes.push(
      "有 "
        + skippedWrapOnly +
        " 条建议只用了 wrap_phrase（删减口播字面），Web Studio 已忽略。**请仅用** insert_before_text / insert_after_text。",
    );
  }
  let appliedHooks = 0;

  let working = textCur;
  for (const plan of hookPlans) {
    const ranges = collectHookBlockRanges(working);
    const posEff = resolveAiHookInsertPos(
      plan.mode,
      plan.anchor,
      plan.occ,
      working,
    );
    if (posEff < 0) {
      notes.push(
        "钩子跳过（位置失效）：「" +
          String(plan.anchor).slice(0, 48) +
          "」（" +
          plan.mode +
          "）",
      );
      continue;
    }
    const consumeLen = plan.consumeLen;
    if (consumeLen > 0) {
      notes.push(
        "钩子跳过（保留口播字面）：不接 wrap_phrase，请改用 insert_before_text / insert_after_text。",
      );
      continue;
    }
    if (
      consumeLen <= 0
        ? insertionSplitsExistingHook(posEff, ranges)
        : substringOverlapsExistingHookRanges(posEff, consumeLen, ranges)
    ) {
      notes.push(
        "钩子跳过（与既有钩子重叠）：「" +
          String(plan.anchor).slice(0, 48) +
          "」",
      );
      continue;
    }
    const hid = nextHookIdForSceneText(working, sc);
    const kind = String(plan.item.kind || "text").toLowerCase() === "media"
      ? "media"
      : "text";
    const inner = mergeAiSuggestionsIntoHookInner(plan.item, kind);

    const tag = formatHookMarkupTag(hid, inner);
    working =
      working.slice(0, posEff) +
      tag +
      working.slice(posEff + consumeLen);

    const mh =
      plan.item.material_hint != null
        ? String(plan.item.material_hint).trim()
        : "";

    let hookObj;
    if (kind === "text") {
      hookObj = {
        ...copyTextHookBaselineFromMerged(sceneIdx, hid),
        ...pickPipelineHookFieldsFromAi("text", plan.item),
      };
    } else {
      hookObj = {
        ...copyMediaHookBaselineFromMerged(sceneIdx, hid),
        ...pickPipelineHookFieldsFromAi("media", plan.item),
      };
      const vPath =
        (hookObj.video != null && String(hookObj.video).trim()) ||
        (hookObj.image != null && String(hookObj.image).trim()) ||
        (hookObj.path != null && String(hookObj.path).trim());
      if (!vPath) {
        hookObj.video = null;
        hookObj.image = null;
        delete hookObj.path;
        if (hookObj.media_fill_canvas !== true) {
          hookObj.media_fill_canvas = false;
        }
        if (
          !hookObj.media_size ||
          typeof hookObj.media_size !== "object" ||
          Array.isArray(hookObj.media_size)
        ) {
          hookObj.media_size = { scale: 100 };
        }
      }
    }
    applyMaterialHintToObject(hookObj, mh);
    finalizeAiHookConfigByKind(kind, hookObj);
    let segs = normalizeHookOverlaySegmentsArray(hookObj.overlay_segments);
    if (!segs.length) {
      segs = deriveOverlaySegmentsForAiHook(
        inner,
        readMaterialHintFromObject(hookObj),
      );
    }
    if (segs.length) hookObj.overlay_segments = segs;
    else delete hookObj.overlay_segments;
    sc.hooks[hid] = hookObj;
    appliedHooks += 1;
  }

  const remapped = remapSceneHooksToReadingOrderIds(working, sc.hooks);
  working = remapped.text;
  sc.hooks = remapped.hooks;

  sc.text = working;
  textCur = working;

  /** 热词 */
  let hwAdded = 0;
  ensureSceneHotwords(sc);
  for (let i = 0; i < hwRaw.length && i < 12; i++) {
    const it = hwRaw[i];
    if (!it || typeof it !== "object") continue;
    const phrase = String(it.phrase != null ? it.phrase : "").trim();
    const occ = clampOccurrencePositive(it.occurrence, 1);
    if (!phrase) continue;
    if (findSubstringNthIndex(textCur, phrase, occ) < 0)
      continue;
    if (findHotwordIndex(sc.hotwords, phrase) >= 0) continue;

    const kind = String(it.kind || "text").toLowerCase() === "media"
      ? "media"
      : "text";
    const mh =
      it.material_hint != null ? String(it.material_hint).trim() : "";
    const row = makeTemplateHotword(phrase);
    Object.assign(row, pickPipelineHotwordFieldsFromAi(it));
    applyMaterialHintToObject(row, mh);
    if (kind === "media") {
      let d =
        row.duration_sec != null
          ? parseFloat(String(row.duration_sec))
          : NaN;
      if (Number.isNaN(d) || d <= 0) {
        row.duration_sec = 1.2;
      }
      row.timing_mode = row.timing_mode || "spoken_text";
    }
    sc.hotwords.push(row);
    hwAdded += 1;
  }

  /** 否则会话内已写入 sc.text（含 hook 标记），persist 里的 collect 仍从口播 textarea 拉回旧正文。 */
  syncSceneTextareaFromCfgText(sceneIdx);

  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }

  renderSingleSceneEditor();

  let msg = summary ? summary + "\n\n" : "";
  msg += "已写入：钩子 " + appliedHooks + " 处，热词新增 " + hwAdded + " 条。";
  if (notes.length) msg += "\n\n提示：\n" + notes.slice(0, 6).join("\n");
  alert(msg.trim());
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
  const highlightIds = [];
  const kind = kindOpt != null ? kindOpt : getHwKindFromUI();
  const pr = parseHotwordDlgExtraForValidation();
  if (!pr.ok) {
    errors.push(
      "「其他字段」JSON 无效，请先修正：" + (pr.err || "无法解析")
    );
    highlightIds.push("hwDlgJsonExtra");
    return { ok: false, errors, highlightIds };
  }
  const text = ($("hwf_text") && $("hwf_text").value) || "";
  const sm = ($("hwf_subtitle_match") && $("hwf_subtitle_match").value) || "";
  const media = ($("hwf_media") && $("hwf_media").value) || "";
  const durRaw = ($("hwf_duration_sec") && $("hwf_duration_sec").value) || "";
  const textTrim = String(text).trim();
  const smTrim = String(sm).trim();
  const mediaTrim = String(media).trim();
  const durStr = String(durRaw).trim();
  if (kind !== "text") {
    if (durStr === "") {
      errors.push(
        "请填写「显示时长 duration_sec」（秒），须为大于 0 的数字。"
      );
      highlightIds.push("hwf_duration_sec");
    } else {
      const d = parseFloat(durStr);
      if (Number.isNaN(d) || d <= 0) {
        errors.push("「显示时长 duration_sec」须为大于 0 的数字。");
        highlightIds.push("hwf_duration_sec");
      }
    }
  }
  if (kind === "text") {
    if (!textTrim) {
      errors.push("纯文案模式下请填写「展示/高亮文案 text」。");
      highlightIds.push("hwf_text");
    }
    if (textTrim && !smTrim) {
      errors.push(
        "请填写「口播/字幕匹配串 subtitle_match」（可与正文一致）。"
      );
      highlightIds.push("hwf_subtitle_match");
    }
  } else if (kind === "media") {
    const mediaRow = $("hwfMediaPathRow");
    const mediaExplicitOff = !!(mediaRow && pathRowIsExplicitOff(mediaRow));
    if (!mediaExplicitOff) {
      if (!mediaTrim) {
        errors.push(
          "单条素材模式下请填写「素材路径 media」（文件名或子路径）；仅填素材根无法定位文件。"
        );
        highlightIds.push("hwf_media", "hwf_material_base");
      } else {
        const effective = materialJoin(getMaterialBaseFromUi(), mediaTrim);
        if (!trimMaterialSlashes(effective)) {
          errors.push(
            "素材根与素材路径拼接后无效；请检查路径或仅在右侧填写完整相对路径并清空素材根。"
          );
          highlightIds.push("hwf_material_base", "hwf_media");
        }
      }
    }
    if (!smTrim) {
      errors.push(
        "请填写「口播/字幕匹配串 subtitle_match」（可与素材对齐）。"
      );
      highlightIds.push("hwf_subtitle_match");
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
      errors.push(
        "多格素材请至少添加一格，并填写「素材路径」（文件名或子路径）；仅素材根不足。"
      );
      highlightIds.push("hwMediaGroupList");
    }
    if (!smTrim) {
      errors.push(
        "请填写「口播/字幕匹配串 subtitle_match」（用于整组时间对齐）。"
      );
      highlightIds.push("hwf_subtitle_match");
    }
  }
  if (shouldShowHotwordSfxFieldset()) {
    const sfxTrim = String(($("hwf_sfx") && $("hwf_sfx").value) || "").trim();
    if (sfxTrim) {
      const sfxJoined = materialJoin(getSfxBaseFromUi(), sfxTrim);
      if (!trimMaterialSlashes(sfxJoined)) {
        errors.push(
          "短音效「sfx」与音效根目录拼接后无效；请填写文件名或子路径（与素材规则相同）。"
        );
        highlightIds.push("hwf_sfx_base", "hwf_sfx");
      }
    }
  }
  const uniq = [...new Set(highlightIds)];
  return { ok: errors.length === 0, errors, highlightIds: uniq };
}

/** Chromium：可选文件类型，供 showOpenFilePicker。 */
const FSA_MEDIA_TYPES = [
  {
    description: "图像或视频",
    accept: {
      "image/*": [".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"],
      "video/*": [".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"],
    },
  },
];

const FSA_AUDIO_TYPES = [
  {
    description: "音频",
    accept: {
      "audio/*": [".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"],
    },
  },
];

const FSA_VIDEO_TYPES = [
  {
    description: "视频",
    accept: {
      "video/*": [".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"],
    },
  },
];

/** 本会话内缓存的本机项目根（须用户授权）；刷新页面后需重新选。 */
let studioFsaProjectRootHandle = null;

function studioResetFsaProjectRoot() {
  studioFsaProjectRootHandle = null;
}

async function studioTraverseToSubdir(rootHandle, relPath) {
  if (!rootHandle) return null;
  const parts = trimMaterialSlashes(String(relPath || ""))
    .split(/[/\\]+/)
    .filter(Boolean);
  if (!parts.length) return rootHandle;
  let cur = rootHandle;
  for (const p of parts) {
    try {
      cur = await cur.getDirectoryHandle(p);
    } catch {
      return rootHandle;
    }
  }
  return cur;
}

/**
 * 首次「浏览…」会请求选择本机 video-work 项目根；之后在支持 showOpenFilePicker 的浏览器中从「素材根」对应子目录打开。
 * 不支持或用户取消时回退为普通 &lt;input type="file"&gt;。
 */
async function studioEnsureProjectRootDirectoryHandle() {
  if (studioFsaProjectRootHandle) return studioFsaProjectRootHandle;
  if (typeof window.showDirectoryPicker !== "function") return null;
  try {
    studioFsaProjectRootHandle = await window.showDirectoryPicker({
      mode: "read",
    });
    return studioFsaProjectRootHandle;
  } catch {
    return null;
  }
}

async function studioOpenFilePickerWithStartIn(textEl, pickEl, getBaseFn, types) {
  if (!textEl || !pickEl) return;
  if (typeof window.showOpenFilePicker !== "function") {
    pickEl.value = "";
    pickEl.click();
    return;
  }
  const root = await studioEnsureProjectRootDirectoryHandle();
  if (!root) {
    pickEl.value = "";
    pickEl.click();
    return;
  }
  const baseStr =
    typeof getBaseFn === "function"
      ? trimMaterialSlashes(String(getBaseFn() || ""))
      : "";
  const startIn = (await studioTraverseToSubdir(root, baseStr)) || root;
  try {
    const opts = {
      multiple: false,
      startIn,
      excludeAcceptAllOption: false,
    };
    if (types && types.length) opts.types = types;
    const [fh] = await window.showOpenFilePicker(opts);
    const file = await fh.getFile();
    textEl.value = file.name;
    textEl.dispatchEvent(new Event("input", { bubbles: true }));
    textEl.dispatchEvent(new Event("change", { bubbles: true }));
  } catch (e) {
    if (e && e.name === "AbortError") return;
    pickEl.value = "";
    pickEl.click();
  }
}

/**
 * 系统文件框：写入相对路径到文本框（webkitRelativePath 或仅文件名，须配合素材根）。
 * @param {() => string} [getBaseFn] 当前「素材根」相对项目根的路径；有则配合 FSA 从对应文件夹打开。
 * @param {object[]} [fsaTypes] showOpenFilePicker 的 types；不传则不限类型（回退或非 FSA 时仍用 pick 的 accept）。
 */
function wireMediaPathPickerElements(text, btn, pick, getBaseFn, fsaTypes) {
  if (btn && pick) {
    btn.addEventListener("click", (ev) => {
      ev.preventDefault();
      const types =
        fsaTypes !== undefined && fsaTypes !== null
          ? fsaTypes
          : FSA_MEDIA_TYPES;
      void studioOpenFilePickerWithStartIn(text, pick, getBaseFn, types);
    });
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

function wireMediaPathPicker(textId, browseId, pickerId, getBaseFn, fsaTypes) {
  wireMediaPathPickerElements(
    $(textId),
    $(browseId),
    $(pickerId),
    getBaseFn,
    fsaTypes !== undefined ? fsaTypes : FSA_MEDIA_TYPES
  );
}

function wireHotwordSfxFilePicker() {
  wireMediaPathPickerElements(
    $("hwf_sfx"),
    $("hwf_sfx_browse"),
    $("hwf_sfx_picker"),
    getSfxBaseFromUi,
    FSA_AUDIO_TYPES
  );
}

function wireHotwordsDefaultsSfxFilePicker() {
  wireMediaPathPickerElements(
    $("hotwordsDefaultsSfx"),
    $("hotwordsDefaultsSfx_browse"),
    $("hotwordsDefaultsSfx_picker"),
    getHotwordsDefaultsSfxBaseFromUi,
    FSA_AUDIO_TYPES
  );
}

function wireHookSfxBaseFields() {
  const ids = [
    "hooksDefaultsSfxEnterBase",
    "hooksDefaultsSfxExitBase",
    "hookInsertSfxEnterBase",
    "hookInsertSfxExitBase",
    "hookMgrSfxEnterBase",
    "hookMgrSfxExitBase",
  ];
  let initial = "";
  try {
    initial = localStorage.getItem(CS_HOOK_SFX_BASE_KEY) || "";
  } catch (e) {
    /* ignore */
  }
  const trimmed = String(initial).trim();
  for (const id of ids) {
    const el = $(id);
    if (!el) continue;
    if (trimmed && !String(el.value || "").trim()) el.value = trimmed;
    const saveOne = () => {
      try {
        localStorage.setItem(
          CS_HOOK_SFX_BASE_KEY,
          String(el.value).trim()
        );
      } catch (e) {
        /* ignore */
      }
    };
    el.addEventListener("change", saveOne);
    el.addEventListener("blur", saveOne);
  }
}

function wireHookSfxFilePickers() {
  const getDefEnter = () =>
    trimMaterialSlashes(
      String(
        ($("hooksDefaultsSfxEnterBase") && $("hooksDefaultsSfxEnterBase").value) ||
          ""
      )
    );
  const getDefExit = () =>
    trimMaterialSlashes(
      String(
        ($("hooksDefaultsSfxExitBase") && $("hooksDefaultsSfxExitBase").value) || ""
      )
    );
  wireMediaPathPickerElements(
    $("hooksDefaultsSfxEnter"),
    $("hooksDefaultsSfxEnter_browse"),
    $("hooksDefaultsSfxEnter_picker"),
    getDefEnter,
    FSA_AUDIO_TYPES
  );
  wireMediaPathPickerElements(
    $("hooksDefaultsSfxExit"),
    $("hooksDefaultsSfxExit_browse"),
    $("hooksDefaultsSfxExit_picker"),
    getDefExit,
    FSA_AUDIO_TYPES
  );
  const getInsEnter = () =>
    trimMaterialSlashes(
      String(
        ($("hookInsertSfxEnterBase") && $("hookInsertSfxEnterBase").value) || ""
      )
    );
  const getInsExit = () =>
    trimMaterialSlashes(
      String(
        ($("hookInsertSfxExitBase") && $("hookInsertSfxExitBase").value) || ""
      )
    );
  wireMediaPathPickerElements(
    $("hookInsertSfxEnter"),
    $("hookInsertSfxEnter_browse"),
    $("hookInsertSfxEnter_picker"),
    getInsEnter,
    FSA_AUDIO_TYPES
  );
  wireMediaPathPickerElements(
    $("hookInsertSfxExit"),
    $("hookInsertSfxExit_browse"),
    $("hookInsertSfxExit_picker"),
    getInsExit,
    FSA_AUDIO_TYPES
  );
  const getMgrEnter = () =>
    trimMaterialSlashes(
      String(
        ($("hookMgrSfxEnterBase") && $("hookMgrSfxEnterBase").value) || ""
      )
    );
  const getMgrExit = () =>
    trimMaterialSlashes(
      String(
        ($("hookMgrSfxExitBase") && $("hookMgrSfxExitBase").value) || ""
      )
    );
  wireMediaPathPickerElements(
    $("hookMgrSfxEnter"),
    $("hookMgrSfxEnter_browse"),
    $("hookMgrSfxEnter_picker"),
    getMgrEnter,
    FSA_AUDIO_TYPES
  );
  wireMediaPathPickerElements(
    $("hookMgrSfxExit"),
    $("hookMgrSfxExit_browse"),
    $("hookMgrSfxExit_picker"),
    getMgrExit,
    FSA_AUDIO_TYPES
  );
}

function wireHotwordMediaFilePicker() {
  wireMediaPathPicker(
    "hwf_media",
    "hwf_media_browse",
    "hwf_media_picker",
    getHotwordMaterialBaseFromUi
  );
}

function wireHotwordMediaPlaybackSpeedUi() {
  const base = $("hwf_material_base");
  const med = $("hwf_media");
  const pick = $("hwf_media_picker");
  const go = () => {
    clearHwValidation();
    refreshHotwordMediaPlaybackSpeedVisibility();
  };
  if (base) {
    base.addEventListener("input", go);
    base.addEventListener("change", go);
  }
  if (med) {
    med.addEventListener("input", go);
    med.addEventListener("change", go);
  }
  if (pick) {
    pick.addEventListener("change", () => requestAnimationFrame(go));
  }
}

function wireHookMediaFilePickers() {
  wireMediaPathPicker(
    "hookInsertVideo",
    "hookInsertMediaBrowse",
    "hookInsertMediaPicker",
    getHookInsertMaterialBaseFromUi
  );
  wireMediaPathPicker(
    "hookMgrVideo",
    "hookMgrMediaBrowse",
    "hookMgrMediaPicker",
    getHookMgrMaterialBaseFromUi
  );
}

function wireHookPlaybackSpeedUi() {
  const clearInsVal = () => applyHookInsertValidation(null);
  const clearMgrVal = () => applyHookMgrValidation(null);
  const goIns = () => {
    clearInsVal();
    refreshHookFormMediaVideoOnlyUI("hookInsert");
    refreshHookFormMediaOverlayDurationVisibility("hookInsert");
    refreshHookFormTimelineBgmFieldsetLegend("hookInsert");
  };
  const goMgr = () => {
    clearMgrVal();
    refreshHookFormMediaVideoOnlyUI("hookMgr");
    refreshHookFormMediaOverlayDurationVisibility("hookMgr");
    refreshHookFormTimelineBgmFieldsetLegend("hookMgr");
  };
  const bi = $("hookInsert_material_base");
  const vi = $("hookInsertVideo");
  const pi = $("hookInsertMediaPicker");
  if (bi) {
    bi.addEventListener("input", goIns);
    bi.addEventListener("change", goIns);
  }
  if (vi) {
    vi.addEventListener("input", goIns);
    vi.addEventListener("change", goIns);
  }
  if (pi) {
    pi.addEventListener("change", () => requestAnimationFrame(goIns));
  }
  const bm = $("hookMgr_material_base");
  const vm = $("hookMgrVideo");
  const pm = $("hookMgrMediaPicker");
  if (bm) {
    bm.addEventListener("input", goMgr);
    bm.addEventListener("change", goMgr);
  }
  if (vm) {
    vm.addEventListener("input", goMgr);
    vm.addEventListener("change", goMgr);
  }
  if (pm) {
    pm.addEventListener("change", () => requestAnimationFrame(goMgr));
  }
  const pbsMgr = $("hookMgr_media_playback_speed");
  if (pbsMgr) {
    const onSpeed = () => {
      clearMgrVal();
      scheduleRefreshHookMgrMediaDurationPlaceholder();
    };
    pbsMgr.addEventListener("input", onSpeed);
    pbsMgr.addEventListener("change", onSpeed);
  }
  const pbsIns = $("hookInsert_media_playback_speed");
  if (pbsIns) {
    const onSpeedIns = () => {
      clearInsVal();
      scheduleRefreshHookInsertMediaDurationPlaceholder();
    };
    pbsIns.addEventListener("input", onSpeedIns);
    pbsIns.addEventListener("change", onSpeedIns);
  }
}

/** 将模版里的 ink_progress / subtitle_ink_progress 规范为下拉 value："" | karaoke | smooth */
function normalizeInkProgressForSelect(raw) {
  if (raw === true || raw === 1) return "karaoke";
  const s = String(raw == null ? "" : raw)
    .trim()
    .toLowerCase();
  if (
    s === "" ||
    s === "instant" ||
    s === "none" ||
    s === "off" ||
    s === "false" ||
    s === "0" ||
    s === "no"
  ) {
    return "";
  }
  if (
    s === "karaoke" ||
    s === "step" ||
    s === "ktv" ||
    s === "true" ||
    s === "1"
  ) {
    return "karaoke";
  }
  if (s === "smooth" || s === "karaoke_smooth" || s === "gradient") {
    return "smooth";
  }
  return "";
}

function hwfElMatchesKind(el, kind) {
  const panel = el.closest("[data-hwf-mode]");
  if (!panel) return true;
  const m = panel.getAttribute("data-hwf-mode");
  if (m === "text" || m === "text_layout") {
    return kind === "text";
  }
  if (m === "media_timing") {
    return kind === "media" || kind === "media_group";
  }
  if (m === "overlay_only") {
    return kind !== "text";
  }
  return m === kind;
}

function fillHotwordForm(item) {
  const form = $("hwDlgForm");
  if (!form) return;
  const kind = getHwKindFromUI();
  form.querySelectorAll("[data-hwf]").forEach((el) => {
    const key = el.dataset.hwf;
    if (!key) return;
    if (!hwfElMatchesKind(el, kind)) {
      const panel = el.closest("[data-hwf-mode]");
      const pm = panel && panel.getAttribute("data-hwf-mode");
      if (
        pm === "overlay_only" ||
        pm === "media_timing" ||
        pm === "text" ||
        pm === "text_layout"
      ) {
        if (el.type === "checkbox") el.checked = false;
        else if (el.tagName === "SELECT") el.value = "";
        else el.value = "";
      }
      return;
    }
    let v = item[key];
    if (key === "ink_progress") {
      v =
        item.ink_progress !== undefined && item.ink_progress !== null
          ? item.ink_progress
          : item.subtitle_ink_progress;
    }
    if (el.type === "checkbox") {
      if (key === "mute_video") {
        el.checked = v !== false;
        return;
      }
      el.checked = v === true || v === "true" || v === 1;
      return;
    }
    if (el.tagName === "SELECT") {
      if (key === "ink_progress") {
        el.value = normalizeInkProgressForSelect(v);
        return;
      }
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
    if (key === "media_playback_speed") {
      const wrap = $("hwMediaSpeedRow");
      if (wrap && wrap.hidden) return;
    }
    if (key === "mute_video") {
      const wrap = $("hwMediaMuteVideoRow");
      if (wrap && wrap.hidden) return;
      out[key] = !!el.checked;
      return;
    }
    if (
      key === "sfx" ||
      key === "sfx_gain_db" ||
      key === "sfx_max_duration_sec"
    ) {
      const fs = $("hwSfxFieldset");
      if (fs && fs.hidden) return;
    }
    if (
      key === "media_placement" ||
      key === "center_media_max_w_px" ||
      key === "center_media_max_h_px"
    ) {
      const wrap = $("hwMediaPlacementSizeWrap");
      if (wrap && wrap.hidden) return;
    }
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

function escapeHtmlPlain(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const SCENE_HW_HIT_MOD = 8;

/** 口播正文中各 &lt;hook id=&quot;…&quot;&gt;…&lt;/hook&gt; 整块区间（与 strip_hook_markers 同形）。 */
function collectHookBlockRanges(body) {
  const b = body != null ? String(body) : "";
  if (!b) return [];
  const re =
    /<hook\s+id\s*=\s*['"][^'"]+['"]\s*>[\s\S]*?<\/hook\s*>/gi;
  const out = [];
  let m;
  while ((m = re.exec(b)) !== null) {
    out.push({ start: m.index, end: m.index + m[0].length });
  }
  return out;
}

/** 口播正文中与各热词短语字面匹配的区间（不重叠；同起点取长）。 */
function collectHotwordMatchRanges(body, hotwords) {
  const b = body != null ? String(body) : "";
  if (!b || !Array.isArray(hotwords)) return [];
  const raw = [];
  hotwords.forEach((hw, j) => {
    const phrase = hotwordDisplayPhrase(hw);
    if (!phrase) return;
    let from = 0;
    while (from <= b.length) {
      const idx = b.indexOf(phrase, from);
      if (idx === -1) break;
      raw.push({ start: idx, end: idx + phrase.length, j });
      from = idx + 1;
    }
  });
  raw.sort((a, b) => a.start - b.start || b.end - a.end);
  const out = [];
  let lastEnd = -1;
  for (const r of raw) {
    if (r.start < lastEnd) continue;
    out.push(r);
    lastEnd = r.end;
  }
  return out;
}

/** 单段正文内热词高亮（不含 hook 切分）。 */
function buildHotwordHighlightForSegment(body, hotwords) {
  const b = body != null ? String(body) : "";
  const ranges = collectHotwordMatchRanges(b, hotwords);
  if (ranges.length === 0) return escapeHtmlPlain(b);
  let html = "";
  let pos = 0;
  for (const r of ranges) {
    if (r.start > pos) html += escapeHtmlPlain(b.slice(pos, r.start));
    const cls = "scene-hw-hit scene-hw-hit--" + (r.j % SCENE_HW_HIT_MOD);
    html +=
      '<span class="' +
      cls +
      '">' +
      escapeHtmlPlain(b.slice(r.start, r.end)) +
      "</span>";
    pos = r.end;
  }
  if (pos < b.length) html += escapeHtmlPlain(b.slice(pos));
  return html;
}

/** 口播底层高亮：hook 整块用 .scene-hook-hit，其余与热词 .scene-hw-hit 一致（钩内不再套热词色避免打架）。 */
function buildSceneTextHighlightHtml(body, hotwords) {
  const b = body != null ? String(body) : "";
  const hooks = collectHookBlockRanges(b);
  if (hooks.length === 0) {
    return buildHotwordHighlightForSegment(b, hotwords);
  }
  hooks.sort((a, c) => a.start - c.start);
  let html = "";
  let pos = 0;
  let hi = 0;
  for (const hr of hooks) {
    if (hr.start > pos) {
      html += buildHotwordHighlightForSegment(
        b.slice(pos, hr.start),
        hotwords
      );
    }
    const cls =
      "scene-hook-hit scene-hook-hit--" + hi % SCENE_HW_HIT_MOD;
    hi += 1;
    html +=
      '<span class="' +
      cls +
      '">' +
      escapeHtmlPlain(b.slice(hr.start, hr.end)) +
      "</span>";
    pos = hr.end;
  }
  if (pos < b.length) {
    html += buildHotwordHighlightForSegment(b.slice(pos), hotwords);
  }
  return html;
}

/** 口播 textarea 与底层高亮层同步（热词匹配 + hook 标记着色）。 */
function syncSceneTextHotwordHighlight(ta) {
  if (!ta || ta.tagName !== "TEXTAREA") return;
  const stack = ta.closest(".scene-text-stack");
  const back = stack && stack.querySelector(".scene-text-back");
  if (!back) return;
  const row = ta.closest(".scene-row");
  const idx =
    row && row.dataset && row.dataset.index != null
      ? parseInt(row.dataset.index, 10)
      : NaN;
  const hotwords =
    !Number.isNaN(idx) && cfg && cfg.scenes && cfg.scenes[idx]
      ? cfg.scenes[idx].hotwords
      : null;
  back.innerHTML = buildSceneTextHighlightHtml(
    ta.value,
    Array.isArray(hotwords) ? hotwords : []
  );
  back.scrollTop = ta.scrollTop;
  back.scrollLeft = ta.scrollLeft;
}

/** 热词弹窗顶栏：分镜号、下标 + 当前条短语（与合并 defaults 后一致）；无文案时给媒体/多格短提示。 */
function formatHwDlgTitle(sceneIdx, j, merged) {
  const head = "分镜 #" + (sceneIdx + 1) + " · hotwords[" + j + "]";
  let tail = hotwordDisplayPhrase(merged);
  if (!tail) {
    const kind = inferHotwordKind(merged);
    if (kind === "media") {
      const m = String(
        merged.media || merged.image || merged.video || ""
      ).trim();
      if (m) tail = m.replace(/^.*\//, "") || m;
    } else if (kind === "media_group") {
      const mg = merged.media_group;
      if (Array.isArray(mg) && mg.length) tail = "多格素材 ×" + mg.length;
    }
  }
  tail = String(tail || "").trim();
  if (tail.length > 44) tail = tail.slice(0, 44) + "…";
  return tail ? head + " · " + tail : head;
}

/** 口播正文中该短语首次出现的下标；空串或未出现排在最后（与管线「按正文顺序」一致）。 */
function hotwordPhraseFirstIndex(phrase, body) {
  const p = String(phrase ?? "").trim();
  const b = body != null ? String(body) : "";
  if (!p || !b) return Number.MAX_SAFE_INTEGER;
  const idx = b.indexOf(p);
  return idx === -1 ? Number.MAX_SAFE_INTEGER : idx;
}

/**
 * 按当前口播正文中的出现顺序排列热词（同位置保留 hotwords[] 原序）。
 * @returns {{ hw: object, j: number }[]}
 */
function hotwordEntriesInBodyOrder(scene, bodyText) {
  const list = Array.isArray(scene.hotwords) ? scene.hotwords : [];
  const body = bodyText != null ? String(bodyText) : "";
  const entries = list.map((hw, j) => {
    const phrase = hotwordDisplayPhrase(hw);
    return { hw, j, pos: hotwordPhraseFirstIndex(phrase, body) };
  });
  entries.sort((a, b) => {
    if (a.pos !== b.pos) return a.pos - b.pos;
    return a.j - b.j;
  });
  return entries.map(({ hw, j }) => ({ hw, j }));
}

/** 就地重排 scene.hotwords，与当前口播正文中各短语首次出现顺序一致（写入 JSON 与 chip 一致）。 */
function reorderSceneHotwordsByBodyText(scene, bodyText) {
  if (!scene || !Array.isArray(scene.hotwords) || scene.hotwords.length <= 1) return;
  const ordered = hotwordEntriesInBodyOrder(scene, bodyText);
  const newList = ordered.map(({ hw }) => hw);
  scene.hotwords.splice(0, scene.hotwords.length, ...newList);
}

function buildHotwordStrip(scene, ta, sceneIdx, rowEl) {
  const list = Array.isArray(scene.hotwords) ? scene.hotwords : [];
  if (list.length === 0) return null;
  const body =
    ta && ta.value != null ? String(ta.value) : String(scene.text ?? "");
  const ordered = hotwordEntriesInBodyOrder(scene, body);
  const strip = document.createElement("div");
  strip.className = "scene-hw-strip";
  strip.setAttribute("role", "group");
  strip.setAttribute(
    "aria-label",
    "本分镜热词列表（顺序与口播正文中首次出现一致），点击某项打开编辑；口播内选中匹配片段也会弹出编辑"
  );
  const lab = document.createElement("span");
  lab.className = "scene-hw-strip-label";
  lab.textContent = "热词";
  strip.appendChild(lab);
  ordered.forEach(({ hw, j }) => {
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

/** 口播变更时仅重绘热词条；保存到磁盘时 persistTemplate 会重排 hotwords[]。 */
function replaceHotwordStripInTextWrap(textWrap, scene, ta, sceneIdx, rowEl) {
  if (!textWrap || !ta) return;
  const oldStrip = textWrap.querySelector(".scene-hw-strip");
  const nu = buildHotwordStrip(scene, ta, sceneIdx, rowEl);
  if (oldStrip) oldStrip.remove();
  if (nu && textWrap.contains(ta)) {
    const stack = textWrap.querySelector(".scene-text-stack");
    if (stack) textWrap.insertBefore(nu, stack);
    else textWrap.insertBefore(nu, ta);
  }
}

let hwEditSceneIdx = -1;
let hwEditHotwordIdx = -1;
/** 本次弹窗是否为「未保存前临时 push 的」热词条；取消/关闭时从 hotwords[] 移除。 */
let hwPendingProvisionalIdx = -1;
/** 选区检测延后执行；鼠标/触摸拖选结束在 window 级 pointerup + rAF 后调度，键盘扩选用 keyup。 */
let hwSelectOpenTimer = null;
/** 本次拖选是否从口播 textarea 按下开始（用于 window 级 mouseup/touchend 判定，避免误弹窗）。 */
let hwSceneTextPointerDown = false;

/**
 * 口播框选区对应的原文切片。`captured` 为调度/点按钮瞬间的快照，避免失焦或 30ms 延迟后读数漂移。
 * @param {{ start: number, end: number } | null | undefined} captured
 */
function sceneTextSelectionSlice(ta, captured) {
  const v = ta.value != null ? String(ta.value) : "";
  const n = v.length;
  let ss;
  let se;
  if (
    captured &&
    typeof captured.start === "number" &&
    typeof captured.end === "number"
  ) {
    ss = Math.max(0, Math.min(Math.floor(captured.start), n));
    se = Math.max(0, Math.min(Math.floor(captured.end), n));
  } else {
    ss = Math.max(0, Math.min(ta.selectionStart | 0, n));
    se = Math.max(0, Math.min(ta.selectionEnd | 0, n));
  }
  if (se < ss) {
    const t = ss;
    ss = se;
    se = t;
  }
  return { v, ss, se, rawSlice: v.slice(ss, se) };
}

function collapseSceneTextCaretEnd(ta) {
  if (!ta || ta.tagName !== "TEXTAREA") return;
  const c = ta.selectionEnd;
  requestAnimationFrame(() => {
    if (!ta.isConnected) return;
    ta.focus();
    ta.setSelectionRange(c, c);
  });
}

function syncSceneTextFromRow(sceneIdx, rowEl) {
  if (!cfg || !cfg.scenes[sceneIdx] || !rowEl) return;
  const ta = rowEl.querySelector(".scene-text");
  if (ta) cfg.scenes[sceneIdx].text = ta.value ?? "";
}

function showHotwordModal(sceneIdx, j, provisionalNew) {
  const scene = cfg.scenes[sceneIdx];
  if (!scene || !Array.isArray(scene.hotwords)) return;
  const hotwords = scene.hotwords;
  if (j < 0 || j >= hotwords.length) return;
  const item = hotwords[j];
  hwPendingProvisionalIdx = provisionalNew === true ? j : -1;
  hwEditSceneIdx = sceneIdx;
  hwEditHotwordIdx = j;
  const dlg = $("hwDlg");
  clearHwValidation();
  const def = cfg ? getEffectiveHotwordsDefaults(cfg, sceneIdx) : {};
  const merged = { ...def, ...item };
  const title = $("hwDlgTitle");
  if (title) title.textContent = formatHwDlgTitle(sceneIdx, j, merged);
  const kind = inferHotwordKind(merged);
  setHwKindUI(kind, merged);
  applyMaterialBaseStripToForm(merged);
  applySfxBaseStripToForm(merged);
  const mhAi = $("hwDlgMaterialHintAi");
  if (mhAi) {
    mhAi.value = readMaterialHintFromObject(item);
  }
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
    /** 始终在延迟末尾读当前选区；勿在拖选中途用 select 快照，否则会落成「只选中首字」等中间态。 */
    maybeOpenHotwordEditorFromTextSelection(sceneIdx, rowEl, null);
  }, 50);
}

let hwWindowPointerUpRaf = false;
function onWindowPointerUpFinishSceneTextSelect() {
  const had = hwSceneTextPointerDown;
  hwSceneTextPointerDown = false;
  if (!had) return;
  if (hwWindowPointerUpRaf) return;
  hwWindowPointerUpRaf = true;
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      hwWindowPointerUpRaf = false;
      const dlg = $("hwDlg");
      if (dlg && dlg.open) return;
      const panel = $("sceneEditor");
      const row = panel && panel.querySelector(".scene-row");
      if (!row) return;
      const ta = row.querySelector("textarea.scene-text");
      if (!ta || ta.selectionStart === ta.selectionEnd) return;
      const i = parseInt(row.dataset.index, 10);
      if (Number.isNaN(i)) return;
      scheduleMaybeOpenHotwordFromSelection(i, row);
    });
  });
}

function wireGlobalHotwordPointerUpForSelection() {
  window.addEventListener("mouseup", onWindowPointerUpFinishSceneTextSelect, true);
  window.addEventListener(
    "touchend",
    onWindowPointerUpFinishSceneTextSelect,
    { capture: true, passive: true }
  );
}

/**
 * 口播框内选中非空片段时（与「编辑热词」一致）：
 * - 选区与某条热词的 text / subtitle_match 匹配 → 打开该条；
 * - 否则 → 用选区新建一条热词并打开编辑。
 */
function maybeOpenHotwordEditorFromTextSelection(sceneIdx, rowEl, captured) {
  if (!cfg || !rowEl) return;
  const dlg = $("hwDlg");
  if (dlg && dlg.open) return;
  syncSceneTextFromRow(sceneIdx, rowEl);
  const ta = rowEl.querySelector(".scene-text");
  if (!ta) return;
  const { rawSlice } = sceneTextSelectionSlice(ta, captured);
  const selected = rawSlice.trim();
  if (!selected) return;
  const scene = cfg.scenes[sceneIdx];
  if (!scene) return;

  ensureSceneHotwords(scene);
  const hotwords = scene.hotwords;
  let j = findHotwordIndex(hotwords, selected);
  let provisionalNew = false;
  if (j < 0) {
    hotwords.push(makeTemplateHotword(selected));
    j = hotwords.length - 1;
    provisionalNew = true;
  }
  showHotwordModal(sceneIdx, j, provisionalNew);
}

function openHotwordEditorFromRow(sceneIdx, rowEl, captured) {
  if (!cfg || !rowEl) return;
  syncSceneTextFromRow(sceneIdx, rowEl);
  const ta = rowEl.querySelector(".scene-text");
  if (!ta) return;
  const { rawSlice } = sceneTextSelectionSlice(ta, captured);
  const selected = rawSlice.trim();
  const scene = cfg.scenes[sceneIdx];
  ensureSceneHotwords(scene);
  const hotwords = scene.hotwords;
  let j = findHotwordIndex(hotwords, selected);
  let provisionalNew = false;
  if (j < 0) {
    if (selected) {
      hotwords.push(makeTemplateHotword(selected));
      j = hotwords.length - 1;
      provisionalNew = true;
    } else if (hotwords.length === 0) {
      hotwords.push(makeTemplateHotword(""));
      j = 0;
      provisionalNew = true;
    } else {
      j = hotwords.length - 1;
    }
  }
  showHotwordModal(sceneIdx, j, provisionalNew);
}

async function saveHotwordDialog() {
  if (hwEditSceneIdx < 0 || hwEditHotwordIdx < 0) return;
  const kind = getHwKindFromUI();
  const check = validateHotwordForm(kind);
  if (!check.ok) {
    showHwValidation(check.errors, check.highlightIds);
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
  delete extraObj.material_hint;
  for (let li = 0; li < MATERIAL_HINT_LEGACY_KEYS.length; li++) {
    delete extraObj[MATERIAL_HINT_LEGACY_KEYS[li]];
  }
  const sc = cfg.scenes[hwEditSceneIdx];
  if (!sc) return;
  if (!Array.isArray(sc.hotwords)) sc.hotwords = [];
  const prevHw = sc.hotwords[hwEditHotwordIdx];
  const parsed = {
    ...extraObj,
    ...collectHotwordForm(prevHw, kind),
  };
  if (kind === "media" && parsed.media_fill_canvas === true) {
    delete parsed.media_placement;
    delete parsed.center_media_max_w_px;
    delete parsed.center_media_max_h_px;
  }
  const hwMediaRow = $("hwfMediaPathRow");
  if (kind === "media" && hwMediaRow && pathRowIsExplicitOff(hwMediaRow)) {
    parsed.media = null;
  } else if (kind === "media" && parsed.media != null) {
    const rel = String(parsed.media).trim();
    if (rel) {
      parsed.media = materialJoin(getMaterialBaseFromUi(), rel);
    } else {
      delete parsed.media;
    }
  }
  if (
    kind === "media" &&
    parsed.media != null &&
    String(parsed.media).trim() &&
    !isVideoPath(String(parsed.media))
  ) {
    delete parsed.media_playback_speed;
    delete parsed.mute_video;
  }
  try {
    localStorage.setItem(CS_MATERIAL_BASE_KEY, getMaterialBaseFromUi());
  } catch (e) {
    /* ignore */
  }
  try {
    localStorage.setItem(CS_SFX_BASE_KEY, getSfxBaseFromUi());
  } catch (e) {
    /* ignore */
  }
  const hwSfxRow = $("hwfSfxPathRow");
  const sfxExplicitOff = !!(hwSfxRow && pathRowIsExplicitOff(hwSfxRow));
  if (sfxExplicitOff) {
    parsed.sfx = null;
  } else if (parsed.sfx != null) {
    const rel = String(parsed.sfx).trim();
    if (rel) {
      parsed.sfx = materialJoin(getSfxBaseFromUi(), rel);
    } else {
      delete parsed.sfx;
    }
  }
  if (!shouldShowHotwordSfxFieldset()) {
    if (!sfxExplicitOff) {
      delete parsed.sfx;
      delete parsed.sfx_gain_db;
      delete parsed.sfx_max_duration_sec;
    }
  }
  if (kind === "text") {
    const ipEl = $("hwf_ink_progress");
    if (!ipEl || !String(ipEl.value || "").trim()) {
      delete parsed.ink_progress;
      delete parsed.subtitle_ink_progress;
    }
    const idEl = $("hwf_ink_progress_duration_sec");
    if (!idEl || String(idEl.value || "").trim() === "") {
      delete parsed.ink_progress_duration_sec;
    }
  } else {
    delete parsed.ink_progress;
    delete parsed.subtitle_ink_progress;
    delete parsed.ink_progress_duration_sec;
  }
  if (kind === "text") {
    const es = $("hwf_emphasis_scale");
    if (!es || String(es.value || "").trim() === "") {
      delete parsed.emphasis_scale;
      delete parsed.subtitle_emphasis_scale;
    }
    const ebp = $("hwf_emphasis_boost_px");
    if (!ebp || String(ebp.value || "").trim() === "") {
      delete parsed.emphasis_boost_px;
      delete parsed.subtitle_emphasis_boost_px;
    }
  } else {
    delete parsed.emphasis_scale;
    delete parsed.subtitle_emphasis_scale;
    delete parsed.emphasis_boost_px;
    delete parsed.subtitle_emphasis_boost_px;
  }
  const mhAiEl = $("hwDlgMaterialHintAi");
  applyMaterialHintToObject(
    parsed,
    mhAiEl && mhAiEl.value != null ? mhAiEl.value : "",
  );
  sc.hotwords[hwEditHotwordIdx] = finalizeHotwordObject(parsed, kind);
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
    return;
  }
  hwPendingProvisionalIdx = -1;
  const dlg = $("hwDlg");
  if (dlg) dlg.close();
  renderSingleSceneEditor();
}

async function deleteHotwordDialog() {
  if (hwEditSceneIdx < 0 || hwEditHotwordIdx < 0) return;
  if (
    !(await showSiteConfirm(
      "确定从本分镜的 hotwords[] 中删除这一条？将立即写入模版文件。",
      { title: "删除热词", okText: "确认删除", danger: true }
    ))
  ) {
    return;
  }
  try {
    collectCurrentSceneFromEditor();
  } catch (e) {
    alert(e.message || e);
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
  hwPendingProvisionalIdx = -1;
  const dlg = $("hwDlg");
  if (dlg) dlg.close();
  /** 先重绘热词 chip，再写盘；避免等网络返回后条才消失（与一键清除热词一致）。 */
  renderSingleSceneEditor();
  try {
    await persistTemplate({ silent: true });
  } catch (e) {
    alert(e.message || e);
  }
}

/**
 * MiniMax 文生图/文生视频控制区（API Key 仅服务端从 account/minimax.env 读取）。
 */
/**
 * 与 server._minimax_save_stem_from_prompt 一致：在 prompt 前最多 maxChars 字内随机取一段作 keyword（保存名）。
 */
function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => resolve(String(fr.result || ""));
    fr.onerror = () => reject(fr.error || new Error("读取文件失败"));
    fr.readAsDataURL(file);
  });
}

/** 将文生图返回的 saved 统一为字符串数组（兼容单行/多行字符串）。 */
function coerceMinimaxSavedList(saved) {
  if (saved == null) return [];
  if (Array.isArray(saved)) {
    return saved.map((x) => String(x || "").trim()).filter(Boolean);
  }
  const s = String(saved).trim();
  if (!s) return [];
  if (s.includes("\n")) {
    return s.split(/\n+/).map((x) => x.trim()).filter(Boolean);
  }
  return [s];
}

function templateStemFromPath(templatePath) {
  const p = String(templatePath || "").trim();
  if (!p) return "";
  const base = p.split(/[/\\]/).pop() || p;
  const i = base.lastIndexOf(".");
  return i > 0 ? base.slice(0, i) : base;
}

/**
 * 规范化 MiniMax 落盘相对路径供预览。
 * 兼容误记在 material 根下的「stem_关键词.扩展名」形式（如 material/ubi_ai_productivity_上.png），
 * 纠正为 material/<模版 stem>/scene_n/<关键词>.ext。
 */
function normalizeMinimaxSavedMaterialRel(rel, templatePath, sceneIdx) {
  const r = String(rel || "").trim().replace(/\\/g, "/");
  if (!r || !r.startsWith("material/")) return r;
  const parts = r.split("/").filter(Boolean);
  if (parts[0] !== "material") return r;
  const sceneSegAt = (i) => /^scene_\d+$/i.test(parts[i] || "");

  if (parts.length >= 4 && sceneSegAt(2)) return r;
  if (parts.length === 3 && sceneSegAt(1)) return r;

  const tplStem = templateStemFromPath(templatePath);
  const si =
    Number.isFinite(sceneIdx) && sceneIdx >= 0 ? sceneIdx + 1 : 1;
  const imgExt = /\.(png|jpe?g|webp|gif)$/i;

  if (parts.length === 3 && imgExt.test(parts[2]) && tplStem && parts[1] === tplStem) {
    return `material/${tplStem}/scene_${si}/${parts[2]}`;
  }

  if (parts.length === 2 && imgExt.test(parts[1])) {
    const file = parts[1];
    const extM = file.match(/\.([^.]+)$/i);
    const ext = extM ? extM[1] : "png";
    const base = file.replace(/\.[^.]+$/i, "");
    const cjkTail = base.match(/_([\u4e00-\u9fff]{1,32})$/u);
    if (cjkTail && tplStem) {
      return `material/${tplStem}/scene_${si}/${cjkTail[1]}.${ext}`;
    }
    if (tplStem) {
      return `material/${tplStem}/scene_${si}/${file}`;
    }
  }
  return r;
}

/** material/ 相对路径 → 预览 URL（服务端 /api/workspace/image） */
function workspaceMaterialImageUrl(relPath) {
  const r = String(relPath || "").trim();
  if (!r) return "";
  return `/api/workspace/image?path=${encodeURIComponent(r)}&_=${Date.now()}`;
}

let _workspaceImageLightbox = null;
/** 全屏放大预览 material 配图（须已为仓库内相对路径） */
function showWorkspaceMaterialImageLightbox(relPath) {
  const rel = String(relPath || "").trim();
  if (!rel) return;
  if (!_workspaceImageLightbox) {
    const dlg = document.createElement("dialog");
    dlg.className = "workspace-image-lightbox";
    const scrim = document.createElement("div");
    scrim.className = "workspace-image-lightbox__scrim";
    const panel = document.createElement("div");
    panel.className = "workspace-image-lightbox__panel";
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-mini workspace-image-lightbox__close";
    closeBtn.textContent = "关闭";
    closeBtn.setAttribute("aria-label", "关闭预览");
    const img = document.createElement("img");
    img.className = "workspace-image-lightbox__img";
    img.alt = "";
    const cap = document.createElement("p");
    cap.className = "hint workspace-image-lightbox__cap";
    panel.appendChild(closeBtn);
    panel.appendChild(img);
    panel.appendChild(cap);
    scrim.appendChild(panel);
    dlg.appendChild(scrim);
    const close = () => {
      try {
        if (dlg.open) dlg.close();
      } catch (_) {
        /* ignore */
      }
    };
    closeBtn.addEventListener("click", close);
    scrim.addEventListener("click", (e) => {
      if (e.target === scrim) close();
    });
    dlg.addEventListener("cancel", (e) => {
      e.preventDefault();
      close();
    });
    document.body.appendChild(dlg);
    _workspaceImageLightbox = { dlg, img, cap, close };
  }
  const lb = _workspaceImageLightbox;
  lb.img.src = workspaceMaterialImageUrl(rel);
  lb.img.alt = rel;
  lb.cap.textContent = rel;
  if (typeof lb.dlg.showModal === "function" && !lb.dlg.open) {
    lb.dlg.showModal();
  }
}

function minimaxKeywordStemFromPrompt(prompt, maxChars = 10) {
  const s = String(prompt || "")
    .trim()
    .replace(/\r\n/g, " ")
    .replace(/\n/g, " ");
  if (!s) return "asset";
  const arr = [...s].slice(0, maxChars);
  if (arr.length === 0) return "asset";
  const n = arr.length;
  const ell = 1 + Math.floor(Math.random() * n);
  const start = Math.floor(Math.random() * (n - ell + 1));
  let chunk = arr.slice(start, start + ell).join("").trim();
  if (!chunk) {
    const head = arr.join("").trim();
    chunk = head.slice(0, 1);
  }
  if (!chunk) return "asset";
  const cleaned = chunk
    .replace(/[^\w\u4e00-\u9fff\-]+/gu, "_")
    .replace(/^[._\-]+|[._\-]+$/gu, "");
  return cleaned || "asset";
}

function buildSceneWavespeedGptImage2EditPanel(sc, sceneIdx) {
  const MMV_INVALID = "scene-minimax-fld--invalid";
  const det = document.createElement("details");
  det.className = "scene-minimax-gen";
  bindScenePanelOpenPersistence(
    det,
    currentPath,
    sceneIdx,
    "wavespeed_gptimg2_edit",
    false
  );
  const sum = document.createElement("summary");
  sum.textContent =
    "WaveSpeed GPT Image 2 编辑（参考图 + 指令，与口播共用 WaveSpeed Key）";
  det.appendChild(sum);
  const hint = document.createElement("p");
  hint.className = "hint scene-minimax-gen-hint";
  hint.innerHTML =
    "对应 <a href=\"https://wavespeed.ai/zh-CN/models/openai/gpt-image-2/edit\" target=\"_blank\" rel=\"noopener\">OpenAI GPT Image 2 Edit</a>：上传<strong>一张或多张</strong>参考图，用自然语言描述如何修改；本站先将图上传至 WaveSpeed 换直链再提交。成片保存到 <code>material/&lt;模版名&gt;/scene_<em>n</em>/</code>。保存名：可填下方关键词，否则从 prompt 前最多 10 字随机截取。<code>WAVESPEED_API_KEY</code> 与右侧「WaveSpeed 声音合成视频口播」相同（<code>account/wavespeed.env</code>）。";
  det.appendChild(hint);
  const hintErr = document.createElement("span");
  hintErr.className = "scene-minimax-gen-hint-err";
  hintErr.hidden = true;
  hintErr.setAttribute("aria-live", "polite");
  hint.appendChild(hintErr);

  const mkSelect = (cls, options) => {
    const s = document.createElement("select");
    s.className = cls;
    for (const [val, label] of options) {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = label;
      s.appendChild(o);
    }
    return s;
  };

  const fs = document.createElement("fieldset");
  fs.className = "hw-fs scene-minimax-fs";
  const leg = document.createElement("legend");
  leg.textContent = "GPT Image 2 编辑";
  fs.appendChild(leg);

  const labFiles = document.createElement("div");
  labFiles.className =
    "scene-minimax-fld scene-minimax-fld--block scene-minimax-i2i-wrap";
  const rowFile = document.createElement("div");
  rowFile.className = "row inf-upload-row scene-minimax-i2i-line";
  const labRefFile = document.createElement("label");
  labRefFile.className =
    "grow inf-upload-field scene-minimax-fld scene-minimax-fld--block scene-minimax-i2i-fld";
  labRefFile.innerHTML = "<span class=\"hw-lbl\">参考图（必选，可多选）</span>";
  const refPick = document.createElement("div");
  refPick.className = "inf-upload-picker";
  const refBrowse = document.createElement("button");
  refBrowse.type = "button";
  refBrowse.className = "btn-mini";
  refBrowse.textContent = "浏览…";
  const refName = document.createElement("span");
  refName.className = "hint inf-upload-name";
  refName.textContent = "未选择任何文件";
  const refFileInput = document.createElement("input");
  refFileInput.type = "file";
  refFileInput.multiple = true;
  refFileInput.className = "hw-media-file-input ws-gptimg2-refs";
  refFileInput.accept =
    "image/jpeg,image/png,image/webp,image/gif,.jpg,.jpeg,.png,.webp";
  refFileInput.tabIndex = -1;
  const refClear = document.createElement("button");
  refClear.type = "button";
  refClear.className = "btn-mini btn-path-row-clear";
  refClear.textContent = "清除";
  refClear.title = "清空已选参考图";
  refBrowse.addEventListener("click", () => refFileInput.click());
  refFileInput.addEventListener("change", () => {
    const n = refFileInput.files ? refFileInput.files.length : 0;
    refName.textContent = n ? `已选 ${n} 个文件` : "未选择任何文件";
    labFiles.classList.remove(MMV_INVALID);
    labFiles.removeAttribute("title");
  });
  refClear.addEventListener("click", () => {
    refFileInput.value = "";
    refName.textContent = "未选择任何文件";
    labFiles.classList.remove(MMV_INVALID);
    labFiles.removeAttribute("title");
  });
  refPick.appendChild(refBrowse);
  refPick.appendChild(refName);
  refPick.appendChild(refFileInput);
  refPick.appendChild(refClear);
  labRefFile.appendChild(refPick);
  rowFile.appendChild(labRefFile);
  labFiles.appendChild(rowFile);
  fs.appendChild(labFiles);

  const labPrompt = document.createElement("label");
  labPrompt.className = "scene-minimax-fld scene-minimax-fld--block";
  labPrompt.innerHTML =
    "<span class=\"hw-lbl\">prompt · 编辑指令</span>";
  const taPrompt = document.createElement("textarea");
  taPrompt.className = "scene-minimax-prompt ws-gptimg2-prompt";
  taPrompt.rows = 4;
  taPrompt.placeholder =
    "用自然语言说明要如何修改参考图（背景、光影、风格、构图等）…";
  labPrompt.appendChild(taPrompt);
  fs.appendChild(labPrompt);

  const labKw = document.createElement("label");
  labKw.className = "scene-minimax-fld scene-minimax-fld--block";
  labKw.innerHTML =
    "<span class=\"hw-lbl\">保存文件名关键词（可选）</span>";
  const inpKw = document.createElement("input");
  inpKw.type = "text";
  inpKw.className = "ws-gptimg2-keyword";
  inpKw.spellcheck = false;
  inpKw.autocomplete = "off";
  inpKw.placeholder = "留空则从 prompt 随机截取";
  labKw.appendChild(inpKw);
  fs.appendChild(labKw);

  const row1 = document.createElement("div");
  row1.className = "scene-minimax-ctrl-row scene-minimax-ctrl-row--wrap";
  const labAr = document.createElement("label");
  labAr.className = "scene-minimax-fld";
  labAr.innerHTML = "<span class=\"hw-lbl\">aspect_ratio</span>";
  const selAr = mkSelect("ws-gptimg2-aspect", [
    ["", "（默认，随参考图）"],
    ["1:1", "1:1"],
    ["16:9", "16:9"],
    ["9:16", "9:16"],
    ["4:3", "4:3"],
    ["3:4", "3:4"],
    ["3:2", "3:2"],
    ["2:3", "2:3"],
    ["21:9", "21:9"],
  ]);
  labAr.appendChild(selAr);
  row1.appendChild(labAr);

  const labRes = document.createElement("label");
  labRes.className = "scene-minimax-fld";
  labRes.innerHTML = "<span class=\"hw-lbl\">resolution</span>";
  const selRes = mkSelect("ws-gptimg2-resolution", [
    ["1k", "1k"],
    ["2k", "2k"],
    ["4k", "4k"],
  ]);
  labRes.appendChild(selRes);
  row1.appendChild(labRes);

  const labQual = document.createElement("label");
  labQual.className = "scene-minimax-fld";
  labQual.innerHTML = "<span class=\"hw-lbl\">quality</span>";
  const selQual = mkSelect("ws-gptimg2-quality", [
    ["low", "low"],
    ["medium", "medium"],
    ["high", "high"],
  ]);
  selQual.value = "medium";
  labQual.appendChild(selQual);
  row1.appendChild(labQual);

  const labOf = document.createElement("label");
  labOf.className = "scene-minimax-fld";
  labOf.innerHTML = "<span class=\"hw-lbl\">output_format</span>";
  const selOf = mkSelect("ws-gptimg2-output-format", [
    ["png", "png"],
    ["jpeg", "jpeg"],
    ["webp", "webp"],
  ]);
  labOf.appendChild(selOf);
  row1.appendChild(labOf);
  fs.appendChild(row1);

  const rowChk = document.createElement("div");
  rowChk.className = "scene-minimax-chk-row";
  const chkSync = document.createElement("label");
  chkSync.className = "hw-fld hw-inline";
  chkSync.innerHTML =
    "<input type=\"checkbox\" class=\"ws-gptimg2-sync\" checked /> enable_sync_mode";
  rowChk.appendChild(chkSync);
  fs.appendChild(rowChk);

  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn-mini btn-ws-gptimg2-edit btn-minimax-gen";
  btn.textContent = "生成并保存图片";
  fs.appendChild(btn);
  const status = document.createElement("pre");
  status.className = "mmx-status-img scene-minimax-status";
  status.textContent = "";
  status.hidden = true;
  fs.appendChild(status);
  const mmxPreviewHost = document.createElement("div");
  mmxPreviewHost.className = "mmx-img-gen-preview-host";
  mmxPreviewHost.hidden = true;
  const mmxPreviewHint = document.createElement("p");
  mmxPreviewHint.className = "hint mmx-img-gen-preview-hint";
  mmxPreviewHint.textContent = "生成结果预览（点击缩略图放大）";
  const mmxThumbRow = document.createElement("div");
  mmxThumbRow.className = "mmx-img-gen-thumb-row";
  mmxPreviewHost.appendChild(mmxPreviewHint);
  mmxPreviewHost.appendChild(mmxThumbRow);
  fs.appendChild(mmxPreviewHost);
  det.appendChild(fs);

  const setMmxPre = (pre, msg) => {
    const s = msg == null ? "" : String(msg);
    pre.textContent = s;
    pre.hidden = !s.trim();
  };
  const setBusy = (on) => {
    btn.disabled = !!on;
  };

  const clearFieldErrors = () => {
    det.querySelectorAll(`.${MMV_INVALID}`).forEach((el) => {
      el.classList.remove(MMV_INVALID);
    });
    hint.classList.remove("scene-minimax-gen-hint--invalid");
    hintErr.hidden = true;
    hintErr.textContent = "";
    [labPrompt, labFiles].forEach((el) => {
      if (el) el.removeAttribute("title");
    });
  };
  const markFieldInvalid = (fieldLabel, opts = {}) => {
    if (!fieldLabel) return;
    fieldLabel.classList.add(MMV_INVALID);
    const { title, focusEl } = opts;
    if (title) fieldLabel.title = title;
    det.open = true;
    fieldLabel.scrollIntoView({ block: "nearest", behavior: "smooth" });
    if (focusEl && typeof focusEl.focus === "function") {
      try {
        focusEl.focus({ preventScroll: true });
      } catch (_) {
        focusEl.focus();
      }
    }
  };
  const markHintInvalid = (msg) => {
    hint.classList.add("scene-minimax-gen-hint--invalid");
    hintErr.textContent = msg;
    hintErr.hidden = !msg;
    det.open = true;
    hint.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };

  const clearMmxImgPreviews = () => {
    mmxThumbRow.replaceChildren();
    mmxPreviewHost.hidden = true;
  };
  const setMmxImgPreviews = (rels) => {
    mmxThumbRow.replaceChildren();
    const tp = String(currentPath || "").trim();
    const list = coerceMinimaxSavedList(rels);
    for (const relRaw of list) {
      const raw = String(relRaw || "").trim();
      if (!raw) continue;
      const relStr = normalizeMinimaxSavedMaterialRel(raw, tp, sceneIdx);
      const wrap = document.createElement("div");
      wrap.className = "mmx-img-gen-thumb-wrap";
      const thumb = document.createElement("img");
      thumb.className = "mmx-img-gen-thumb";
      thumb.decoding = "async";
      thumb.loading = "lazy";
      thumb.alt = relStr;
      thumb.title = "点击放大预览";
      thumb.src = workspaceMaterialImageUrl(relStr);
      thumb.tabIndex = 0;
      thumb.setAttribute("role", "button");
      thumb.addEventListener("click", () => {
        showWorkspaceMaterialImageLightbox(thumb.alt || relStr);
      });
      thumb.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          showWorkspaceMaterialImageLightbox(thumb.alt || relStr);
        }
      });
      wrap.appendChild(thumb);
      mmxThumbRow.appendChild(wrap);
    }
    mmxPreviewHost.hidden = mmxThumbRow.childElementCount === 0;
  };

  taPrompt.addEventListener("input", () => {
    labPrompt.classList.remove(MMV_INVALID);
    labPrompt.removeAttribute("title");
  });

  btn.addEventListener("click", async () => {
    clearFieldErrors();
    const tp = String(currentPath || "").trim();
    if (!tp) {
      markHintInvalid("请先在侧栏加载模版后再生成。");
      return;
    }
    if (!Number.isFinite(sceneIdx) || sceneIdx < 0) {
      markHintInvalid("分镜索引异常，请刷新页面后重试。");
      return;
    }
    const files = refFileInput.files;
    if (!files || files.length === 0) {
      markFieldInvalid(labFiles, {
        title: "请至少选择一张参考图",
        focusEl: refBrowse,
      });
      return;
    }
    const prompt = (taPrompt.value || "").trim();
    if (!prompt) {
      markFieldInvalid(labPrompt, {
        title: "请填写编辑指令 prompt",
        focusEl: taPrompt,
      });
      return;
    }
    const kw = (inpKw.value || "").trim();
    if (
      !(await showSiteConfirm(
        "确定调用 WaveSpeed GPT Image 2 Edit 并写入当前模版的 material 目录吗？将按平台规则计费。",
        { title: "确认编辑图片" }
      ))
    ) {
      return;
    }
    setBusy(true);
    clearMmxImgPreviews();
    setMmxPre(status, "请求中…");
    try {
      const fd = new FormData();
      fd.append("template_path", tp);
      fd.append("scene_index", String(sceneIdx));
      fd.append("prompt", prompt);
      if (kw) fd.append("keyword", kw);
      const ar = (selAr.value || "").trim();
      if (ar) fd.append("aspect_ratio", ar);
      fd.append("resolution", selRes.value || "1k");
      fd.append("quality", selQual.value || "medium");
      fd.append("output_format", selOf.value || "png");
      fd.append(
        "enable_sync_mode",
        chkSync.querySelector("input").checked ? "true" : "false"
      );
      for (let i = 0; i < files.length; i += 1) {
        fd.append("images", files[i]);
      }
      const r = await apiForm("/api/wavespeed/gpt-image-2/edit", fd);
      setMmxPre(
        status,
        `已写入目录：${r.dir}\n` + (r.saved || []).join("\n")
      );
      setMmxImgPreviews(r.saved);
      clearFieldErrors();
    } catch (e) {
      setMmxPre(status, "");
      clearMmxImgPreviews();
      alert(e.message || e);
    } finally {
      setBusy(false);
    }
  });

  return det;
}


function getEffectiveMinimaxTtsModel() {
  const mm =
    cfg &&
    cfg.minimax &&
    typeof cfg.minimax === "object" &&
    !Array.isArray(cfg.minimax)
      ? cfg.minimax
      : {};
  const m = mm.model != null ? String(mm.model).trim() : "";
  return m || "speech-2.8-hd";
}

function minimaxProsodyTagsEnabledForCfg() {
  return MINIMAX_PROSODY_TAG_MODELS.has(getEffectiveMinimaxTtsModel());
}

/**
 * 口播框上方：MiniMax 正文语气词标签插入（仅 speech-2.8-hd / speech-2.8-turbo）。
 * @param {HTMLTextAreaElement} ta
 */
function buildSceneProsodyToolbar(ta) {
  const wrap = document.createElement("div");
  wrap.className = "scene-prosody-toolbar";
  /** @type {{ start: number, end: number, ta: HTMLTextAreaElement } | null} */
  let lastSavedSel = null;

  /** 记入上次光标（失焦后进工具栏点时 activeElement 已非 textarea）。 */
  const persistTaCaret = () => {
    lastSavedSel = { start: ta.selectionStart, end: ta.selectionEnd, ta };
  };

  const syncCaretIfFocused = () => {
    if (document.activeElement === ta) persistTaCaret();
  };

  const resolveInsertRange = () => {
    if (document.activeElement === ta) {
      return { start: ta.selectionStart, end: ta.selectionEnd };
    }
    if (lastSavedSel && lastSavedSel.ta === ta) {
      return { start: lastSavedSel.start, end: lastSavedSel.end };
    }
    const end = ta.value.length;
    return { start: end, end };
  };

  const modelLabel = () => getEffectiveMinimaxTtsModel();
  const tagsOk = () => minimaxProsodyTagsEnabledForCfg();

  const hint = document.createElement("p");
  hint.className = "hint scene-prosody-hint";

  const syncHint = () => {
    if (tagsOk()) {
      hint.textContent =
        "在口播框内定位光标后展开，点击标签在光标处插入官方括号语气词（如 (sighs)）；与 minimax.env / 模版 TTS 一致。";
    } else {
      hint.textContent =
        "语气词标签仅当模版根级 minimax.model 为 speech-2.8-hd 或 speech-2.8-turbo 时生效；当前为「" +
        modelLabel() +
        "」。";
    }
  };
  syncHint();

  const det = document.createElement("details");
  det.className =
    "scene-prosody-details hw-fs inf-group-details inf-group-fs";
  const sum = document.createElement("summary");
  sum.className = "scene-prosody-summary inf-group-summary";
  sum.title =
    "MiniMax 官方语气词：(laughs) 等；需模型 speech-2.8-hd 或 speech-2.8-turbo";
  const caret = document.createElement("span");
  caret.className = "inf-group-caret scene-prosody-caret";
  caret.setAttribute("aria-hidden", "true");
  const sumText = document.createElement("span");
  sumText.className = "inf-group-summary-text scene-prosody-summary-text";
  sumText.textContent = "插入语气词…";
  sum.appendChild(caret);
  sum.appendChild(sumText);

  sum.addEventListener("mousedown", (ev) => {
    if (!minimaxProsodyTagsEnabledForCfg()) ev.preventDefault();
  });
  sum.addEventListener(
    "touchstart",
    (ev) => {
      if (!minimaxProsodyTagsEnabledForCfg()) ev.preventDefault();
    },
    { passive: false }
  );

  sum.addEventListener(
    "click",
    (ev) => {
      if (!minimaxProsodyTagsEnabledForCfg()) {
        ev.preventDefault();
        det.open = false;
      }
    },
    true
  );

  det.addEventListener("toggle", () => {
    syncHint();
    if (det.open && !minimaxProsodyTagsEnabledForCfg()) {
      det.open = false;
    }
  });

  const grid = document.createElement("div");
  grid.className = "scene-prosody-tag-grid";
  grid.setAttribute("role", "group");
  grid.setAttribute("aria-label", "MiniMax 语气词");

  for (const [tag, zh] of MINIMAX_PROSODY_TAGS) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn-mini scene-prosody-tag-btn";
    b.textContent = zh;
    b.title = "插入 " + tag;
    b.addEventListener("click", () => {
      if (!minimaxProsodyTagsEnabledForCfg()) return;
      const { start, end } = resolveInsertRange();
      const v = ta.value;
      ta.value = v.slice(0, start) + tag + v.slice(end);
      const pos = start + tag.length;
      ta.selectionStart = ta.selectionEnd = pos;
      ta.focus();
      ta.dispatchEvent(new Event("input", { bubbles: true }));
      lastSavedSel = { start: pos, end: pos, ta };
      det.open = false;
    });
    grid.appendChild(b);
  }

  const body = document.createElement("div");
  body.className = "scene-prosody-body inf-group-body";
  body.appendChild(grid);

  det.appendChild(sum);
  det.appendChild(body);
  wrap.appendChild(hint);
  wrap.appendChild(det);

  /** 在工具栏任一子控件收到 mousedown 前（捕获），口播框往往仍持焦，可读到真实 caret。 */
  wrap.addEventListener(
    "mousedown",
    () => {
      if (!tagsOk()) return;
      syncCaretIfFocused();
    },
    true
  );
  ta.addEventListener("blur", persistTaCaret);
  ta.addEventListener("click", syncCaretIfFocused);
  ta.addEventListener("keyup", syncCaretIfFocused);
  ta.addEventListener("select", syncCaretIfFocused);
  ta.addEventListener("input", syncCaretIfFocused);

  const applyDisabledLook = () => {
    const ok = tagsOk();
    det.toggleAttribute("data-prosody-locked", !ok);
    sum.tabIndex = ok ? 0 : -1;
  };
  applyDisabledLook();

  return wrap;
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
  setButtonIconContent(bHw, UI_ICONS.edit, "编辑热词");
  const bClrHw = document.createElement("button");
  bClrHw.type = "button";
  bClrHw.className = "btn-mini btn-danger btn-scene-clear";
  bClrHw.title = "删除本分镜 hotwords[] 全部条目（先提醒、再确认）";
  setButtonIconContent(bClrHw, UI_ICONS.trash, "一键清除热词");
  bClrHw.addEventListener("click", () =>
    clearSceneHotwordsConfirm(i).catch((e) => alert(e.message || e))
  );
  const bClrHook = document.createElement("button");
  bClrHook.type = "button";
  bClrHook.className = "btn-mini btn-danger btn-scene-clear";
  bClrHook.title =
    "删除本分镜 hooks 配置并去掉口播中全部 hook 标记（先提醒、再确认）";
  setButtonIconContent(bClrHook, UI_ICONS.hookClear, "一键清除钩子");
  bClrHook.addEventListener("click", () =>
    clearSceneHooksConfirm(i).catch((e) => alert(e.message || e))
  );
  const btnHookIns = document.createElement("button");
  btnHookIns.type = "button";
  btnHookIns.className = "btn-mini";
  setButtonIconContent(
    btnHookIns,
    UI_ICONS.plus,
    "在光标处插入钩子…"
  );
  const btnHookMgr = document.createElement("button");
  btnHookMgr.type = "button";
  btnHookMgr.className = "btn-mini";
  setButtonIconContent(
    btnHookMgr,
    UI_ICONS.cog,
    "管理 hooks 配置…"
  );
  const btnAiSuggest = document.createElement("button");
  btnAiSuggest.type = "button";
  btnAiSuggest.className = "btn-mini btn-ai-suggest-hooks-hw";
  btnAiSuggest.title =
    "MiniMax：仅依据本镜口播正文建议钩子（hook_1 起顺序编号）与热词占位；素材路径稍后按提示自选";
  setButtonIconContent(btnAiSuggest, UI_ICONS.aiSuggest, "AI 钩子/热词");
  btnAiSuggest.addEventListener("click", () => {
    runMinimaxAiSuggestHooksHotwords(i, btnAiSuggest).catch((e) =>
      alert(e && e.message ? String(e.message) : String(e)),
    );
  });
  const headActions = document.createElement("div");
  headActions.className = "scene-head-actions";
  headActions.appendChild(bHw);
  headActions.appendChild(bClrHw);
  headActions.appendChild(bClrHook);
  headActions.appendChild(btnHookIns);
  headActions.appendChild(btnHookMgr);
  headActions.appendChild(btnAiSuggest);
  head.appendChild(headActions);
  const stack = document.createElement("div");
  stack.className = "scene-text-stack";
  const back = document.createElement("pre");
  back.className = "scene-text-back";
  back.setAttribute("aria-hidden", "true");
  const ta = document.createElement("textarea");
  ta.className = "scene-text";
  ta.placeholder = "本分镜口播正文…";
  ta.value = sc.text != null ? String(sc.text) : "";
  stack.appendChild(back);
  stack.appendChild(ta);
  /** 避免点按钮时 textarea 先失焦导致 selectionStart/End 错乱（与钩高亮样式无关）。 */
  const preventBtnFocusSteal = (ev) => {
    ev.preventDefault();
  };
  btnHookIns.addEventListener("mousedown", preventBtnFocusSteal);
  btnHookIns.addEventListener("touchstart", preventBtnFocusSteal, {
    passive: false,
  });
  btnHookIns.addEventListener("click", () => openHookInsertDialog(ta, i));
  btnHookMgr.addEventListener("click", () => openHookManageDialog(i));
  const textWrap = document.createElement("div");
  textWrap.className = "scene-text-wrap";
  const hwStrip = buildHotwordStrip(sc, ta, i, row);
  if (hwStrip) textWrap.appendChild(hwStrip);
  textWrap.appendChild(buildSceneProsodyToolbar(ta));
  textWrap.appendChild(buildSceneSliceStrip(i));
  textWrap.appendChild(stack);
  ta.addEventListener("input", () => {
    replaceHotwordStripInTextWrap(textWrap, sc, ta, i, row);
    syncSceneTextHotwordHighlight(ta);
    refreshHookMgrLiveFromSceneText();
  });
  ta.addEventListener("scroll", () => {
    back.scrollTop = ta.scrollTop;
    back.scrollLeft = ta.scrollLeft;
  });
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
  inpGap.placeholder = "如 0.5，不写为 0";
  if (sc.gap_after_sec !== undefined && sc.gap_after_sec !== null) {
    inpGap.value = String(sc.gap_after_sec);
  }
  labGap.appendChild(inpGap);
  row3.appendChild(labGap);
  const bgmRaw = sc.bgm_segment && typeof sc.bgm_segment === "object" ? sc.bgm_segment : null;
  const detBgm = document.createElement("details");
  detBgm.className = "scene-bgm";
  bindScenePanelOpenPersistence(detBgm, currentPath, i, "bgm_segment", false);
  const sumBgm = document.createElement("summary");
  sumBgm.textContent = "本分镜 BGM（bgm_segment）";
  const hintBgm = document.createElement("p");
  hintBgm.className = "hint scene-bgm-hint";
  hintBgm.innerHTML =
    "留空路径则本镜沿用根级 <code>bgm.global</code>；填写则仅在本镜时长内替换 bed。下方按「路径 → 电平 → 衔接」分段编辑（与热词弹窗分类型上下布局一致）。";
  const catRow = document.createElement("div");
  catRow.className = "scene-bgm-kind-row";
  catRow.setAttribute("aria-label", "BGM 分段导航");
  const bgmModuleDefs = [
    ["scene-bgm-fs-path", "① 音频路径"],
    ["scene-bgm-fs-gain", "② 音量与循环"],
    ["scene-bgm-fs-xfade", "③ 镜间衔接"],
  ];
  const bgmModuleById = new Map();
  const wireBgmCatLink = (a, targetId) => {
    a.addEventListener("click", (ev) => {
      ev.preventDefault();
      const mod =
        bgmModuleById.get(targetId) ||
        document.getElementById(targetId)?.closest("details.scene-bgm-mod");
      if (mod && mod.tagName === "DETAILS") mod.open = true;
      const target = document.getElementById(targetId);
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  };
  const appendBgmModule = (fieldsetEl, summaryText) => {
    const mod = document.createElement("details");
    mod.className = "scene-bgm-mod";
    const sum = document.createElement("summary");
    sum.textContent = summaryText;
    mod.appendChild(sum);
    mod.appendChild(fieldsetEl);
    bgmStack.appendChild(mod);
    if (fieldsetEl && fieldsetEl.id) {
      bgmModuleById.set(fieldsetEl.id, mod);
      bindScenePanelOpenPersistence(
        mod,
        currentPath,
        i,
        "bgm_segment::" + fieldsetEl.id,
        false
      );
    } else {
      mod.open = false;
    }
    return mod;
  };
  bgmModuleDefs.forEach(([id, label], idx) => {
    if (idx > 0) {
      const sep = document.createElement("span");
      sep.className = "scene-bgm-cat-sep";
      sep.textContent = "·";
      catRow.appendChild(sep);
    }
    const a = document.createElement("a");
    a.className = "scene-bgm-cat-link";
    a.href = "#" + id;
    a.textContent = label;
    wireBgmCatLink(a, id);
    catRow.appendChild(a);
  });
  const bgmStack = document.createElement("div");
  bgmStack.className = "scene-bgm-fields scene-bgm-stack";
  const fsPath = document.createElement("fieldset");
  fsPath.className = "hw-fs scene-bgm-fs scene-bgm-fs--path";
  fsPath.id = "scene-bgm-fs-path";
  const labBgmPath = document.createElement("label");
  labBgmPath.className = "scene-bgm-path-lbl";
  const lblPath = document.createElement("span");
  lblPath.className = "hw-lbl";
  lblPath.innerHTML =
    "素材根路径 + <code>path</code>（<strong>目录…</strong>项目内；<strong>浏览…</strong>系统选音频，可看预览）";
  labBgmPath.appendChild(lblPath);
  const pathRow = document.createElement("div");
  pathRow.className =
    "hw-media-path-row hw-media-path-row--with-base scene-bgm-path-row";
  const baseHost = document.createElement("div");
  baseHost.className = "hw-mat-base-host";
  const baseInline = document.createElement("div");
  baseInline.className = "hw-mat-base-inline";
  const inpBgmBase = document.createElement("input");
  inpBgmBase.type = "text";
  inpBgmBase.className = "scene-bgm-mat-base";
  inpBgmBase.placeholder = "素材根，如 audio/ambience";
  inpBgmBase.spellcheck = false;
  inpBgmBase.autocomplete = "off";
  const btnBgmBaseBrowse = document.createElement("button");
  btnBgmBaseBrowse.type = "button";
  btnBgmBaseBrowse.className = "btn-mini btn-mat-base-pick";
  btnBgmBaseBrowse.title = "在项目内选择目录填入素材根";
  setButtonIconContent(btnBgmBaseBrowse, UI_ICONS.folder, "目录…");
  baseInline.appendChild(inpBgmBase);
  baseInline.appendChild(btnBgmBaseBrowse);
  baseHost.appendChild(baseInline);
  const inpBgmPath = document.createElement("input");
  inpBgmPath.type = "text";
  inpBgmPath.className = "scene-bgm-path";
  inpBgmPath.placeholder = "文件名或子路径，如 scene_001/bed.wav";
  inpBgmPath.spellcheck = false;
  inpBgmPath.autocomplete = "off";
  applyStoredMaterialBaseIfEmpty(inpBgmBase);
  if (bgmRaw && Object.prototype.hasOwnProperty.call(bgmRaw, "path") && bgmRaw.path == null) {
    pathRowSetExplicitOff(pathRow, true);
  } else if (bgmRaw && bgmRaw.path != null) {
    const full = String(bgmRaw.path).trim();
    const getBgmBase = () => trimMaterialSlashes(inpBgmBase.value || "");
    const { base, rel } = splitMediaPathForForm(full, getBgmBase);
    inpBgmBase.value = base;
    inpBgmPath.value = rel;
  }
  wireSceneBgmMaterialBase(inpBgmBase);
  const btnBgmBrowse = document.createElement("button");
  btnBgmBrowse.type = "button";
  btnBgmBrowse.className = "btn-mini";
  btnBgmBrowse.title = "系统文件选择音频（可看预览）";
  setButtonIconContent(btnBgmBrowse, UI_ICONS.folder, "浏览…");
  const pickBgm = document.createElement("input");
  pickBgm.type = "file";
  pickBgm.className = "hw-media-file-input";
  pickBgm.setAttribute(
    "accept",
    "audio/*,.wav,.mp3,.m4a,.aac,.flac,.ogg,.opus,.wma"
  );
  pickBgm.tabIndex = -1;
  pathRow.appendChild(baseHost);
  pathRow.appendChild(inpBgmPath);
  pathRow.appendChild(btnBgmBrowse);
  pathRow.appendChild(pickBgm);
  labBgmPath.appendChild(pathRow);
  const subBgmPath = document.createElement("span");
  subBgmPath.className = "hw-lbl-sub scene-bgm-path-sub";
  subBgmPath.innerHTML =
    "保存时将「素材根」与右侧路径拼接写入 <code>bgm_segment.path</code>；右侧也可直接填相对项目根的完整路径（不必填素材根）。";
  labBgmPath.appendChild(subBgmPath);
  btnBgmBaseBrowse.addEventListener("click", () =>
    openWorkspacePathBrowser({
      baseEl: inpBgmBase,
      relEl: null,
      startPath: inpBgmBase.value,
    })
  );
  wireMediaPathPickerElements(
    inpBgmPath,
    btnBgmBrowse,
    pickBgm,
    () => trimMaterialSlashes(inpBgmBase.value || ""),
    FSA_AUDIO_TYPES
  );
  const btnBgmClear = document.createElement("button");
  btnBgmClear.type = "button";
  btnBgmClear.className = "btn-mini btn-path-row-clear";
  btnBgmClear.setAttribute("data-path-row-clear", "");
  btnBgmClear.title = "清除：本分镜不使用 BGM 素材（path 存 null，该镜为静音 bed，不回落全局曲）";
  btnBgmClear.textContent = "清除";
  pathRow.appendChild(btnBgmClear);
  fsPath.appendChild(labBgmPath);
  appendBgmModule(fsPath, "① 音频路径");
  const fsGain = document.createElement("fieldset");
  fsGain.className = "hw-fs scene-bgm-fs scene-bgm-fs--gain";
  fsGain.id = "scene-bgm-fs-gain";
  const rowBgm2 = document.createElement("div");
  rowBgm2.className = "scene-bgm-ctrl-stack";
  const labGain = document.createElement("label");
  labGain.className = "scene-bgm-gain-lbl";
  const lblG = document.createElement("span");
  lblG.className = "hw-lbl";
  lblG.innerHTML = "音量 <code>gain_db</code>（可选）";
  labGain.appendChild(lblG);
  const inpGain = document.createElement("input");
  inpGain.type = "number";
  inpGain.className = "scene-bgm-gain";
  inpGain.step = "0.5";
  inpGain.placeholder = "缺省沿用全局";
  if (bgmRaw && bgmRaw.gain_db != null && bgmRaw.gain_db !== "") {
    inpGain.value = String(bgmRaw.gain_db);
  }
  labGain.appendChild(inpGain);
  rowBgm2.appendChild(labGain);
  const labLoop = document.createElement("label");
  labLoop.className = "scene-bgm-loop-lbl scene-bgm-loop-inline";
  const cbLoop = document.createElement("input");
  cbLoop.type = "checkbox";
  cbLoop.className = "scene-bgm-loop";
  cbLoop.checked = !(bgmRaw && bgmRaw.loop === false);
  const lblLoop = document.createElement("span");
  lblLoop.className = "hw-lbl scene-bgm-loop-lbl-text";
  lblLoop.innerHTML = "循环铺满本镜时长 <code>loop</code>";
  labLoop.appendChild(cbLoop);
  labLoop.appendChild(lblLoop);
  rowBgm2.appendChild(labLoop);
  fsGain.appendChild(rowBgm2);
  appendBgmModule(fsGain, "② 音量与循环");
  const wrapXf = document.createElement("div");
  wrapXf.className = "scene-bgm-xfade-fields";
  const mkNum = (cls, ph, lblHtml) => {
    const lb = document.createElement("label");
    lb.className = "scene-bgm-xf-item";
    const sp = document.createElement("span");
    sp.innerHTML = lblHtml;
    lb.appendChild(sp);
    const inp = document.createElement("input");
    inp.type = "number";
    inp.className = cls;
    inp.step = "0.05";
    inp.placeholder = ph;
    lb.appendChild(inp);
    return { lb, inp };
  };
  const xIn = mkNum(
    "scene-bgm-xfade-in",
    "从上一镜淡入本镜 BGM（秒）",
    "<code>crossfade_in_sec</code> 本镜左侧"
  );
  const xOut = mkNum(
    "scene-bgm-xfade-out",
    "从本镜淡出至下一镜 BGM（秒）",
    "<code>crossfade_out_sec</code> 本镜右侧"
  );
  const xAl = mkNum(
    "scene-bgm-xfade",
    "左右共用同一秒数时填此项（秒）",
    "<code>crossfade_sec</code> 简写"
  );
  if (bgmRaw) {
    if (bgmRaw.crossfade_in_sec != null) xIn.inp.value = String(bgmRaw.crossfade_in_sec);
    if (bgmRaw.crossfade_out_sec != null) xOut.inp.value = String(bgmRaw.crossfade_out_sec);
    if (bgmRaw.crossfade_sec != null) xAl.inp.value = String(bgmRaw.crossfade_sec);
  }
  wrapXf.appendChild(xIn.lb);
  wrapXf.appendChild(xOut.lb);
  wrapXf.appendChild(xAl.lb);
  const fsXf = document.createElement("fieldset");
  fsXf.className = "hw-fs scene-bgm-fs scene-bgm-fs--xfade";
  fsXf.id = "scene-bgm-fs-xfade";
  const xfHint = document.createElement("p");
  xfHint.className = "hint scene-bgm-xf-hint";
  xfHint.innerHTML =
    "可覆盖镜间 BGM 叠化；根级默认见 <code>bgm.segment_crossfade_sec</code>。";
  fsXf.appendChild(xfHint);
  fsXf.appendChild(wrapXf);
  appendBgmModule(fsXf, "③ 镜间衔接");
  detBgm.appendChild(sumBgm);
  detBgm.appendChild(hintBgm);
  detBgm.appendChild(catRow);
  detBgm.appendChild(bgmStack);
  const det = document.createElement("details");
  det.className = "scene-bridge";
  const bridgeObj =
    sc.bridge_after && typeof sc.bridge_after === "object" ? sc.bridge_after : null;
  bindScenePanelOpenPersistence(det, currentPath, i, "bridge_after", false);
  const sum = document.createElement("summary");
  sum.textContent = "bridge_after（该镜片尾过渡）";
  det.appendChild(sum);
  const hintBridge = document.createElement("p");
  hintBridge.className = "hint scene-bgm-hint";
  hintBridge.innerHTML =
    "本镜结束后插入过渡素材，再进入下一镜。支持素材路径、时长/画面适配、音轨混音等；少见键可写到「其他字段 JSON」。";
  det.appendChild(hintBridge);
  const bridgeCats = document.createElement("div");
  bridgeCats.className = "scene-bgm-kind-row";
  bridgeCats.setAttribute("aria-label", "bridge_after 分段导航");
  [
    ["scene-bridge-mod-media", "① 素材与文案"],
    ["scene-bridge-mod-visual", "② 时长与画面"],
    ["scene-bridge-mod-audio", "③ 音轨与混音"],
    ["scene-bridge-mod-extra", "④ 其他字段 JSON"],
  ].forEach(([id, label], idx) => {
    if (idx > 0) {
      const sep = document.createElement("span");
      sep.className = "scene-bgm-cat-sep";
      sep.textContent = "·";
      bridgeCats.appendChild(sep);
    }
    const a = document.createElement("a");
    a.className = "scene-bgm-cat-link";
    a.href = "#" + id;
    a.textContent = label;
    a.setAttribute("data-open-details", "#" + id);
    bridgeCats.appendChild(a);
  });
  det.appendChild(bridgeCats);
  const bridgeKeySet = new Set(Array.from(BRIDGE_FORM_KEYS));
  const bridgeExtraObj = {};
  if (bridgeObj) {
    Object.keys(bridgeObj).forEach((k) => {
      if (!bridgeKeySet.has(k)) bridgeExtraObj[k] = bridgeObj[k];
    });
  }
  const bridgeVideo = (() => {
    if (!bridgeObj) return "";
    if (
      Object.prototype.hasOwnProperty.call(bridgeObj, "video") &&
      bridgeObj.video == null
    ) {
      return "";
    }
    const v = bridgeObj.video;
    if (v != null && String(v).trim()) return String(v).trim();
    const p = bridgeObj.path;
    if (p != null && String(p).trim()) return String(p).trim();
    return "";
  })();
  const bridgeSubtitle = bridgeObj ? String(bridgeObj.subtitle || "").trim() : "";
  const bridgeText = bridgeObj ? String(bridgeObj.text || "").trim() : "";
  const bridgeUseVideoAudio = !(bridgeObj && bridgeObj.use_video_audio === false);
  const bridgeMixTts = !(bridgeObj && bridgeObj.mix_tts_with_video_audio === false);
  const bridgeMuteBgm = !(bridgeObj && bridgeObj.mute_bgm === false);
  const bridgeFitMode = bridgeObj ? String(bridgeObj.fit_mode || "cover").trim() : "cover";
  const bridgeMotion = bridgeObj
    ? String(bridgeObj.motion || bridgeObj.image_motion || "static").trim()
    : "static";
  const bridgeMixTtsGain =
    bridgeObj && bridgeObj.mix_tts_gain_db != null
      ? bridgeObj.mix_tts_gain_db
      : bridgeObj && bridgeObj.bridge_tts_gain_db != null
      ? bridgeObj.bridge_tts_gain_db
      : "";
  const bridgeMixVideoGain =
    bridgeObj && bridgeObj.mix_video_gain_db != null
      ? bridgeObj.mix_video_gain_db
      : bridgeObj && bridgeObj.bridge_video_gain_db != null
      ? bridgeObj.bridge_video_gain_db
      : "";
  const mkBridgeMod = (id, title) => {
    const md = document.createElement("details");
    md.id = id;
    md.className = "scene-bgm-mod scene-bridge-mod";
    const sm = document.createElement("summary");
    sm.textContent = title;
    md.appendChild(sm);
    return md;
  };
  const bridgeMediaMod = mkBridgeMod("scene-bridge-mod-media", "① 素材与文案");
  const bridgePathLbl = document.createElement("label");
  bridgePathLbl.className = "scene-bgm-path-lbl";
  const bridgePathText = document.createElement("span");
  bridgePathText.className = "hw-lbl";
  bridgePathText.innerHTML =
    "素材根路径 + <code>video</code>/<code>path</code>（<strong>目录…</strong>项目内；<strong>浏览…</strong>系统选视频）";
  bridgePathLbl.appendChild(bridgePathText);
  const bridgePathRow = document.createElement("div");
  bridgePathRow.className =
    "hw-media-path-row hw-media-path-row--with-base scene-bridge-path-row";
  const bridgeBaseHost = document.createElement("div");
  bridgeBaseHost.className = "hw-mat-base-host";
  const bridgeBaseInline = document.createElement("div");
  bridgeBaseInline.className = "hw-mat-base-inline";
  const bridgeMatBase = document.createElement("input");
  bridgeMatBase.type = "text";
  bridgeMatBase.className = "scene-bridge-mat-base";
  bridgeMatBase.placeholder = "素材根，如 material/项目";
  bridgeMatBase.spellcheck = false;
  bridgeMatBase.autocomplete = "off";
  const bridgeBaseBrowse = document.createElement("button");
  bridgeBaseBrowse.type = "button";
  bridgeBaseBrowse.className = "btn-mini btn-mat-base-pick";
  bridgeBaseBrowse.title = "在项目内选择目录填入素材根";
  setButtonIconContent(bridgeBaseBrowse, UI_ICONS.folder, "目录…");
  bridgeBaseInline.appendChild(bridgeMatBase);
  bridgeBaseInline.appendChild(bridgeBaseBrowse);
  bridgeBaseHost.appendChild(bridgeBaseInline);
  const bridgeVideoInp = document.createElement("input");
  bridgeVideoInp.type = "text";
  bridgeVideoInp.className = "scene-bridge-video";
  bridgeVideoInp.placeholder = "文件名或子路径，如 scene_001/bridge.mp4";
  bridgeVideoInp.spellcheck = false;
  bridgeVideoInp.autocomplete = "off";
  applyStoredMaterialBaseIfEmpty(bridgeMatBase);
  if (bridgeVideo) {
    const getBridgeBase = () => trimMaterialSlashes(bridgeMatBase.value || "");
    const { base, rel } = splitMediaPathForForm(
      String(bridgeVideo).trim(),
      getBridgeBase
    );
    bridgeMatBase.value = base;
    bridgeVideoInp.value = rel;
  }
  wireSceneBgmMaterialBase(bridgeMatBase);
  const bridgeBrowseBtn = document.createElement("button");
  bridgeBrowseBtn.type = "button";
  bridgeBrowseBtn.className = "btn-mini";
  bridgeBrowseBtn.title = "系统文件选择视频（可看预览）";
  setButtonIconContent(bridgeBrowseBtn, UI_ICONS.folder, "浏览…");
  const bridgePicker = document.createElement("input");
  bridgePicker.type = "file";
  bridgePicker.className = "hw-media-file-input";
  bridgePicker.setAttribute("accept", "video/*,.mkv,.mov,.webm,.mp4,.m4v,.avi");
  bridgePicker.tabIndex = -1;
  bridgePathRow.appendChild(bridgeBaseHost);
  bridgePathRow.appendChild(bridgeVideoInp);
  bridgePathRow.appendChild(bridgeBrowseBtn);
  bridgePathRow.appendChild(bridgePicker);
  const bridgePathClear = document.createElement("button");
  bridgePathClear.type = "button";
  bridgePathClear.className = "btn-mini btn-path-row-clear";
  bridgePathClear.setAttribute("data-path-row-clear", "");
  bridgePathClear.title =
    "清除：不写过渡视频（video 存 null，不渲染 bridge 画面）";
  bridgePathClear.textContent = "清除";
  bridgePathRow.appendChild(bridgePathClear);
  if (
    bridgeObj &&
    Object.prototype.hasOwnProperty.call(bridgeObj, "video") &&
    bridgeObj.video == null
  ) {
    pathRowSetExplicitOff(bridgePathRow, true);
  }
  bridgePathLbl.appendChild(bridgePathRow);
  const bridgePathSub = document.createElement("span");
  bridgePathSub.className = "hw-lbl-sub scene-bgm-path-sub";
  bridgePathSub.innerHTML =
    "保存时将「素材根」与右侧拼接写入 <code>bridge_after.video</code>；右侧也可填相对项目根完整路径。优先写 <code>video</code>（兼容旧键 <code>path</code>）。";
  bridgePathLbl.appendChild(bridgePathSub);
  bridgeMediaMod.appendChild(bridgePathLbl);
  bridgeBaseBrowse.addEventListener("click", () =>
    openWorkspacePathBrowser({
      baseEl: bridgeMatBase,
      relEl: null,
      startPath: bridgeMatBase.value,
    })
  );
  wireMediaPathPickerElements(
    bridgeVideoInp,
    bridgeBrowseBtn,
    bridgePicker,
    () => trimMaterialSlashes(bridgeMatBase.value || ""),
    FSA_VIDEO_TYPES
  );
  const bridgeSubLbl = document.createElement("label");
  bridgeSubLbl.className = "hw-fld";
  bridgeSubLbl.innerHTML =
    '<span class="hw-lbl">过渡字幕 <code>subtitle</code>（优先于 text）</span>';
  const bridgeSubTa = document.createElement("textarea");
  bridgeSubTa.className = "scene-bridge-subtitle";
  bridgeSubTa.rows = 3;
  bridgeSubTa.spellcheck = false;
  bridgeSubTa.placeholder = "可空；填了会在过渡段烧录整段字幕";
  bridgeSubTa.value = bridgeSubtitle;
  bridgeSubLbl.appendChild(bridgeSubTa);
  bridgeMediaMod.appendChild(bridgeSubLbl);
  const bridgeTextLbl = document.createElement("label");
  bridgeTextLbl.className = "hw-fld";
  bridgeTextLbl.innerHTML =
    '<span class="hw-lbl">过渡口播文案 <code>text</code>（无 subtitle 时可用）</span>';
  const bridgeTextTa = document.createElement("textarea");
  bridgeTextTa.className = "scene-bridge-text";
  bridgeTextTa.rows = 3;
  bridgeTextTa.spellcheck = false;
  bridgeTextTa.placeholder = "可空；pipeline_06 可据此生成 bridge TTS";
  bridgeTextTa.value = bridgeText;
  bridgeTextLbl.appendChild(bridgeTextTa);
  bridgeMediaMod.appendChild(bridgeTextLbl);
  det.appendChild(bridgeMediaMod);
  const bridgeVisualMod = mkBridgeMod("scene-bridge-mod-visual", "② 时长与画面");
  const bridgeVisualRow1 = document.createElement("div");
  bridgeVisualRow1.className = "hw-fld-row";
  const mkBridgeNum = (cls, labelHtml, ph, value, step = "any", min = null) => {
    const lb = document.createElement("label");
    lb.className = "hw-fld hw-fld--half";
    const sp = document.createElement("span");
    sp.className = "hw-lbl";
    sp.innerHTML = labelHtml;
    lb.appendChild(sp);
    const inp = document.createElement("input");
    inp.type = "number";
    inp.className = cls;
    inp.step = step;
    if (min != null) inp.min = String(min);
    inp.placeholder = ph;
    if (value != null && value !== "") inp.value = String(value);
    lb.appendChild(inp);
    return { lb, inp };
  };
  const fStart = mkBridgeNum(
    "scene-bridge-source-start",
    "起始偏移（秒）<code>source_start_sec</code>",
    "默认 0",
    bridgeObj ? bridgeObj.source_start_sec : "",
    "any",
    0
  );
  const fMax = mkBridgeNum(
    "scene-bridge-max-duration",
    "最大时长（秒）<code>max_duration_sec</code>",
    "不写则用素材时长",
    bridgeObj ? bridgeObj.max_duration_sec : "",
    "any",
    0
  );
  bridgeVisualRow1.appendChild(fStart.lb);
  bridgeVisualRow1.appendChild(fMax.lb);
  bridgeVisualMod.appendChild(bridgeVisualRow1);
  const bridgeVisualRow2 = document.createElement("div");
  bridgeVisualRow2.className = "hw-fld-row";
  const fitLbl = document.createElement("label");
  fitLbl.className = "hw-fld hw-fld--half";
  fitLbl.innerHTML =
    '<span class="hw-lbl">画面适配 <code>fit_mode</code></span>';
  const fitSel = document.createElement("select");
  fitSel.className = "scene-bridge-fit-mode";
  [
    ["cover", "cover（默认，裁切铺满）"],
    ["contain", "contain（完整可见，可能留黑边）"],
    ["stretch", "stretch（拉伸铺满）"],
    ["fill", "fill（拉伸铺满）"],
  ].forEach(([v, t]) => {
    const op = document.createElement("option");
    op.value = v;
    op.textContent = t;
    fitSel.appendChild(op);
  });
  fitSel.value = ["cover", "contain", "stretch", "fill"].includes(bridgeFitMode)
    ? bridgeFitMode
    : "cover";
  fitLbl.appendChild(fitSel);
  bridgeVisualRow2.appendChild(fitLbl);
  const motionLbl = document.createElement("label");
  motionLbl.className = "hw-fld hw-fld--half";
  motionLbl.innerHTML =
    '<span class="hw-lbl">动效 <code>motion</code></span>';
  const motionSel = document.createElement("select");
  motionSel.className = "scene-bridge-motion";
  [
    ["static", "static（默认，静态）"],
    ["pan", "pan（平移）"],
    ["none", "none（无动效）"],
    ["still", "still（无动效）"],
  ].forEach(([v, t]) => {
    const op = document.createElement("option");
    op.value = v;
    op.textContent = t;
    motionSel.appendChild(op);
  });
  motionSel.value = ["static", "pan", "none", "still"].includes(bridgeMotion)
    ? bridgeMotion
    : "static";
  motionLbl.appendChild(motionSel);
  bridgeVisualRow2.appendChild(motionLbl);
  bridgeVisualMod.appendChild(bridgeVisualRow2);
  const bridgeVisualRow3 = document.createElement("div");
  bridgeVisualRow3.className = "hw-fld-row";
  const fFade = mkBridgeNum(
    "scene-bridge-fade-seconds",
    "淡入淡出（秒）<code>fade_seconds</code>",
    "默认不淡化",
    bridgeObj ? bridgeObj.fade_seconds : "",
    "any",
    0
  );
  const fScale = mkBridgeNum(
    "scene-bridge-foreground-scale",
    "前景缩放 <code>foreground_scale</code>",
    "默认 1",
    bridgeObj ? bridgeObj.foreground_scale : "",
    "any",
    0
  );
  bridgeVisualRow3.appendChild(fFade.lb);
  bridgeVisualRow3.appendChild(fScale.lb);
  bridgeVisualMod.appendChild(bridgeVisualRow3);
  const bridgePauseRow = document.createElement("div");
  bridgePauseRow.className = "hw-fld-row";
  const fBefore = mkBridgeNum(
    "scene-bridge-pause-before",
    "前停顿（秒）<code>pause_before_sec</code>",
    "覆盖本镜 gap_after_sec",
    bridgeObj ? bridgeObj.pause_before_sec : "",
    "any",
    0
  );
  const fAfter = mkBridgeNum(
    "scene-bridge-pause-after",
    "后停顿（秒）<code>pause_after_sec</code>",
    "过渡后黑场+静音",
    bridgeObj ? bridgeObj.pause_after_sec : "",
    "any",
    0
  );
  bridgePauseRow.appendChild(fBefore.lb);
  bridgePauseRow.appendChild(fAfter.lb);
  bridgeVisualMod.appendChild(bridgePauseRow);
  det.appendChild(bridgeVisualMod);
  const bridgeAudioMod = mkBridgeMod("scene-bridge-mod-audio", "③ 音轨与混音");
  const cbUseVideoAudioLbl = document.createElement("label");
  cbUseVideoAudioLbl.className = "hw-fld hw-inline";
  cbUseVideoAudioLbl.innerHTML =
    '<input type="checkbox" class="scene-bridge-use-video-audio" /> 使用素材原声 <code>use_video_audio</code>（默认开）';
  cbUseVideoAudioLbl.querySelector("input").checked = bridgeUseVideoAudio;
  bridgeAudioMod.appendChild(cbUseVideoAudioLbl);
  const cbMixLbl = document.createElement("label");
  cbMixLbl.className = "hw-fld hw-inline";
  cbMixLbl.innerHTML =
    '<input type="checkbox" class="scene-bridge-mix-tts" /> 复刻口播与素材原声同播 <code>mix_tts_with_video_audio</code>（默认开）';
  cbMixLbl.querySelector("input").checked = bridgeMixTts;
  bridgeAudioMod.appendChild(cbMixLbl);
  const mixGainRow = document.createElement("div");
  mixGainRow.className = "hw-fld-row";
  const fMixTts = mkBridgeNum(
    "scene-bridge-mix-tts-gain",
    "口播增益（dB）<code>mix_tts_gain_db</code>",
    "默认 +9",
    bridgeMixTtsGain,
    "any",
    null
  );
  const fMixVideo = mkBridgeNum(
    "scene-bridge-mix-video-gain",
    "素材增益（dB）<code>mix_video_gain_db</code>",
    "默认 -3",
    bridgeMixVideoGain,
    "any",
    null
  );
  mixGainRow.appendChild(fMixTts.lb);
  mixGainRow.appendChild(fMixVideo.lb);
  bridgeAudioMod.appendChild(mixGainRow);
  const cbMuteLbl = document.createElement("label");
  cbMuteLbl.className = "hw-fld hw-inline";
  cbMuteLbl.innerHTML =
    '<input type="checkbox" class="scene-bridge-mute-bgm" /> 过渡段静音全局 BGM <code>mute_bgm</code>（默认开）';
  cbMuteLbl.querySelector("input").checked = bridgeMuteBgm;
  bridgeAudioMod.appendChild(cbMuteLbl);
  det.appendChild(bridgeAudioMod);
  const bridgeExtraMod = mkBridgeMod("scene-bridge-mod-extra", "④ 其他字段 JSON");
  const extraHint = document.createElement("p");
  extraHint.className = "hint scene-bgm-xf-hint";
  extraHint.innerHTML =
    "少见键可写这里（如 <code>bridge_tts_gain_db</code>、实验字段等）；表单同名字段优先。";
  bridgeExtraMod.appendChild(extraHint);
  const taBr = document.createElement("textarea");
  taBr.className = "scene-bridge-extra-json";
  taBr.placeholder = "{}";
  taBr.value = Object.keys(bridgeExtraObj).length
    ? JSON.stringify(bridgeExtraObj, null, 2)
    : "{}";
  bridgeExtraMod.appendChild(taBr);
  det.appendChild(bridgeExtraMod);
  [bridgeMediaMod, bridgeVisualMod, bridgeAudioMod, bridgeExtraMod].forEach(
    (md) => {
      if (md && md.id) {
        bindScenePanelOpenPersistence(
          md,
          currentPath,
          i,
          "bridge_after::" + md.id,
          false
        );
      }
    }
  );
  wireOpenDetailsLinks(det);
  row.appendChild(head);
  row.appendChild(textWrap);
  row.appendChild(buildSceneWavespeedGptImage2EditPanel(sc, i));
  row.appendChild(row3);
  row.appendChild(detBgm);
  row.appendChild(det);
  let hwEditCapturedSel = null;
  let hwEditSelLocked = false;
  bHw.addEventListener("mousedown", (ev) => {
    ev.preventDefault();
    if (hwEditSelLocked) return;
    hwEditCapturedSel = {
      start: ta.selectionStart,
      end: ta.selectionEnd,
    };
  });
  bHw.addEventListener(
    "touchstart",
    (ev) => {
      ev.preventDefault();
      hwEditSelLocked = true;
      hwEditCapturedSel = {
        start: ta.selectionStart,
        end: ta.selectionEnd,
      };
    },
    { passive: false }
  );
  bHw.addEventListener("click", () => {
    const cap = hwEditCapturedSel;
    hwEditCapturedSel = null;
    hwEditSelLocked = false;
    openHotwordEditorFromRow(i, row, cap);
  });
  const markSceneTextPointerDown = () => {
    hwSceneTextPointerDown = true;
  };
  ta.addEventListener("mousedown", markSceneTextPointerDown);
  ta.addEventListener("touchstart", markSceneTextPointerDown, { passive: true });
  const onSelTryOpenKey = () => scheduleMaybeOpenHotwordFromSelection(i, row);
  ta.addEventListener("keyup", onSelTryOpenKey);
  return row;
}

function attachSceneRowTextareaAutoGrow(row) {
  if (!row) return;
  const ta = row.querySelector("textarea.scene-text");
  const taBrExtra = row.querySelector("textarea.scene-bridge-extra-json");
  const taBrSubtitle = row.querySelector("textarea.scene-bridge-subtitle");
  const taBrText = row.querySelector("textarea.scene-bridge-text");
  const det = row.querySelector("details.scene-bridge");
  const detMmx = row.querySelector("details.scene-minimax-gen");
  if (ta) {
    wireTextareaAutoGrow(ta, {
      minHeightPx: 96,
      maxHeightPx: Math.max(520, Math.floor(window.innerHeight * 0.72)),
      onAfterLayout: () => syncSceneTextHotwordHighlight(ta),
    });
    requestAnimationFrame(() => syncSceneTextHotwordHighlight(ta));
    ta.addEventListener("input", scheduleUpdateTemplateStrippedTextStats);
  }
  [taBrExtra, taBrSubtitle, taBrText].forEach((taBr) => {
    if (!taBr) return;
    wireTextareaAutoGrow(taBr, {
      minHeightPx: 120,
      maxHeightPx: Math.max(400, Math.floor(window.innerHeight * 0.55)),
      rootDetails: det || undefined,
    });
  });
  row.querySelectorAll("textarea.scene-minimax-prompt").forEach((el) => {
    wireTextareaAutoGrow(el, {
      minHeightPx: 72,
      maxHeightPx: Math.max(320, Math.floor(window.innerHeight * 0.42)),
      rootDetails: detMmx || undefined,
    });
  });
}

function renderSingleSceneEditor() {
  const panel = $("sceneEditor");
  if (!panel) return;
  if (!cfg || !Array.isArray(cfg.scenes) || cfg.scenes.length === 0) {
    panel.innerHTML =
      '<p class="hint">该模版暂无 <code>scenes</code> 或为空。</p>';
    updateRenderSceneHint();
    fillSceneTitleFormFromCfg();
    fillHooksDefaultsFormFromCfg();
    fillBackgroundFormFromCfg();
    updateTemplateStrippedTextStats();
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
  fillSceneTitleFormFromCfg();
  fillHooksDefaultsFormFromCfg();
  fillBackgroundFormFromCfg();
  updateTemplateStrippedTextStats();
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
  tryApplyRememberedTemplateSelection();
}

function getRememberedTemplatePath() {
  try {
    return localStorage.getItem(CS_LAST_TEMPLATE_PATH_KEY) || "";
  } catch (e) {
    return "";
  }
}

function rememberTemplatePath(path) {
  try {
    localStorage.setItem(CS_LAST_TEMPLATE_PATH_KEY, String(path || ""));
  } catch (e) {
    /* ignore */
  }
}

function clearRememberedTemplatePath() {
  try {
    localStorage.removeItem(CS_LAST_TEMPLATE_PATH_KEY);
  } catch (e) {
    /* ignore */
  }
}

function sceneIdxStorageKey(templatePath) {
  const p = String(templatePath || "").trim();
  return p ? CS_LAST_SCENE_INDEX_PREFIX + p : "";
}

function getRememberedSceneIdx(templatePath) {
  const key = sceneIdxStorageKey(templatePath);
  if (!key) return null;
  try {
    const raw = localStorage.getItem(key);
    if (raw == null || raw === "") return null;
    const n = parseInt(raw, 10);
    return Number.isNaN(n) ? null : n;
  } catch (e) {
    return null;
  }
}

function rememberSceneIdx(templatePath, idx) {
  const key = sceneIdxStorageKey(templatePath);
  if (!key) return;
  const n = Math.max(0, Math.floor(Number(idx) || 0));
  try {
    localStorage.setItem(key, String(n));
  } catch (e) {
    /* ignore */
  }
}

function scenePanelOpenStorageKey(templatePath, sceneIdx, panelId) {
  const p = String(templatePath || "").trim();
  const pid = String(panelId || "").trim();
  const sid = Math.max(0, Math.floor(Number(sceneIdx) || 0));
  if (!p || !pid) return "";
  return `${CS_SCENE_PANEL_OPEN_PREFIX}${p}::${sid}::${pid}`;
}

function getRememberedScenePanelOpen(templatePath, sceneIdx, panelId) {
  const key = scenePanelOpenStorageKey(templatePath, sceneIdx, panelId);
  if (!key) return null;
  try {
    const raw = localStorage.getItem(key);
    if (raw === "1") return true;
    if (raw === "0") return false;
  } catch (e) {
    /* ignore */
  }
  return null;
}

function rememberScenePanelOpen(templatePath, sceneIdx, panelId, isOpen) {
  const key = scenePanelOpenStorageKey(templatePath, sceneIdx, panelId);
  if (!key) return;
  try {
    localStorage.setItem(key, isOpen ? "1" : "0");
  } catch (e) {
    /* ignore */
  }
}

function bindScenePanelOpenPersistence(
  detailsEl,
  templatePath,
  sceneIdx,
  panelId,
  fallbackOpen
) {
  if (!detailsEl || detailsEl.tagName !== "DETAILS") return;
  const tpl = String(templatePath || "").trim();
  const remembered = getRememberedScenePanelOpen(tpl, sceneIdx, panelId);
  detailsEl.open = remembered == null ? !!fallbackOpen : remembered;
  detailsEl.addEventListener("toggle", () => {
    rememberScenePanelOpen(tpl, sceneIdx, panelId, !!detailsEl.open);
  });
}

/**
 * 把上次成功加载的模板设为下拉默认项。
 * @returns {boolean} 是否命中并选中了记忆模板
 */
function tryApplyRememberedTemplateSelection() {
  const sel = $("tplSelect");
  if (!sel || !sel.options || sel.options.length === 0) return false;
  const remembered = getRememberedTemplatePath().trim();
  if (!remembered) return false;
  const hit = Array.from(sel.options).some((o) => o.value === remembered);
  if (!hit) {
    clearRememberedTemplatePath();
    return false;
  }
  sel.value = remembered;
  return true;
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
  wsLcBatchCachedPlan = null;
  wsLcBatchCachedPlanPath = "";
  let raw = data.config;
  if (raw == null || typeof raw !== "object" || Array.isArray(raw)) {
    raw = {};
  }
  cfg = raw;
  if (!Array.isArray(cfg.scenes)) cfg.scenes = [];
  const rememberedIdx = getRememberedSceneIdx(currentPath);
  selectedSceneIdx =
    rememberedIdx == null
      ? 0
      : Math.max(0, Math.min(rememberedIdx, Math.max(0, cfg.scenes.length - 1)));
  syncRootTemplateFlagsFromCfg();
  syncCanvasFromCfg();
  syncMinimaxVoiceSelectForCurrentTemplate();
  syncMinimaxTtsExtrasFromCfg();
  syncRenderContinueByToggle();
  populateSceneSelect();
  renderSingleSceneEditor();
  await syncPreviewFromCfg();
  rememberTemplatePath(currentPath);
  rememberSceneIdx(currentPath, selectedSceneIdx);
  updateTemplateStrippedTextStats();
  wsLcBatchRefreshUi();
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
  collectRootTemplateFlagsIntoCfg();
  collectCanvasIntoCfg();
  collectMinimaxTtsExtrasIntoCfg();
  collectHooksDefaultsIntoCfg();
  collectCurrentSceneFromEditor();
  collectBackgroundIntoCfg();
  if (
    cfg &&
    Array.isArray(cfg.scenes) &&
    selectedSceneIdx >= 0 &&
    selectedSceneIdx < cfg.scenes.length
  ) {
    const sc = cfg.scenes[selectedSceneIdx];
    if (sc && typeof sc === "object") {
      const t = sc.text != null ? String(sc.text) : "";
      reorderSceneHotwordsByBodyText(sc, t);
    }
  }
  if (applyRc) syncRenderContinueByToggle();
  await api("/api/config", {
    method: "PUT",
    body: JSON.stringify({ path: currentPath, config: cfg }),
  });
  populateSceneSelect();
  await syncPreviewFromCfg();
  updateTemplateStrippedTextStats();
  if (!silent) {
    alert("已保存：" + currentPath);
  }
}

/** 主界面「应用分镜并编辑」写入磁盘前的确认文案（含 gap、bridge 等分镜字段） */
const CONFIRM_SYNC_SCENE_TEMPLATE =
  "确定将当前分镜的编辑同步到模版文件吗？\n\n" +
  "保存时会把左侧与口播编辑区的当前内容写入磁盘；下列项在 JSON5 里若已存在，会被本次界面上的值整段覆盖（以你当前编辑结果为准）：\n\n" +
  "· 口播正文：本分镜叙述文案，对应 scenes[n].text。\n" +
  "· 与下一分镜间隔：本镜结束到下一镜开始的静音/间隔秒数，对应 gap_after_sec。\n" +
  "· 本分镜 BGM：本镜 bed 等 BGM 段配置，对应 bgm_segment。\n" +
  "· 衔接片 bridge_after：本镜后的过渡/垫片等，对应 bridge_after。\n" +
  "· 分镜标题：片头叠字等 scene_title 相关项，对应 scene_title。\n" +
  "· 热词与钩子：本分镜 hotwords、hooks 及口播里的 <hook> 标记等，与表单一致的数据会写入并覆盖原字段。\n\n" +
  "若你还在「配置模版」「背景」等卡片里改过根级选项，本次也会随整份模版一并保存，磁盘上对应键同样会被覆盖为重载后的内存内容。\n\n" +
  "另：整文件按标准 JSON 重写，不保留原 JSON5 里的注释与多余空白；重要说明请用 Git 或母版副本留存。";

async function save() {
  try {
    if (!(await showSiteConfirm(CONFIRM_SYNC_SCENE_TEMPLATE, { title: "同步分镜到模版" }))) {
      return;
    }
    await persistTemplate({ silent: false });
  } catch (e) {
    alert(e.message || e);
  }
}

function init() {
  initThemeToggle();
  applyConfigStudioButtonIcons();
  applyConfigStudioHeadingIcons();
  wireCardPanelCollapses();
  wireAudioRailHorizontalCollapses();
  wireAudioLibraryBrowser();
  wireSystemFontsBrowser();
  wireWaveSpeedInfModeTabs();
  wireWaveSpeedInfPickers();
  wsInfRestoreState();
  wireWaveSpeedInfiniteTalkSubmit();
  wireWaveSpeedLongcatBatch();
  wireStaticDetailsOpenPersistence();
  wireOpenDetailsLinks();
  wirePathRowClearAndExplicitOff();
  installDevAutoReload();
  wireGlobalHotwordPointerUpForSelection();
  void wsLcBatchRestoreJobIfAny();
  void restoreInfiniteTalkRenderSessionIfAny();
  const voiceSel = $("cfgMinimaxVoiceSelect");
  if (voiceSel) {
    voiceSel.addEventListener("change", () => {
      setStoredMinimaxVoiceForTemplate(currentPath, voiceSel.value);
    });
  }
  Promise.all([
    refreshMinimaxVoiceOptions().catch(() => {}),
    refreshTemplates(),
  ])
    .then(() => {
      if (tryApplyRememberedTemplateSelection()) {
        return loadTemplate();
      }
    })
    .catch((e) => alert("加载模版列表失败: " + (e.message || e)));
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
  const sceneTitleEn = $("sceneTitleEnabled");
  if (sceneTitleEn) {
    sceneTitleEn.addEventListener("change", () => syncSceneTitleTextareaDisabled());
  }
  
  const btnSaveHooksDefaults = $("btnSaveHooksDefaults");
  if (btnSaveHooksDefaults) {
    btnSaveHooksDefaults.addEventListener("click", () => {
      try {
        collectHooksDefaultsIntoCfg();
        persistTemplate({ silent: true }).then(() => {
          // 可以添加保存成功的提示
        }).catch((e) => {
          alert(e.message || e);
        });
      } catch (e) {
        alert(e.message || e);
      }
    });
  }
  const btnSaveHotwordsDefaults = $("btnSaveHotwordsDefaults");
  if (btnSaveHotwordsDefaults) {
    btnSaveHotwordsDefaults.addEventListener("click", () => {
      try {
        collectHotwordsDefaultsIntoCfg();
        persistTemplate({ silent: true }).catch((e) => {
          alert(e.message || e);
        });
      } catch (e) {
        alert(e.message || e);
      }
    });
  }
  initSoloSceneRenderToggleFromStorage();
  initRenderThroughCurrentSceneToggleFromStorage();

  // 视频背景配置事件监听
  const btnBackgroundMediaBaseBrowse = $("btnBackgroundMediaBaseBrowse");
  const backgroundMediaBase = $("backgroundMediaBase");
  if (btnBackgroundMediaBaseBrowse && backgroundMediaBase) {
    btnBackgroundMediaBaseBrowse.addEventListener("click", () =>
      openWorkspacePathBrowser({ 
        baseEl: backgroundMediaBase, 
        relEl: null, 
        startPath: backgroundMediaBase.value 
      })
    );
    
    // 同步素材根到localStorage
    const saveMaterialBase = () => {
      try {
        localStorage.setItem(CS_MATERIAL_BASE_KEY, String(backgroundMediaBase.value).trim());
      } catch (e) {
        /* ignore */
      }
    };
    backgroundMediaBase.addEventListener("change", saveMaterialBase);
    backgroundMediaBase.addEventListener("blur", saveMaterialBase);
    
    // 应用存储的素材根
    applyStoredMaterialBaseIfEmpty(backgroundMediaBase);
  }
  
  const btnSaveBackground = $("btnSaveBackground");
  if (btnSaveBackground) {
    btnSaveBackground.addEventListener("click", () => {
      try {
        collectBackgroundIntoCfg();
        persistTemplate({ silent: true }).then(() => {
          // 可以添加保存成功的提示
        }).catch((e) => {
          alert(e.message || e);
        });
      } catch (e) {
        alert(e.message || e);
      }
    });
  }
  
  const btnBrowseBackgroundMedia = $("btnBrowseBackgroundMedia");
  const backgroundMediaPicker = $("backgroundMediaPicker");
  if (btnBrowseBackgroundMedia && backgroundMediaPicker) {
    btnBrowseBackgroundMedia.addEventListener("click", (ev) => {
      ev.preventDefault();
      const bgMediaInp = $("backgroundMedia");
      if (!bgMediaInp) {
        backgroundMediaPicker.value = "";
        backgroundMediaPicker.click();
        return;
      }
      void studioOpenFilePickerWithStartIn(
        bgMediaInp,
        backgroundMediaPicker,
        getBackgroundMediaBaseFromUi,
        FSA_MEDIA_TYPES
      );
    });
    backgroundMediaPicker.addEventListener("change", (e) => {
      const mediaInput = $("backgroundMedia");
      if (mediaInput && e.target.files.length > 0) {
        const file = e.target.files[0];
        mediaInput.value = file.name;
        const co = $("backgroundColorOnly");
        if (co) co.checked = false;
        syncBackgroundColorOnlyRowState();
      }
    });
  }
  const backgroundColorOnly = $("backgroundColorOnly");
  const backgroundMedia = $("backgroundMedia");
  if (backgroundColorOnly) {
    backgroundColorOnly.addEventListener("change", () => {
      if (backgroundColorOnly.checked) {
        const b = $("backgroundMediaBase");
        const m = $("backgroundMedia");
        const s = $("backgroundMediaPlaybackSpeed");
        const fitM = $("backgroundFitMode");
        const ox = $("backgroundCropOffsetX");
        const oy = $("backgroundCropOffsetY");
        if (b) b.value = "";
        if (m) m.value = "";
        if (s) s.value = "";
        if (fitM) fitM.value = "cover";
        if (ox) ox.value = "";
        if (oy) oy.value = "";
      }
      syncBackgroundColorOnlyRowState();
    });
  }
  const uncheckBgColorOnlyIfHasJoinedPath = () => {
    const co = $("backgroundColorOnly");
    if (!co || !co.checked) return;
    const joined = materialJoin(
      getBackgroundMediaBaseFromUi(),
      backgroundMedia && backgroundMedia.value != null
        ? String(backgroundMedia.value).trim()
        : ""
    );
    if (joined) {
      co.checked = false;
      syncBackgroundColorOnlyRowState();
    }
  };
  if (backgroundMedia) {
    backgroundMedia.addEventListener("input", uncheckBgColorOnlyIfHasJoinedPath);
    backgroundMedia.addEventListener("change", uncheckBgColorOnlyIfHasJoinedPath);
  }
  if (backgroundMediaBase) {
    backgroundMediaBase.addEventListener("input", uncheckBgColorOnlyIfHasJoinedPath);
    backgroundMediaBase.addEventListener("change", uncheckBgColorOnlyIfHasJoinedPath);
  }
  const sceneSel = $("sceneSelect");
  if (sceneSel) {
    sceneSel.addEventListener("change", () => {
      void (async () => {
        try {
          collectCurrentSceneFromEditor();
        } catch (e) {
          alert(e.message || e);
          return;
        }
        selectedSceneIdx = parseInt(sceneSel.value, 10);
        if (Number.isNaN(selectedSceneIdx)) selectedSceneIdx = 0;
        rememberSceneIdx(currentPath, selectedSceneIdx);
        syncRenderContinueByToggle();
        renderSingleSceneEditor();
        if (currentPath) {
          try {
            await persistTemplate({ silent: true });
          } catch (e) {
            alert(e.message || e);
          }
          // 保存后强制重取计划并刷新本镜切片起点预览，确保与最新口播/声音同步
          refreshSelectedSceneSliceStrip({ force: true });
        }
      })();
    });
  }
  const soloSceneRenderToggle = $("soloSceneRenderToggle");
  if (soloSceneRenderToggle) {
    soloSceneRenderToggle.addEventListener("change", () => {
      void (async () => {
        try {
          collectCurrentSceneFromEditor();
        } catch (e) {
          alert(e.message || e);
          return;
        }
        try {
          localStorage.setItem(
            CS_SOLO_SCENE_RENDER_TOGGLE_KEY,
            soloSceneRenderToggle.checked ? "1" : "0"
          );
        } catch (_) {}
        syncRenderContinueByToggle();
        renderSingleSceneEditor();
        if (currentPath) {
          try {
            await persistTemplate({ silent: true });
          } catch (e) {
            alert(e.message || e);
          }
        }
      })();
    });
  }
  const renderThroughCurrentSceneToggle = $("renderThroughCurrentSceneToggle");
  if (renderThroughCurrentSceneToggle) {
    renderThroughCurrentSceneToggle.addEventListener("change", () => {
      void (async () => {
        try {
          collectCurrentSceneFromEditor();
        } catch (e) {
          alert(e.message || e);
          return;
        }
        try {
          localStorage.setItem(
            CS_RENDER_THROUGH_CURRENT_SCENE_KEY,
            renderThroughCurrentSceneToggle.checked ? "1" : "0"
          );
        } catch (_) {}
        syncRenderContinueByToggle();
        renderSingleSceneEditor();
        if (currentPath) {
          try {
            await persistTemplate({ silent: true });
          } catch (e) {
            alert(e.message || e);
          }
        }
      })();
    });
  }
  const hwDlg = $("hwDlg");
  if (hwDlg) {
    hwDlg.addEventListener("close", () => {
      const sceneIdx = hwEditSceneIdx;
      const jRoll = hwPendingProvisionalIdx;
      if (jRoll >= 0 && cfg && sceneIdx >= 0) {
        const sc = cfg.scenes[sceneIdx];
        if (sc && Array.isArray(sc.hotwords) && jRoll < sc.hotwords.length) {
          sc.hotwords.splice(jRoll, 1);
          if (sc.hotwords.length === 0) {
            delete sc.hotwords;
          }
        }
        renderSingleSceneEditor();
      }
      const panel = $("sceneEditor");
      const taScene = panel && panel.querySelector("textarea.scene-text");
      collapseSceneTextCaretEnd(taScene);
      hwPendingProvisionalIdx = -1;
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
      void setPlayerSrc(p ? p.value : "", true);
    });
  }
  const btnR = $("btnRenderTemplate");
  if (btnR) btnR.addEventListener("click", () => runRenderTemplate());
  const btnStripR = $("btnStripContinueRenderFull");
  if (btnStripR) {
    btnStripR.addEventListener("click", () =>
      runStudioConcatFullVideo().catch((e) => alert(e.message || e))
    );
  }
  const btnCancelR = $("btnRenderCancel");
  if (btnCancelR) {
    btnCancelR.addEventListener("click", () =>
      requestCancelRender().catch((e) => alert(e.message || e))
    );
  }
  installWorkspaceBrowseDialog();
  wireMaterialBasePickButtons();
  wireHotwordMediaFilePicker();
  wireHotwordSfxFilePicker();
  wireHotwordsDefaultsSfxFilePicker();
  wireHookSfxFilePickers();
  wireHotwordMediaPlaybackSpeedUi();
  wireHookMediaFilePickers();
  wireHookPlaybackSpeedUi();
  wireHwKindRadios();
  wireMediaGroupAdd();
  wireMaterialBaseField();
  wireSfxBaseField();
  wireHotwordsDefaultsSfxBaseField();
  wireHookMaterialBaseFields();
  wireHookSfxBaseFields();
  wireHotwordSfxFieldsetVisibility();
  const hiC = $("hookInsertCancel");
  const hiS = $("hookInsertSave");
  const hiD = $("hookInsertDlg");
  if (hiC && hiD) hiC.addEventListener("click", () => hiD.close());
  if (hiD) {
    hiD.addEventListener("close", () => {
      const ta = hookInsertTa;
      hookInsertTa = null;
      hookInsertSceneIdx = -1;
      hookInsertSavedStart = 0;
      hookInsertSavedEnd = 0;
      collapseSceneTextCaretEnd(ta);
    });
  }
  if (hiS) {
    hiS.addEventListener("click", () =>
      commitHookInsert().catch((e) => alert(e.message || e))
    );
  }
  bindHookLrPresetGrid("hookInsert");
  bindHookLrPresetGrid("hookMgr");
  bindHookLrCopyDemoButtons();
  syncHookLrLayoutFormUI("hookInsert");
  syncHookLrLayoutFormUI("hookMgr");
  document.querySelectorAll('input[name="hookInsertKind"]').forEach((inp) => {
    inp.addEventListener("change", () => {
      syncHookInsertKindUI();
      applyHookInsertValidation(null);
    });
  });
  const hiInner = $("hookInsertInnerName");
  if (hiInner) {
    hiInner.addEventListener("input", () => applyHookInsertValidation(null));
  }
  const hiOv = $("hookInsertOverlayText");
  if (hiOv) {
    hiOv.addEventListener("input", () => applyHookInsertValidation(null));
  }
  document.querySelectorAll('input[name="hookMgrKind"]').forEach((inp) => {
    inp.addEventListener("change", () => syncHookMgrKindUI());
  });
  const hmOv = $("hookMgrOverlayText");
  if (hmOv) {
    hmOv.addEventListener("input", () => {
      delete hmOv.dataset.hookTextFollowsInner;
    });
  }
  const hmInnerName = $("hookMgrInnerName");
  if (hmInnerName) {
    hmInnerName.addEventListener("input", () => applyHookMgrValidation(null));
  }
  const hmPipCb = $("hookMgrNarrationPip");
  if (hmPipCb) {
    hmPipCb.addEventListener("change", () => {
      syncHookMgrNarrationPipOptsVisibility();
    });
  }
  const hiPipCb = $("hookInsertNarrationPip");
  if (hiPipCb) {
    hiPipCb.addEventListener("change", () => {
      syncHookInsertNarrationPipOptsVisibility();
    });
  }
  document.querySelectorAll('input[name="hookMgrMsMode"]').forEach((inp) => {
    inp.addEventListener("change", () => syncHookMgrMsModeUI());
  });
  document.querySelectorAll('input[name="hookInsertMsMode"]').forEach((inp) => {
    inp.addEventListener("change", () => syncHookInsertMsModeUI());
  });
  const hiFill = $("hookInsert_media_fill_canvas");
  if (hiFill) {
    hiFill.addEventListener("change", () =>
      refreshHookInsertMediaFillCanvasVisibility()
    );
  }
  const hmFill = $("hookMgr_media_fill_canvas");
  if (hmFill) {
    hmFill.addEventListener("change", () =>
      refreshHookMgrMediaFillCanvasVisibility()
    );
  }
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
  updateRenderSceneHint();
}

init();











