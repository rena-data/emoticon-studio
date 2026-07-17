"use strict";

const $ = (id) => document.getElementById(id);
const state = {
  sketchFile: null,
  pack: null,      // {platform, count, character, spec_sheet, prompts}
  jobId: "",
  bgMode: "checker",
  mainSlot: 0,
  doneSlots: new Set(),
};

function platform() {
  return document.querySelector('input[name="platform"]:checked').value;
}
function setStatus(el, msg, cls = "") {
  el.textContent = msg;
  el.className = "status" + (cls ? " " + cls : "");
}

// --- dropzone helper ---------------------------------------------------------
function wireDropzone(zone, input, onFiles) {
  zone.addEventListener("click", () => input.click());
  input.addEventListener("change", () => { if (input.files.length) onFiles([...input.files]); });
  ["dragover", "dragenter"].forEach((e) =>
    zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((e) =>
    zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.remove("drag"); }));
  zone.addEventListener("drop", (ev) => {
    const fs = [...ev.dataTransfer.files].filter((f) => f.type.startsWith("image/"));
    if (fs.length) onFiles(fs);
  });
}

// --- STEP 1: sketch upload + analyze ----------------------------------------
wireDropzone($("sketchZone"), $("sketchInput"), (files) => {
  state.sketchFile = files[0];
  const img = $("sketchPreview");
  img.src = URL.createObjectURL(files[0]);
  img.hidden = false;
  $("sketchHint").hidden = true;
  $("analyzeBtn").disabled = false;
});

$("analyzeBtn").addEventListener("click", async () => {
  if (!state.sketchFile) return;
  const btn = $("analyzeBtn");
  btn.disabled = true;
  setStatus($("analyzeStatus"), "AI가 스케치를 분석하고 프롬프트를 만드는 중… (무료 티어, 최대 30초)");
  try {
    const fd = new FormData();
    fd.append("file", state.sketchFile);
    fd.append("platform", platform());
    const res = await fetch("/api/analyze-sketch", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "분석 실패");
    state.pack = data;
    renderStep2(data);
    setStatus($("analyzeStatus"), "완료! 아래에서 프롬프트를 확인하세요.", "ok");
    $("step2").classList.remove("hidden");
    $("step2").scrollIntoView({ behavior: "smooth" });
  } catch (e) {
    setStatus($("analyzeStatus"), "⚠️ " + e.message, "err");
  } finally {
    btn.disabled = false;
  }
});

// --- STEP 2: character + prompts --------------------------------------------
function renderStep2(pack) {
  const sheet = $("specSheet");
  sheet.innerHTML = "";
  for (const [k, v] of Object.entries(pack.spec_sheet)) {
    const s = document.createElement("span");
    s.innerHTML = `${k}: <b>${v}</b>`;
    sheet.appendChild(s);
  }
  $("charJson").value = JSON.stringify(pack.character, null, 2);
  renderPrompts(pack.prompts);
}

function renderPrompts(prompts) {
  const list = $("promptList");
  list.innerHTML = "";
  prompts.forEach((p) => {
    const li = document.createElement("li");
    li.innerHTML = `
      <div class="prompt-head">
        <span class="idx">${String(p.id).padStart(2, "0")}</span>
        <span class="label">${p.expression}</span>
        <span class="msg">${p.message ? "「" + p.message + "」" : ""}</span>
        <button class="btn copy">복사</button>
      </div>
      <div class="prompt-text"></div>`;
    li.querySelector(".prompt-text").textContent = p.prompt_text;
    li.querySelector(".prompt-head").addEventListener("click", (ev) => {
      if (ev.target.classList.contains("copy")) return;
      li.classList.toggle("open");
    });
    li.querySelector(".copy").addEventListener("click", async () => {
      await navigator.clipboard.writeText(p.prompt_text);
      const b = li.querySelector(".copy");
      b.textContent = "복사됨!"; setTimeout(() => (b.textContent = "복사"), 1200);
    });
    list.appendChild(li);
  });
}

function promptsText() {
  return state.pack.prompts.map((p) => `### ${String(p.id).padStart(2, "0")} ${p.expression}${p.message ? " 「" + p.message + "」" : ""}\n${p.prompt_text}`).join("\n\n");
}

$("copyAllBtn").addEventListener("click", async () => {
  await navigator.clipboard.writeText(promptsText());
  $("copyAllBtn").textContent = "✅ 전체 복사됨!";
  setTimeout(() => ($("copyAllBtn").textContent = "📋 전체 프롬프트 복사"), 1400);
});

