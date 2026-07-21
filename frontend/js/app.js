"use strict";

const $ = (id) => document.getElementById(id);
const qs = (el, sel) => el.querySelector(sel);
const qsa = (el, sel) => [...el.querySelectorAll(sel)];

function setStatus(el, msg, cls = "") { el.textContent = msg; el.className = "status" + (cls ? " " + cls : ""); }

function wireDropzone(zone, input, onFiles) {
  zone.addEventListener("click", () => input.click());
  input.addEventListener("change", () => { if (input.files.length) onFiles([...input.files]); });
  ["dragover", "dragenter"].forEach((e) => zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((e) => zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.remove("drag"); }));
  zone.addEventListener("drop", (ev) => {
    const fs = [...ev.dataTransfer.files].filter((f) => f.type.startsWith("image/"));
    if (fs.length) onFiles(fs);
  });
}

async function apiProcess(params, files) {
  const fd = new FormData();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") fd.append(k, v); });
  files.forEach((f) => fd.append("files", f));
  const res = await fetch("/api/process-images", { method: "POST", body: fd });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "변환 실패");
  return data;
}

// 결과 셀 렌더 (grid 에 append/replace). opts.showMain 이면 대표 라디오 표시.
function renderCells(grid, items, bgMode, opts = {}) {
  items.forEach((item) => {
    let cell = grid.querySelector(`[data-slot="${item.slot}"]`);
    if (!cell) { cell = document.createElement("div"); cell.dataset.slot = item.slot; grid.appendChild(cell); }
    cell.className = "cell " + bgMode;
    const warn = item.warnings && item.warnings.length
      ? `<span class="warn-badge" title="${item.warnings.join(" / ").replace(/"/g, "&quot;")}">!</span>` : "";
    const mainR = opts.showMain
      ? `<label><input type="radio" name="mainslot" value="${item.slot}" ${item.slot === opts.mainSlot ? "checked" : ""}/>대표</label>` : "";
    cell.innerHTML = `${warn}<img class="thumb" src="${item.preview}" alt="${item.filename}"/><div class="cap"><span>${item.filename}</span>${mainR}</div>`;
    const r = cell.querySelector('input[name="mainslot"]');
    if (r && opts.onMain) r.addEventListener("change", () => opts.onMain(item.slot));
  });
}