$("downloadTxtBtn").addEventListener("click", () => {
  const blob = new Blob([promptsText()], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${state.pack.platform}_prompts.txt`;
  a.click();
});

$("rebuildBtn").addEventListener("click", async () => {
  let character;
  try { character = JSON.parse($("charJson").value); }
  catch { setStatus($("analyzeStatus"), "⚠️ 캐릭터 JSON 형식이 올바르지 않습니다.", "err"); return; }
  const res = await fetch("/api/prompts", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ platform: state.pack.platform, character }),
  });
  const data = await res.json();
  if (!res.ok) { setStatus($("analyzeStatus"), "⚠️ " + (data.detail || "재생성 실패"), "err"); return; }
  state.pack = data;
  renderPrompts(data.prompts);
  $("rebuildBtn").textContent = "✅ 다시 만들었어요!";
  setTimeout(() => ($("rebuildBtn").textContent = "✏️ 수정한 캐릭터로 프롬프트 다시 만들기"), 1400);
});

$("toStep3Btn").addEventListener("click", () => {
  $("needCount").textContent = state.pack.count;
  $("genNeed").textContent = state.pack.count;
  $("doneNeed").textContent = state.pack.count;
  $("step3").classList.remove("hidden");
  $("step3").scrollIntoView({ behavior: "smooth" });
});

// --- STEP 3: upload generated images / sheet ---------------------------------
$("outline").addEventListener("input", () => ($("outlineVal").textContent = $("outline").value));

document.querySelectorAll('input[name="mode"]').forEach((r) =>
  r.addEventListener("change", () => {
    const sheet = r.value === "sheet" && r.checked;
    document.querySelectorAll(".mode").forEach((m) => m.classList.toggle("active", m.contains(r) && r.checked));
    document.querySelector(".sheet-only").hidden = document.querySelector('input[name="mode"]:checked').value !== "sheet";
    $("modeHint").textContent = document.querySelector('input[name="mode"]:checked').value === "sheet"
      ? "여러 이모티콘이 한 장에 담긴 시트를 올리면 자동으로 각 컷을 분리합니다. (투명 배경 권장, 행·열을 비우면 자동 감지)"
      : "무료 웹에서 만든 이모티콘을 한 장씩 올리세요. 올린 순서대로 01, 02, … 번호가 매겨집니다.";
    $("genZoneText").textContent = document.querySelector('input[name="mode"]:checked').value === "sheet"
      ? "그리드 시트 이미지를 끌어놓거나 클릭해서 선택" : "생성한 이미지들을 끌어놓거나 클릭해서 선택 (여러 장 가능)";
  }));

let pendingFiles = [];
wireDropzone($("genZone"), $("genInput"), (files) => {
  pendingFiles = files;
  $("genZoneText").textContent = `${files.length}개 선택됨 — "규격에 맞게 변환"을 누르세요`;
  $("processBtn").disabled = false;
});

$("processBtn").addEventListener("click", async () => {
  if (!pendingFiles.length) return;
  const btn = $("processBtn");
  btn.disabled = true;
  setStatus($("processStatus"), "규격에 맞게 변환 중…");
  const mode = document.querySelector('input[name="mode"]:checked').value;
  const fd = new FormData();
  fd.append("platform", state.pack.platform);
  if (state.jobId) fd.append("job_id", state.jobId);
  fd.append("remove_bg", $("removeBg").value);
  fd.append("outline_px", $("outline").value);
  fd.append("mode", mode);
  pendingFiles.forEach((f) => fd.append("files", f));
  if (mode === "sheet") {
    fd.append("rows", $("rows").value || 0);
    fd.append("cols", $("cols").value || 0);
  } else {
    const base = state.doneSlots.size;
    const slots = pendingFiles.map((_, i) => base + i);
    fd.append("slots", JSON.stringify(slots));
  }
  try {
    const res = await fetch("/api/process-images", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "변환 실패");
    state.jobId = data.job_id;
    data.items.forEach(addCell);
    updateDone(data.count_done, data.count_needed);
    setStatus($("processStatus"), `✅ ${data.items.length}개 변환 완료`, "ok");
    pendingFiles = [];
    $("genZoneText").textContent = "생성한 이미지들을 끌어놓거나 클릭해서 선택";
    $("step4").classList.remove("hidden");
    $("step4").scrollIntoView({ behavior: "smooth" });
  } catch (e) {
    setStatus($("processStatus"), "⚠️ " + e.message, "err");
  } finally {
    btn.disabled = false;
  }
});

// --- STEP 4: review + download ----------------------------------------------
const needsMain = () => state.pack && state.pack.spec_sheet && "main" in state.pack.spec_sheet;

function addCell(item) {
  state.doneSlots.add(item.slot);
  const grid = $("reviewGrid");
  let cell = grid.querySelector(`[data-slot="${item.slot}"]`);
  if (!cell) {
    cell = document.createElement("div");
    cell.className = "cell " + state.bgMode;
    cell.dataset.slot = item.slot;
    grid.appendChild(cell);
  } else {
    cell.className = "cell " + state.bgMode;
  }
  const warn = item.warnings && item.warnings.length
    ? `<span class="warn-badge" title="${item.warnings.join("\n")}">!</span>` : "";
  const mainRadio = needsMain()
    ? `<label><input type="radio" name="mainslot" value="${item.slot}" ${item.slot === state.mainSlot ? "checked" : ""}/>대표</label>` : "";
  cell.innerHTML = `
    ${warn}
    <img class="thumb" src="${item.preview}" alt="${item.filename}" />
    <div class="cap"><span>${item.filename}</span>${mainRadio}</div>`;
  const radio = cell.querySelector('input[name="mainslot"]');
  if (radio) radio.addEventListener("change", () => (state.mainSlot = item.slot));
  if (needsMain()) $("mainHint").hidden = false;
}

function updateDone(done, need) {
  $("doneCount").textContent = done;
  $("genCount").textContent = done;
  $("doneNeed").textContent = need;
  $("genNeed").textContent = need;
}

document.querySelectorAll(".bgtoggle .chip").forEach((chip) =>
  chip.addEventListener("click", () => {
    document.querySelectorAll(".bgtoggle .chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    state.bgMode = chip.dataset.bg;
    document.querySelectorAll(".cell").forEach((c) => {
      c.classList.remove("checker", "light", "dark");
      c.classList.add(state.bgMode);
    });
  }));

$("downloadZipBtn").addEventListener("click", () => {
  if (!state.jobId) return;
  let url = `/api/download-zip?job_id=${encodeURIComponent(state.jobId)}`;
  if (needsMain()) url += `&main_slot=${state.mainSlot}`;
  window.location.href = url;
});

$("addMoreBtn").addEventListener("click", () => {
  $("step3").scrollIntoView({ behavior: "smooth" });
});