function wireBgToggle(scope, onChange) {
  qsa(scope, ".bgtoggle .chip").forEach((chip) => chip.addEventListener("click", () => {
    qsa(scope, ".bgtoggle .chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    onChange(chip.dataset.bg);
  }));
}
function applyBg(grid, bg) { qsa(grid, ".cell").forEach((c) => { c.classList.remove("checker", "light", "dark"); c.classList.add(bg); }); }

// --- 라이트/다크 테마 토글 (초기값은 head 인라인 스크립트가 설정) ------------
(function () {
  const root = document.documentElement;
  const btn = document.getElementById("themeToggle");
  if (!btn) return;
  btn.addEventListener("click", () => {
    const dark = root.getAttribute("data-theme") === "dark";
    if (dark) { root.removeAttribute("data-theme"); localStorage.setItem("theme", "light"); }
    else { root.setAttribute("data-theme", "dark"); localStorage.setItem("theme", "dark"); }
  });
})();

// --- 사이드바 라우팅 ---------------------------------------------------------
qsa(document, ".nav-item").forEach((btn) => btn.addEventListener("click", () => {
  qsa(document, ".nav-item").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  qsa(document, ".view").forEach((v) => v.classList.add("hidden"));
  $("view-" + btn.dataset.view).classList.remove("hidden");
  window.scrollTo(0, 0);
}));

// ============================================================================
// CREATE — 스케치로 세트 만들기 (위저드)
// ============================================================================
const CS = { sketchFile: null, pack: null, jobId: "", bgMode: "checker", mainSlot: 0, doneSlots: new Set(), theme: "basic", persona: "", style: "", props: [] };
const createPlatform = () => document.querySelector('input[name="platform"]:checked').value;

wireDropzone($("sketchZone"), $("sketchInput"), (files) => {
  CS.sketchFile = files[0];
  const img = $("sketchPreview"); img.src = URL.createObjectURL(files[0]); img.hidden = false;
  $("sketchHint").hidden = true; $("analyzeBtn").disabled = false;
});

$("analyzeBtn").addEventListener("click", async () => {
  if (!CS.sketchFile) return;
  $("analyzeBtn").disabled = true;
  setStatus($("analyzeStatus"), "AI가 스케치를 분석 중… (무료 티어, 최대 30초)");
  try {
    const fd = new FormData(); fd.append("file", CS.sketchFile); fd.append("platform", createPlatform());
    const res = await fetch("/api/analyze-sketch", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "분석 실패");
    CS.pack = data; renderStep2(data);
    setStatus($("analyzeStatus"), "완료! 아래에서 상황을 정하세요.", "ok");
    $("c-step2").classList.remove("hidden"); $("c-step2").scrollIntoView({ behavior: "smooth" });
  } catch (e) { setStatus($("analyzeStatus"), "⚠️ " + e.message, "err"); }
  finally { $("analyzeBtn").disabled = false; }
});

function renderStep2(pack) {
  const sheet = $("specSheet"); sheet.innerHTML = "";
  Object.entries(pack.spec_sheet).forEach(([k, v]) => {
    const s = document.createElement("span"); s.innerHTML = `${k}: <b>${v}</b>`; sheet.appendChild(s);
  });
  $("charJson").value = JSON.stringify(pack.character, null, 2);
  $("refPromptText").textContent = pack.reference_prompt || "";
  $("sitNeed").textContent = pack.count;
  loadSituations();  // 현재 대/중테마로 상황 채움 (기본 basic·전체)
  renderPrompts(pack.prompts);
}
function updateSitCount() { $("sitCount").textContent = $("situations").value.split("\n").filter((l) => l.trim()).length; }
$("situations").addEventListener("input", updateSitCount);

// 대테마 + 중테마(페르소나) 드롭다운 → 상황 자동 채움. 다시 섞기로 다른 조합.
async function loadSituations() {
  if (!CS.pack) return;
  const btn = $("reshuffleBtn"); btn.disabled = true;
  try {
    const url = `/api/situations?theme=${encodeURIComponent(CS.theme)}&count=${CS.pack.count}&persona=${encodeURIComponent(CS.persona || "")}`;
    const data = await (await fetch(url)).json();
    $("situations").value = (data.situations || []).join("\n");
    updateSitCount();
  } catch { /* 실패 시 기존 텍스트 유지 */ }
  finally { btn.disabled = false; }
}
async function onMajorChange() {
  CS.theme = $("majorTheme").value; CS.persona = "";
  const sub = $("subTheme");
  sub.innerHTML = '<option value="">전체</option>';
  try {
    const { personas } = await (await fetch(`/api/personas?theme=${encodeURIComponent(CS.theme)}`)).json();
    personas.forEach((p) => { const o = document.createElement("option"); o.value = p; o.textContent = p; sub.appendChild(o); });
    sub.disabled = !personas.length;
  } catch { sub.disabled = true; }
  await loadSituations();
}
(async () => {
  try {
    const themes = await (await fetch("/api/themes")).json();
    const maj = $("majorTheme");
    Object.entries(themes).forEach(([k, label]) => { const o = document.createElement("option"); o.value = k; o.textContent = label; maj.appendChild(o); });
    maj.value = "basic"; CS.theme = "basic";
    maj.addEventListener("change", onMajorChange);
    $("subTheme").addEventListener("change", () => { CS.persona = $("subTheme").value; loadSituations(); });
    await onMajorChange();  // 중테마 채우기 (pack 없으면 상황 채움은 스킵)
  } catch { /* 로드 실패해도 상황 직접 입력 가능 */ }
})();
$("reshuffleBtn").addEventListener("click", loadSituations);

// 화풍(아트 스타일) 프리셋 드롭다운 — 바꾸면 프롬프트·삼면도 재생성
(async () => {
  try {
    const styles = await (await fetch("/api/styles")).json();
    const sel = $("styleSelect");
    Object.entries(styles).forEach(([k, label]) => { const o = document.createElement("option"); o.value = k; o.textContent = label; sel.appendChild(o); });
    sel.addEventListener("change", () => { CS.style = sel.value; if (CS.pack) $("buildPromptsBtn").click(); });
  } catch { /* 화풍 로드 실패해도 상황 입력은 가능 */ }
})();

// 의상/소품 칩 (복수 선택) — 바꾸면 프롬프트·삼면도 재생성
qsa($("propChips"), "button").forEach((b) => b.addEventListener("click", () => {
  b.classList.toggle("active");
  CS.props = qsa($("propChips"), "button.active").map((x) => x.dataset.en);
  if (CS.pack) $("buildPromptsBtn").click();
}));

// 가이드 탭: 예상 수익 시뮬레이터
(function () {
  const p = $("calcPrice"), q = $("calcQty"), f = $("calcFee"), out = $("calcNet");
  if (!p || !out) return;
  const calc = () => {
    const net = Math.max(0, (+p.value || 0) * (+q.value || 0) * (1 - (+f.value || 0) / 100));
    out.textContent = Math.round(net).toLocaleString("ko-KR") + "원";
  };
  [p, q, f].forEach((el) => el.addEventListener("input", calc));
  calc();
})();

$("buildPromptsBtn").addEventListener("click", async () => {
  let character;
  try { character = JSON.parse($("charJson").value); }
  catch { setStatus($("analyzeStatus"), "⚠️ 캐릭터 JSON 형식이 올바르지 않습니다.", "err"); return; }
  const situations = $("situations").value.split("\n").map((s) => s.trim()).filter(Boolean);
  if (!situations.length) { setStatus($("analyzeStatus"), "⚠️ 상황을 한 줄 이상 입력하세요.", "err"); return; }
  const btn = $("buildPromptsBtn"); btn.disabled = true; btn.textContent = "만드는 중…";
  try {
    const res = await fetch("/api/prompts", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ platform: CS.pack.platform, character, situations, style: CS.style || "", props: CS.props }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "생성 실패");
    CS.pack = data; renderPrompts(data.prompts);
    $("refPromptText").textContent = data.reference_prompt || "";  // 캐릭터 수정 시 삼면도도 갱신
  } catch (e) { setStatus($("analyzeStatus"), "⚠️ " + e.message, "err"); }
  finally { btn.disabled = false; btn.textContent = "이 상황들로 프롬프트 만들기"; }
});

function renderPrompts(prompts) {
  $("promptActions").hidden = !prompts.length;
  $("toStep3Btn").hidden = !prompts.length;
  const list = $("promptList"); list.innerHTML = "";
  prompts.forEach((p) => {
    const li = document.createElement("li");
    li.innerHTML = `<div class="p-head"><span class="idx">${String(p.id).padStart(2, "0")}</span>` +
      `<span class="label">${p.expression}</span><span class="msg">${p.message ? "「" + p.message + "」" : ""}</span>` +
      `<button class="btn copy">복사</button></div><div class="p-text"></div>`;
    li.querySelector(".p-text").textContent = p.prompt_text;
    li.querySelector(".p-head").addEventListener("click", (ev) => { if (!ev.target.classList.contains("copy")) li.classList.toggle("open"); });
    li.querySelector(".copy").addEventListener("click", async () => {
      await navigator.clipboard.writeText(p.prompt_text);
      const b = li.querySelector(".copy"); b.textContent = "복사됨!"; setTimeout(() => (b.textContent = "복사"), 1200);
    });
    list.appendChild(li);
  });
}
function promptsText() {
  return CS.pack.prompts.map((p) => `### ${String(p.id).padStart(2, "0")} ${p.expression}${p.message ? " 「" + p.message + "」" : ""}\n${p.prompt_text}`).join("\n\n");
}
$("copyRefBtn").addEventListener("click", async () => {
  if (!CS.pack) return;
  await navigator.clipboard.writeText(CS.pack.reference_prompt || "");
  $("copyRefBtn").textContent = "✅ 복사됨! 무료 웹에 붙여넣어 삼면도부터";
  setTimeout(() => ($("copyRefBtn").textContent = "📋 삼면도 프롬프트 복사"), 1800);
});

$("copyAllBtn").addEventListener("click", async () => {
  await navigator.clipboard.writeText(promptsText());
  $("copyAllBtn").textContent = "✅ 복사됨!"; setTimeout(() => ($("copyAllBtn").textContent = "📋 전체 복사"), 1400);
});
$("downloadTxtBtn").addEventListener("click", () => {
  const b = new Blob([promptsText()], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = CS.pack.platform + "_prompts.txt"; a.click();
});

$("toStep3Btn").addEventListener("click", () => {
  $("cGenNeed").textContent = CS.pack.count; $("cDoneNeed").textContent = CS.pack.count;
  $("c-step3").classList.remove("hidden"); $("c-step3").scrollIntoView({ behavior: "smooth" });
});
$("cOutline").addEventListener("input", () => ($("cOutlineVal").textContent = $("cOutline").value));
qsa(document, 'input[name="cmode"]').forEach((r) => r.addEventListener("change", () => {
  const sheet = document.querySelector('input[name="cmode"]:checked').value === "sheet";
  qs($("c-step3"), ".sheet-only").hidden = !sheet;
  $("genZoneText").textContent = sheet ? "그리드 시트 이미지를 끌어놓거나 클릭" : "생성한 이미지들을 끌어놓거나 클릭";
}));

let cPending = [];
wireDropzone($("genZone"), $("genInput"), (files) => {
  cPending = files; $("genZoneText").textContent = `${files.length}개 선택됨`; $("processBtn").disabled = false;
});
$("processBtn").addEventListener("click", async () => {
  if (!cPending.length) return;
  $("processBtn").disabled = true; setStatus($("processStatus"), "규격에 맞게 변환 중…");
  const mode = document.querySelector('input[name="cmode"]:checked').value;
  const params = { platform: CS.pack.platform, mode, remove_bg: $("cRemoveBg").value, outline_px: $("cOutline").value };
  if (CS.jobId) params.job_id = CS.jobId;
  if (mode === "sheet") { params.rows = $("cRows").value || 0; params.cols = $("cCols").value || 0; }
  else { const base = CS.doneSlots.size; params.slots = JSON.stringify(cPending.map((_, i) => base + i)); }
  try {
    const data = await apiProcess(params, cPending);
    CS.jobId = data.job_id;
    data.items.forEach((it) => CS.doneSlots.add(it.slot));
    const showMain = "main" in CS.pack.spec_sheet;
    renderCells($("reviewGrid"), data.items, CS.bgMode, { showMain, mainSlot: CS.mainSlot, onMain: (s) => (CS.mainSlot = s) });
    if (showMain) $("mainHint").hidden = false;
    $("cDoneCount").textContent = data.count_done; $("cGenCount").textContent = data.count_done;
    setStatus($("processStatus"), `✅ ${data.items.length}개 변환 완료`, "ok");
    cPending = []; $("genZoneText").textContent = "생성한 이미지들을 끌어놓거나 클릭";
    $("c-step4").classList.remove("hidden"); $("c-step4").scrollIntoView({ behavior: "smooth" });
  } catch (e) { setStatus($("processStatus"), "⚠️ " + e.message, "err"); }
  finally { $("processBtn").disabled = false; }
});
wireBgToggle($("view-create"), (bg) => { CS.bgMode = bg; applyBg($("reviewGrid"), bg); });
$("downloadZipBtn").addEventListener("click", () => {
  if (!CS.jobId) return;
  let url = `/api/download-zip?job_id=${encodeURIComponent(CS.jobId)}`;
  if ("main" in CS.pack.spec_sheet) url += `&main_slot=${CS.mainSlot}`;
  window.location.href = url;
});
$("addMoreBtn").addEventListener("click", () => $("c-step3").scrollIntoView({ behavior: "smooth" }));

// ============================================================================
// TOOLS — 시트분리 / 배경제거 / 흰테두리 / 규격변환 (공용 러너)
// ============================================================================
qsa(document, ".tool").forEach(setupTool);

// 흰 테두리 클라이언트 미리보기: 흰 실루엣을 반경만큼 링/충전 스탬프 후 원본을 위에 얹음
function canvasOutline(img, px) {
  const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height, pad = px + 6;
  const sil = document.createElement("canvas"); sil.width = w; sil.height = h;
  const sc = sil.getContext("2d"); sc.drawImage(img, 0, 0);
  sc.globalCompositeOperation = "source-in"; sc.fillStyle = "#fff"; sc.fillRect(0, 0, w, h);
  const cv = document.createElement("canvas"); cv.width = w + 2 * pad; cv.height = h + 2 * pad;
  const ctx = cv.getContext("2d");
  for (let r = 1; r <= px; r++)
    for (let a = 0; a < 360; a += 12) ctx.drawImage(sil, pad + Math.cos(a * Math.PI / 180) * r, pad + Math.sin(a * Math.PI / 180) * r);
  ctx.drawImage(img, pad, pad);
  return cv;
}

// 미리보기 공용 헬퍼
let SPECS_P = null;
const getSpecs = () => SPECS_P || (SPECS_P = fetch("/api/specs").then((r) => r.json()));
const loadImage = (url) => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });

function alphaBBox(img) {  // 콘텐츠(알파) 경계 — 축소 스캔
  const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height, s = Math.min(1, 240 / Math.max(w, h));
  const sw = Math.max(1, Math.round(w * s)), sh = Math.max(1, Math.round(h * s));
  const cv = document.createElement("canvas"); cv.width = sw; cv.height = sh;
  const ctx = cv.getContext("2d", { willReadFrequently: true }); ctx.drawImage(img, 0, 0, sw, sh);
  const d = ctx.getImageData(0, 0, sw, sh).data;
  let x0 = sw, y0 = sh, x1 = -1, y1 = -1;
  for (let y = 0; y < sh; y++) for (let x = 0; x < sw; x++) if (d[(y * sw + x) * 4 + 3] > 8) {
    if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  return x1 < 0 ? { x: 0, y: 0, w, h } : { x: x0 / s, y: y0 / s, w: (x1 - x0 + 1) / s, h: (y1 - y0 + 1) / s };
}

function canvasResize(img, W, H, margin, px) {  // 트림 → contain-리사이즈 → 중앙 패딩 (+선택적 테두리)
  const bb = alphaBBox(img), scale = Math.min(W * margin / bb.w, H * margin / bb.h);
  const nw = Math.max(1, Math.round(bb.w * scale)), nh = Math.max(1, Math.round(bb.h * scale));
  const cv = document.createElement("canvas"); cv.width = W; cv.height = H;
  cv.getContext("2d").drawImage(img, bb.x, bb.y, bb.w, bb.h, (W - nw) / 2, (H - nh) / 2, nw, nh);
  return px > 0 ? canvasOutline(cv, px) : cv;
}

function setupTool(section) {
  const el = (sel) => qs(section, sel);
  const st = { files: [], jobId: "", bg: "checker", live: 0 };
  const MAX = 32;
  const drop = el(".tool-drop"), input = el(".tool-input"), dropText = el(".tool-drop-text");
  const upCount = el(".up-count"), reorder = el(".tool-reorder"), livePane = el(".tool-live");
  const runBtn = el(".tool-run"), status = el(".tool-status");
  const review = el(".review"), grid = el(".tool-grid"), doneEl = el(".tool-done"), dlBtn = el(".tool-download");
  const outline = el(".opt-outline"), outlineVal = el(".opt-outline-val");
  const defaultDrop = dropText.textContent;
  const previewType = section.dataset.preview;  // outline | resize | cut | bg
  let dragFrom = -1, previewTimer = null;

  const selectedFile = () => st.files[Math.min(st.live, st.files.length - 1)];

  async function updatePreview() {
    if (!livePane || !st.files.length) return;
    if (previewType === "outline" || previewType === "resize") {
      const img = await loadImage(URL.createObjectURL(selectedFile()));
      let cv;
      if (previewType === "outline") cv = canvasOutline(img, outline ? +outline.value : 0);
      else {
        const spec = (await getSpecs())[el(".opt-platform").value];
        cv = canvasResize(img, spec.w, spec.h, 0.92, outline ? +outline.value : 0);
      }
      livePane.innerHTML = ""; livePane.appendChild(cv);
    } else {
      serverPreview(selectedFile());  // cut / bg — 서버 알고리즘 재사용(선택 1장)
    }
  }

  function serverPreview(file) {  // 디바운스 후 선택 1장만 서버 처리해 미리보기
    clearTimeout(previewTimer);
    livePane.innerHTML = '<p class="hint">미리보기 생성 중…</p>';
    previewTimer = setTimeout(async () => {
      const platSel = el(".opt-platform"), rbSel = el(".opt-removebg"), mode = section.dataset.mode || "individual";
      const params = {
        platform: platSel ? platSel.value : (section.dataset.platform || "original"), mode,
        remove_bg: rbSel ? rbSel.value : (section.dataset.removebg || "auto"), outline_px: outline ? outline.value : 0,
      };
      if (mode === "sheet") { const r = el(".opt-rows"), c = el(".opt-cols"); params.rows = (r && r.value) || 0; params.cols = (c && c.value) || 0; }
      else params.slots = "[0]";
      try {
        const data = await apiProcess(params, [file]);
        livePane.innerHTML = "";
        data.items.forEach((it) => { const im = new Image(); im.src = it.preview; im.className = "pv"; livePane.appendChild(im); });
        const warns = data.items[0] && data.items[0].warnings;
        if (warns && warns.length) { const p = document.createElement("p"); p.className = "hint"; p.textContent = "⚠️ " + warns.join(" / "); livePane.appendChild(p); }
        if (mode === "sheet") { const p = document.createElement("p"); p.className = "hint"; p.textContent = `${data.items.length}개 컷 감지`; livePane.appendChild(p); }
      } catch (e) { livePane.innerHTML = `<p class="hint">미리보기 실패: ${e.message}</p>`; }
    }, 280);
  }

  function renderReorder() {
    if (!reorder) return;
    reorder.innerHTML = "";
    st.files.forEach((f, i) => {
      const d = document.createElement("div"); d.className = "rthumb"; d.draggable = true;
      d.innerHTML = `<img src="${URL.createObjectURL(f)}" alt=""/><span class="rn">${i + 1}</span>`;
      d.addEventListener("click", () => { st.live = i; updatePreview(); });
      d.addEventListener("dragstart", () => { dragFrom = i; d.classList.add("drag"); });
      d.addEventListener("dragend", () => { dragFrom = -1; qsa(reorder, ".rthumb").forEach((x) => x.classList.remove("drag", "over")); });
      d.addEventListener("dragover", (e) => { e.preventDefault(); d.classList.add("over"); });
      d.addEventListener("dragleave", () => d.classList.remove("over"));
      d.addEventListener("drop", (e) => {
        e.preventDefault();
        if (dragFrom >= 0 && dragFrom !== i) {
          const [m] = st.files.splice(dragFrom, 1); st.files.splice(i, 0, m);
          if (st.live === dragFrom) st.live = i;
          renderReorder(); updatePreview();
        }
      });
      reorder.appendChild(d);
    });
  }

  function setFiles(files) {
    if (files.length > MAX) setStatus(status, `최대 ${MAX}장까지입니다. 앞 ${MAX}장만 사용합니다.`, "err");
    st.files = files.slice(0, MAX); st.live = 0;
    if (upCount) upCount.textContent = st.files.length;
    runBtn.disabled = !st.files.length;
    dropText.textContent = st.files.length ? `${st.files.length}장 선택됨 — 다시 올리면 교체` : defaultDrop;
    renderReorder(); updatePreview();
  }

  if (outline && outlineVal) outline.addEventListener("input", () => { outlineVal.textContent = outline.value; updatePreview(); });
  [el(".opt-platform"), el(".opt-removebg"), el(".opt-rows"), el(".opt-cols")].forEach((c) => c && c.addEventListener("change", updatePreview));
  wireDropzone(drop, input, (files) => setFiles([...files]));

  runBtn.addEventListener("click", async () => {
    if (!st.files.length) return;
    runBtn.disabled = true; setStatus(status, "처리 중…");
    const platSel = el(".opt-platform"), rbSel = el(".opt-removebg");
    const mode = section.dataset.mode || "individual";
    const params = {
      platform: platSel ? platSel.value : (section.dataset.platform || "original"),
      mode,
      remove_bg: rbSel ? rbSel.value : (section.dataset.removebg || "auto"),
      outline_px: outline ? outline.value : 0,
    };
    if (mode === "sheet") { const r = el(".opt-rows"), c = el(".opt-cols"); params.rows = (r && r.value) || 0; params.cols = (c && c.value) || 0; }
    else params.slots = JSON.stringify(st.files.map((_, i) => i));  // 순서변경 반영, 매번 새 job
    try {
      grid.innerHTML = "";
      const data = await apiProcess(params, st.files);
      st.jobId = data.job_id;
      renderCells(grid, data.items, st.bg, {});
      doneEl.textContent = grid.querySelectorAll(".cell").length;
      setStatus(status, `✅ ${data.items.length}개 완료`, "ok");
      review.classList.remove("hidden"); review.scrollIntoView({ behavior: "smooth" });
    } catch (e) { setStatus(status, "⚠️ " + e.message, "err"); }
    finally { runBtn.disabled = false; }
  });

  wireBgToggle(review, (b) => { st.bg = b; applyBg(grid, b); });  // 결과 그리드 배경(.review 안 토글만)
  // 미리보기 배경(체커/라이트/다크) — .live-bg 토글만
  qsa(section, ".live-bg .chip").forEach((chip) => chip.addEventListener("click", () => {
    qsa(section, ".live-bg .chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    livePane.classList.remove("live-checker", "live-light", "live-dark");
    livePane.classList.add("live-" + chip.dataset.bg);
  }));
  dlBtn.addEventListener("click", () => { if (st.jobId) window.location.href = `/api/download-zip?job_id=${encodeURIComponent(st.jobId)}`; });
}

// ============================================================================
// CHECKER — 검수 · 미리보기 (브라우저에서 검증, 서버 무관 · 이미지를 수정하지 않음)
// ============================================================================
(function setupChecker() {
  let specs = null, items = [], bg = "checker", current = [];
  const grid = $("chkGrid"), summary = $("chkSummary"), bar = $("chkBar"), preview = $("chkPreview"), platSel = $("chkPlatform");

  const ensureSpecs = async () => specs || (specs = await (await fetch("/api/specs")).json());
  const loadImg = (url) => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });

  function hasAlpha(img) {  // 투명 픽셀 존재 여부 (속도 위해 200px로 축소 후 알파 스캔)
    const w = Math.min(img.naturalWidth, 200) || 1, h = Math.min(img.naturalHeight, 200) || 1;
    const cv = document.createElement("canvas"); cv.width = w; cv.height = h;
    const ctx = cv.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, w, h);
    const d = ctx.getImageData(0, 0, w, h).data;
    for (let i = 3; i < d.length; i += 4) if (d[i] < 250) return true;
    return false;
  }

  async function inspect(files) {
    const spec = (await ensureSpecs())[platSel.value];
    const out = [];
    for (const f of files) {
      const url = URL.createObjectURL(f), img = await loadImg(url), issues = [];
      if (img.naturalWidth !== spec.w || img.naturalHeight !== spec.h)
        issues.push(`크기 ${img.naturalWidth}×${img.naturalHeight} → 필요 ${spec.w}×${spec.h}`);
      if (!hasAlpha(img)) issues.push("투명 배경 아님");
      if (spec.max_bytes && f.size > spec.max_bytes) issues.push(`용량 ${Math.round(f.size / 1024)}KB → ≤${spec.max_bytes / 1024 | 0}KB`);
      out.push({ name: f.name, url, issues });
    }
    return { spec, out };
  }

  function render(spec) {
    grid.innerHTML = "";
    items.forEach((it) => {
      const ok = !it.issues.length;
      const cell = document.createElement("div");
      cell.className = "cell " + bg + (ok ? " pass" : " fail");
      cell.innerHTML = `<span class="chk-badge">${ok ? "✓" : "!"}</span>` +
        `<img class="thumb" src="${it.url}" alt=""/>` +
        `<div class="cap${ok ? "" : " fail-cap"}" title="${it.issues.join(" / ").replace(/"/g, "&quot;")}">${ok ? it.name : it.issues[0]}</div>`;
      cell.addEventListener("click", () => { $("chkPreviewImg").src = it.url; preview.hidden = false; });
      grid.appendChild(cell);
    });
    const pass = items.filter((i) => !i.issues.length).length, fail = items.length - pass, need = spec.count;
    const countCls = items.length === need ? "good" : "bad";
    summary.hidden = false; bar.hidden = !items.length;  // preview(폰)는 항상 표시
    summary.innerHTML =
      `<span>업로드 <b>${items.length}</b>장</span>` +
      `<span class="${countCls}">필요 ${need}개 ${items.length === need ? "✓" : items.length < need ? "· " + (need - items.length) + "개 부족" : "· " + (items.length - need) + "개 초과"}</span>` +
      `<span class="good">통과 ${pass}</span>` + (fail ? `<span class="bad">문제 ${fail}</span>` : "");
  }

  async function run(files) { const { spec, out } = await inspect(files); items = out; render(spec); }

  wireDropzone($("chkZone"), $("chkInput"), async (files) => {
    current = files; $("chkText").textContent = `${files.length}개 검사 중…`;
    await run(files); $("chkText").textContent = `${files.length}개 검사됨 — 다시 올리면 교체`;
  });
  platSel.addEventListener("change", () => { if (current.length) run(current); });
  $("chkReset").addEventListener("click", () => {
    items = []; current = []; grid.innerHTML = ""; summary.hidden = bar.hidden = true;
    $("chkPreviewImg").removeAttribute("src");  // 폰은 유지하고 스티커만 비움
    $("chkText").textContent = "검사할 이모티콘 PNG를 끌어놓거나 클릭 (여러 장)";
  });
  wireBgToggle($("view-check"), (b) => { bg = b; applyBg(grid, b); });
})();
