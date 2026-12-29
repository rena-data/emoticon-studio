"use strict";

const $ = (id) => document.getElementById(id);
const qs = (el, sel) => el.querySelector(sel);
const qsa = (el, sel) => [...el.querySelectorAll(sel)];
const esc = (s) => { const d = document.createElement("div"); d.textContent = s == null ? "" : s; return d.innerHTML; };  // HTML 이스케이프

function setStatus(el, msg, cls = "") { el.textContent = msg; el.className = "status" + (cls ? " " + cls : ""); }

// 클립보드 복사 + 버튼 피드백(성공/실패 문구 → ms 후 원복). 전 뷰 공용.
async function copyToBtn(btn, text, { done = "복사됨!", back = "복사", ms = 1200 } = {}) {
  try { await navigator.clipboard.writeText(text); }
  catch { btn.textContent = "복사 실패"; return; }
  btn.textContent = done; setTimeout(() => (btn.textContent = back), ms);
}

// JSON POST → 파싱된 응답. !ok 면 detail(또는 errMsg)로 throw. 4개 뷰 공용.
async function postJSON(url, body, errMsg = "요청 실패") {
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || errMsg);
  return data;
}

// ZIP 다운로드로 이동(빈 jobId 무시). extra 는 "&main_slot=…" 같은 추가 쿼리.
const dlZip = (jobId, extra = "") => { if (jobId) window.location.href = `/api/download-zip?job_id=${encodeURIComponent(jobId)}${extra}`; };

function dataUrlToFile(dataUrl, name) {  // "data:image/png;base64,…" → File (CSP-safe, fetch 미사용)
  const comma = dataUrl.indexOf(","), meta = dataUrl.slice(0, comma), b64 = dataUrl.slice(comma + 1);
  const mime = (/:(.*?);/.exec(meta) || [])[1] || "image/png";
  const bin = atob(b64), arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  return new File([arr], name, { type: mime });
}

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
function showView(name) {  // nav-item 없는 뷰(약관 등)도 표시 가능
  const view = $("view-" + name);
  if (!view) return;
  qsa(document, ".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  qsa(document, ".view").forEach((v) => v.classList.add("hidden"));
  view.classList.remove("hidden");
  window.scrollTo(0, 0);
}
qsa(document, ".nav-item").forEach((btn) => btn.addEventListener("click", () => showView(btn.dataset.view)));
// 홈·푸터·템플릿 등에서 다른 화면으로 이동
// data-goto="create" | 선택적 data-scroll="anchorId" | 선택적 data-platform="kakao_static"(제작 플랫폼 미리 선택)
qsa(document, "[data-goto]").forEach((b) => b.addEventListener("click", () => {
  if (b.dataset.platform) {
    const r = document.querySelector(`input[name="platform"][value="${b.dataset.platform}"]`);
    if (r) { r.checked = true; r.dispatchEvent(new Event("change")); }
  }
  showView(b.dataset.goto);
  if (b.dataset.scroll) {
    const target = document.getElementById(b.dataset.scroll);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  }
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
    if (window.__recordWork) {
      window.__recordWork({
        mode: "prompt",
        platform: data.platform || createPlatform(),
        title: (data.character && (data.character.name || data.character.species)) ? `${data.character.name || data.character.species} 프롬프트 세트` : "스케치 분석 프롬프트 세트",
        summary: `${(data.prompts || []).length}개 프롬프트 · 스케치 자동 분석`,
        promptText: (data.reference_prompt ? `[삼면도 기준 프롬프트]\n${data.reference_prompt}\n\n` : "") + promptsText(),
        payload: {
          platform: data.platform || createPlatform(),
          character: data.character || {},
          situations: $("situations").value,
          style: CS.style || "",
          props: [...CS.props],
          pack: {
            platform: data.platform || createPlatform(),
            count: data.count,
            spec_sheet: data.spec_sheet || {},
            character: data.character || {},
            reference_prompt: data.reference_prompt || "",
            prompts: data.prompts || [],
          },
        },
      });
    }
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

// 화풍(이모티콘용 심플 프리셋) 카드 — 바꾸면 프롬프트·삼면도 재생성 (예술 화풍 제외)
(function () {
  const cards = $("createStyleCards");
  if (!cards) return;
  qsa(cards, ".style-card").forEach((c) => c.addEventListener("click", () => {
    qsa(cards, ".style-card").forEach((x) => x.classList.remove("active"));
    c.classList.add("active");
    CS.style = c.dataset.style;
    if (CS.pack) $("buildPromptsBtn").click();
  }));
})();

// 의상/소품 칩 (복수 선택) — 위임으로 처리(동적으로 추가된 커스텀 칩도 동작)
(function () {
  const chips = $("propChips");
  const syncProps = () => {
    CS.props = qsa(chips, "button[data-en].active").map((x) => x.dataset.en);
    if (CS.pack) $("buildPromptsBtn").click();
  };
  chips.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-en]");
    if (!b) return;
    b.classList.toggle("active");
    syncProps();
  });
  // "직접 기재" — 입력값을 활성 소품 칩으로 추가 (프리셋 칩 뒤에)
  const input = $("propCustomInput");
  const addCustom = () => {
    const t = input.value.trim();
    if (!t) return;
    const b = document.createElement("button");
    b.type = "button"; b.dataset.en = t; b.textContent = t; b.classList.add("active");
    chips.appendChild(b);
    input.value = ""; syncProps();
  };
  $("propCustomAdd").addEventListener("click", addCustom);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addCustom(); } });
})();

// 정보 탭: 예상 수익 시뮬레이터 (매출→수수료 차감→순수익 분해 + 플랫폼 배분율 프리셋)
(function () {
  const p = $("calcPrice"), q = $("calcQty"), f = $("calcFee");
  const gross = $("calcGross"), cut = $("calcCut"), net = $("calcNet");
  if (!p || !net) return;
  const won = (n) => Math.round(n).toLocaleString("ko-KR") + "원";
  const calc = () => {
    const g = Math.max(0, (+p.value || 0) * (+q.value || 0));
    const share = Math.min(100, Math.max(0, +f.value || 0)) / 100;
    const n = g * share;
    gross.textContent = won(g);
    cut.textContent = "−" + won(g - n);
    net.textContent = won(n);
  };
  [p, q, f].forEach((el) => el.addEventListener("input", calc));
  qsa($("platPreset"), ".pp").forEach((b) => b.addEventListener("click", () => {
    f.value = b.dataset.share;
    qsa($("platPreset"), ".pp").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    calc();
  }));
  calc();
})();

// 가이드 탭: 플랫폼별 필터
(function () {
  const bar = $("platFilter"), body = $("guideBody");
  if (!bar || !body) return;
  const apply = (plat) => {
    qsa(body, ".link-card").forEach((c) => {
      const p = c.querySelector(".lc-plat")?.textContent.trim() || "";
      c.style.display = plat === "전체" || p === plat ? "" : "none";
    });
    // 링크카드가 있는 그룹만, 보이는 카드 없으면 그룹째 숨김
    qsa(body, ".guide-group").forEach((g) => {
      const cards = qsa(g, ".link-card");
      if (cards.length) g.style.display = cards.some((c) => c.style.display !== "none") ? "" : "none";
    });
  };
  qsa(bar, ".pf").forEach((btn) => btn.addEventListener("click", () => {
    qsa(bar, ".pf").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    apply(btn.dataset.plat);
  }));
})();

$("buildPromptsBtn").addEventListener("click", async () => {
  let character;
  try { character = JSON.parse($("charJson").value); }
  catch { setStatus($("analyzeStatus"), "⚠️ 캐릭터 JSON 형식이 올바르지 않습니다.", "err"); return; }
  const situations = $("situations").value.split("\n").map((s) => s.trim()).filter(Boolean);
  if (!situations.length) { setStatus($("analyzeStatus"), "⚠️ 상황을 한 줄 이상 입력하세요.", "err"); return; }
  const btn = $("buildPromptsBtn"); btn.disabled = true; btn.textContent = "만드는 중…";
  try {
    const data = await postJSON("/api/prompts",
      { platform: CS.pack.platform, character, situations, style: CS.style || "", props: CS.props }, "생성 실패");
    CS.pack = data; renderPrompts(data.prompts);
    $("refPromptText").textContent = data.reference_prompt || "";  // 캐릭터 수정 시 삼면도도 갱신
    if (window.__recordWork) {
      const charTitle = (character && (character.name || character.species)) ? `${character.name || character.species} 프롬프트` : "이모티콘 프롬프트 세트";
      const styleNote = CS.style ? ` · 화풍 ${CS.style}` : "";
      const propNote = CS.props.length ? ` · 소품 ${CS.props.length}종` : "";
      window.__recordWork({
        mode: "prompt",
        platform: data.platform || CS.pack.platform,
        title: charTitle,
        summary: `${(data.prompts || []).length}개 프롬프트${styleNote}${propNote}`,
        promptText: (data.reference_prompt ? `[삼면도 기준 프롬프트]\n${data.reference_prompt}\n\n` : "") + promptsText(),
        payload: {
          platform: data.platform || CS.pack.platform,
          character,
          situations: $("situations").value,
          style: CS.style || "",
          props: [...CS.props],
          pack: {
            platform: data.platform || CS.pack.platform,
            count: data.count,
            spec_sheet: data.spec_sheet || {},
            character: data.character || character,
            reference_prompt: data.reference_prompt || "",
            prompts: data.prompts || [],
          },
        },
      });
    }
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
    li.querySelector(".copy").addEventListener("click", (e) => copyToBtn(e.currentTarget, p.prompt_text));
    list.appendChild(li);
  });
}
function promptsText() {
  return CS.pack.prompts.map((p) => `### ${String(p.id).padStart(2, "0")} ${p.expression}${p.message ? " 「" + p.message + "」" : ""}\n${p.prompt_text}`).join("\n\n");
}
$("copyRefBtn").addEventListener("click", (e) => {
  if (!CS.pack) return;
  copyToBtn(e.currentTarget, CS.pack.reference_prompt || "", { done: "✅ 복사됨! 무료 웹에 붙여넣어 삼면도부터", back: "📋 삼면도 프롬프트 복사", ms: 1800 });
});

$("copyAllBtn").addEventListener("click", (e) =>
  copyToBtn(e.currentTarget, promptsText(), { done: "✅ 복사됨!", back: "📋 전체 복사", ms: 1400 }));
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

let cPending = [], cDragFrom = -1;
function renderCreateReorder() {
  const box = $("cGenReorderBox"), list = $("cGenReorder");
  if (!box || !list) return;
  list.innerHTML = "";
  box.hidden = !cPending.length;
  cPending.forEach((f, i) => {
    const d = document.createElement("div"); d.className = "rthumb"; d.draggable = true;
    d.innerHTML = `<img src="${URL.createObjectURL(f)}" alt=""/><span class="rn">${i + 1}</span><button type="button" class="rdel" aria-label="슬롯 삭제">×</button>`;
    d.querySelector(".rdel").addEventListener("click", (e) => {
      e.stopPropagation();
      cPending.splice(i, 1);
      $("genZoneText").textContent = cPending.length ? `${cPending.length}개 선택됨 — 드래그로 순서 변경 가능` : "생성한 이미지들을 끌어놓거나 클릭해서 선택 · Ctrl+V 붙여넣기";
      $("processBtn").disabled = !cPending.length;
      renderCreateReorder();
    });
    d.addEventListener("dragstart", () => { cDragFrom = i; d.classList.add("drag"); });
    d.addEventListener("dragend", () => { cDragFrom = -1; qsa(list, ".rthumb").forEach((x) => x.classList.remove("drag", "over")); });
    d.addEventListener("dragover", (e) => { e.preventDefault(); d.classList.add("over"); });
    d.addEventListener("dragleave", () => d.classList.remove("over"));
    d.addEventListener("drop", (e) => {
      e.preventDefault();
      if (cDragFrom >= 0 && cDragFrom !== i) {
        const [m] = cPending.splice(cDragFrom, 1); cPending.splice(i, 0, m);
        renderCreateReorder();
      }
    });
    list.appendChild(d);
  });
}
function setCreatePending(files, append = false) {
  cPending = append ? [...cPending, ...files].slice(0, 42) : [...files].slice(0, 42);
  $("genZoneText").textContent = cPending.length ? `${cPending.length}개 선택됨 — 드래그로 순서 변경 가능` : "생성한 이미지들을 끌어놓거나 클릭해서 선택 · Ctrl+V 붙여넣기";
  $("processBtn").disabled = !cPending.length;
  renderCreateReorder();
}
wireDropzone($("genZone"), $("genInput"), (files) => setCreatePending(files, false));
window.__createPaste = (files) => {
  if (!$("c-step3").classList.contains("hidden")) {
    setCreatePending(files, true);
    setStatus($("processStatus"), `📋 클립보드 이미지 ${files.length}장 추가됨`, "ok");
  } else {
    CS.sketchFile = files[0];
    const img = $("sketchPreview"); img.src = URL.createObjectURL(files[0]); img.hidden = false;
    $("sketchHint").hidden = true; $("analyzeBtn").disabled = false;
    setStatus($("analyzeStatus"), "📋 클립보드에서 스케치를 불러왔습니다.", "ok");
  }
};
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
    cPending = []; renderCreateReorder();
    $("genZoneText").textContent = "생성한 이미지들을 끌어놓거나 클릭해서 선택 · Ctrl+V 붙여넣기";
    $("c-step4").classList.remove("hidden"); $("c-step4").scrollIntoView({ behavior: "smooth" });
  } catch (e) { setStatus($("processStatus"), "⚠️ " + e.message, "err"); }
  finally { $("processBtn").disabled = false; }
});
wireBgToggle($("view-create"), (bg) => { CS.bgMode = bg; applyBg($("reviewGrid"), bg); });
$("downloadZipBtn").addEventListener("click", () => {
  if (!CS.jobId) return;
  dlZip(CS.jobId, "main" in CS.pack.spec_sheet ? `&main_slot=${CS.mainSlot}` : "");
});
$("addMoreBtn").addEventListener("click", () => $("c-step3").scrollIntoView({ behavior: "smooth" }));
window.__restorePromptWork = (payload) => {
  if (!payload || !payload.pack) return;
  const plat = payload.platform || payload.pack.platform || "kakao_static";
  const radio = document.querySelector(`input[name="platform"][value="${plat}"]`);
  if (radio) radio.checked = true;
  CS.pack = payload.pack;
  CS.style = payload.style || "";
  CS.props = Array.isArray(payload.props) ? [...payload.props] : [];
  const styleCards = $("createStyleCards");
  if (styleCards) {
    qsa(styleCards, ".style-card").forEach((c) => c.classList.toggle("active", c.dataset.style === CS.style));
  }
  const propChips = $("propChips");
  if (propChips) {
    qsa(propChips, "button[data-en]").forEach((b) => b.classList.toggle("active", CS.props.includes(b.dataset.en)));
  }
  const sheet = $("specSheet");
  if (sheet) {
    sheet.innerHTML = "";
    Object.entries(CS.pack.spec_sheet || {}).forEach(([k, v]) => {
      const s = document.createElement("span");
      s.innerHTML = `${esc(k)}: <b>${esc(v)}</b>`;
      sheet.appendChild(s);
    });
  }
  $("charJson").value = JSON.stringify(payload.character || CS.pack.character || {}, null, 2);
  $("refPromptText").textContent = CS.pack.reference_prompt || "";
  $("sitNeed").textContent = CS.pack.count || (CS.pack.prompts || []).length;
  if (typeof payload.situations === "string" && payload.situations.trim()) {
    $("situations").value = payload.situations;
    updateSitCount();
  }
  renderPrompts(CS.pack.prompts || []);
  $("c-step2").classList.remove("hidden");
  showView("create");
  setStatus($("analyzeStatus"), "📂 저장된 프롬프트 작업을 복원했습니다.", "ok");
  $("c-step2").scrollIntoView({ behavior: "smooth" });
};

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
  // 결과 → 검수 원클릭 이관 버튼(동적 생성 — 4개 도구 HTML 수정 없이)
  const toChk = document.createElement("button");
  toChk.type = "button"; toChk.className = "btn"; toChk.textContent = "🔍 검수로 보내기"; toChk.hidden = true;
  if (dlBtn) dlBtn.insertAdjacentElement("afterend", toChk);
  toChk.addEventListener("click", async () => {
    if (!st.items || !st.items.length || !window.__sendToChecker) return;
    toChk.disabled = true;
    try {
      // data URI → File 직접 변환 (fetch(data:)는 CSP connect-src에 막히므로 사용 안 함)
      const files = st.items.map((it) => dataUrlToFile(it.preview, it.filename || "image.png"));
      const p = el(".opt-platform");
      await window.__sendToChecker(files, p ? p.value : (section.dataset.platform || ""));
    } finally { toChk.disabled = false; }
  });
  // 배경 제거 도구 전용 — 흰 배경 테두리가 지워졌을 때 결과를 흰 테두리 도구로 이관(재업로드 없이)
  let toOutline = null;
  if (section.id === "view-bg") {
    toOutline = document.createElement("button");
    toOutline.type = "button"; toOutline.className = "btn"; toOutline.textContent = "⬜ 흰 테두리 만들기 →"; toOutline.hidden = true;
    toChk.insertAdjacentElement("afterend", toOutline);
    toOutline.addEventListener("click", () => {
      if (!st.items || !st.items.length) return;
      const files = st.items.map((it) => dataUrlToFile(it.preview, it.filename || "image.png"));
      const load = window.__tools && window.__tools["view-outline"];
      if (load) load(files);
      showView("outline");
    });
  }
  const outline = el(".opt-outline"), outlineVal = el(".opt-outline-val");
  const defaultDrop = dropText.innerHTML;
  const previewType = section.dataset.preview;  // outline | resize | cut | bg
  let dragFrom = -1, previewTimer = null, liveBeforeUrl = null;
  const bgChatBox = section.id === "view-bg" ? $("bgChatBox") : null;
  const bgChatStage = section.id === "view-bg" ? $("bgChatStage") : null;
  const bgChatImg = section.id === "view-bg" ? $("bgChatImg") : null;
  const bgChatToggle = section.id === "view-bg" ? $("bgChatToggle") : null;
  if (bgChatToggle && bgChatStage) {
    qsa(bgChatToggle, "button").forEach((btn) => btn.addEventListener("click", () => {
      qsa(bgChatToggle, "button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      bgChatStage.classList.toggle("dark", btn.dataset.theme === "dark");
    }));
  }

  // 시트 컷 분리 — 시각적 그리드 오버레이 (행×열 점선 + 셀 번호)
  const cutGridBox = section.id === "view-cut" ? $("cutGridOverlayBox") : null;
  const cutGridImg = section.id === "view-cut" ? $("cutGridImg") : null;
  const cutGridOverlay = section.id === "view-cut" ? $("cutGridOverlay") : null;
  const cutGridSummary = section.id === "view-cut" ? $("cutGridSummary") : null;
  const cutGridPresets = section.id === "view-cut" ? $("cutGridPresets") : null;
  let cutGridUrl = null;
  let cutGridImgFile = null;

  function detectAutoSheetBoxes(img) {
    const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height;
    if (!w || !h) return { hasAlpha: false, boxes: [] };
    const s = Math.min(1, 240 / Math.max(w, h));
    const sw = Math.max(1, Math.round(w * s)), sh = Math.max(1, Math.round(h * s));
    const cv = document.createElement("canvas"); cv.width = sw; cv.height = sh;
    const ctx = cv.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, sw, sh);
    const d = ctx.getImageData(0, 0, sw, sh).data;
    let hasTransparent = false;
    for (let i = 3; i < d.length; i += 4) { if (d[i] < 250) { hasTransparent = true; break; } }
    if (!hasTransparent) return { hasAlpha: false, boxes: [] };
    const bands = (arr) => {
      const out = []; let st0 = -1;
      for (let i = 0; i < arr.length; i++) {
        if (arr[i] && st0 < 0) st0 = i;
        else if (!arr[i] && st0 >= 0) { out.push([st0, i]); st0 = -1; }
      }
      if (st0 >= 0) out.push([st0, arr.length]);
      return out;
    };
    const rowMask = new Array(sh).fill(false);
    for (let y = 0; y < sh; y++) {
      for (let x = 0; x < sw; x++) {
        if (d[(y * sw + x) * 4 + 3] > 8) { rowMask[y] = true; break; }
      }
    }
    const boxes = [];
    for (const [y0, y1] of bands(rowMask)) {
      const colMask = new Array(sw).fill(false);
      for (let x = 0; x < sw; x++) {
        for (let y = y0; y < y1; y++) {
          if (d[(y * sw + x) * 4 + 3] > 8) { colMask[x] = true; break; }
        }
      }
      for (const [x0, x1] of bands(colMask)) {
        if ((x1 - x0) / s >= 24 && (y1 - y0) / s >= 24) {
          boxes.push({ x: (x0 / sw) * 100, y: (y0 / sh) * 100, w: ((x1 - x0) / sw) * 100, h: ((y1 - y0) / sh) * 100 });
        }
      }
    }
    return { hasAlpha: true, boxes };
  }

  function renderCutGridOverlay() {
    if (!cutGridBox || !cutGridOverlay || !cutGridImg) return;
    const f = st.files.length ? selectedFile() : null;
    if (!f) {
      cutGridBox.classList.add("hidden");
      cutGridOverlay.innerHTML = "";
      if (cutGridUrl) { URL.revokeObjectURL(cutGridUrl); cutGridUrl = null; cutGridImgFile = null; }
      return;
    }
    cutGridBox.classList.remove("hidden");
    const rEl = el(".opt-rows"), cEl = el(".opt-cols");
    const rows = Math.max(0, Math.min(20, parseInt(rEl && rEl.value, 10) || 0));
    const cols = Math.max(0, Math.min(20, parseInt(cEl && cEl.value, 10) || 0));
    if (cutGridPresets) {
      qsa(cutGridPresets, "button").forEach((b) => {
        const br = parseInt(b.dataset.rows, 10) || 0;
        const bc = parseInt(b.dataset.cols, 10) || 0;
        b.classList.toggle("active", br === rows && bc === cols);
      });
    }
    const drawOverlay = () => {
      cutGridOverlay.innerHTML = "";
      if (rows > 0 && cols > 0) {
        const frag = document.createDocumentFragment();
        let idx = 1;
        for (let r = 0; r < rows; r++) {
          for (let c = 0; c < cols; c++) {
            const cell = document.createElement("div");
            cell.className = "sheet-grid-cell";
            cell.style.left = `${(c / cols) * 100}%`;
            cell.style.top = `${(r / rows) * 100}%`;
            cell.style.width = `${100 / cols}%`;
            cell.style.height = `${100 / rows}%`;
            const badge = document.createElement("span");
            badge.className = "sheet-grid-idx";
            badge.textContent = String(idx++);
            cell.appendChild(badge);
            frag.appendChild(cell);
          }
        }
        cutGridOverlay.appendChild(frag);
        if (cutGridSummary) cutGridSummary.textContent = `${rows} × ${cols} (${rows * cols}컷 균등 분할)`;
        return;
      }
      // 자동 감지 모드 (rows 또는 cols 미지정)
      const { hasAlpha: alphaOk, boxes } = detectAutoSheetBoxes(cutGridImg);
      if (alphaOk && boxes.length) {
        const frag = document.createDocumentFragment();
        boxes.forEach((b, i) => {
          const cell = document.createElement("div");
          cell.className = "sheet-grid-cell";
          cell.style.left = `${b.x}%`;
          cell.style.top = `${b.y}%`;
          cell.style.width = `${b.w}%`;
          cell.style.height = `${b.h}%`;
          const badge = document.createElement("span");
          badge.className = "sheet-grid-idx";
          badge.textContent = String(i + 1);
          cell.appendChild(badge);
          frag.appendChild(cell);
        });
        cutGridOverlay.appendChild(frag);
        if (cutGridSummary) cutGridSummary.textContent = `자동 감지 · ${boxes.length}컷 영역 (행/열 입력으로 균등 분할 가능)`;
      } else if (cutGridSummary) {
        cutGridSummary.textContent = alphaOk
          ? "자동 감지 영역 없음 — 행×열을 직접 입력하세요"
          : "불투명 배경 — 행×열을 입력하면 분할 경계선이 표시됩니다";
      }
    };
    if (cutGridImgFile !== f) {
      if (cutGridUrl) URL.revokeObjectURL(cutGridUrl);
      cutGridUrl = URL.createObjectURL(f);
      cutGridImgFile = f;
      cutGridImg.onload = drawOverlay;
      cutGridImg.src = cutGridUrl;
    } else if (cutGridImg.complete && cutGridImg.naturalWidth) {
      drawOverlay();
    }
  }

  if (cutGridPresets) {
    qsa(cutGridPresets, "button").forEach((btn) => btn.addEventListener("click", () => {
      const rEl = el(".opt-rows"), cEl = el(".opt-cols");
      const br = parseInt(btn.dataset.rows, 10) || 0;
      const bc = parseInt(btn.dataset.cols, 10) || 0;
      if (rEl) rEl.value = br > 0 ? String(br) : "";
      if (cEl) cEl.value = bc > 0 ? String(bc) : "";
      renderCutGridOverlay();
      updatePreview();
    }));
  }

  const selectedFile = () => st.files[Math.min(st.live, st.files.length - 1)];

  function renderBeforeAfterSlider(beforeUrl, afterUrl) {
    const container = document.createElement("div");
    container.className = "ba-container";
    container.innerHTML =
      `<div class="ba-stage" style="--pos:50%">` +
        `<img class="ba-after" src="${afterUrl}" alt="배경 제거 후"/>` +
        `<div class="ba-before-wrap"><img class="ba-before" src="${beforeUrl}" alt="원본"/></div>` +
        `<div class="ba-divider"><span class="ba-handle">⇄</span></div>` +
        `<span class="ba-tag ba-tag-before">원본</span>` +
        `<span class="ba-tag ba-tag-after">배경 제거</span>` +
      `</div>` +
      `<div class="ba-controls">` +
        `<input type="range" class="ba-slider" min="0" max="100" value="50" aria-label="원본과 배경 제거 결과 비교 슬라이더"/>` +
        `<span class="ba-pct">50%</span>` +
        `<span class="ba-quick">` +
          `<button type="button" data-pos="100">원본</button>` +
          `<button type="button" data-pos="50">50:50</button>` +
          `<button type="button" data-pos="0">결과</button>` +
        `</span>` +
      `</div>`;
    const stage = qs(container, ".ba-stage");
    const slider = qs(container, ".ba-slider");
    const pct = qs(container, ".ba-pct");
    const setPos = (val) => {
      const clamped = Math.max(0, Math.min(100, Math.round(val)));
      slider.value = String(clamped);
      stage.style.setProperty("--pos", clamped + "%");
      pct.textContent = clamped + "%";
    };
    slider.addEventListener("input", () => setPos(+slider.value));
    qsa(container, ".ba-quick button").forEach((b) => b.addEventListener("click", () => setPos(+b.dataset.pos)));
    let dragging = false;
    const updateFromPointer = (ev) => {
      const rect = stage.getBoundingClientRect();
      if (!rect.width) return;
      setPos(((ev.clientX - rect.left) / rect.width) * 100);
    };
    stage.addEventListener("pointerdown", (ev) => {
      dragging = true;
      stage.setPointerCapture(ev.pointerId);
      updateFromPointer(ev);
    });
    stage.addEventListener("pointermove", (ev) => { if (dragging) updateFromPointer(ev); });
    const stopDrag = () => { dragging = false; };
    stage.addEventListener("pointerup", stopDrag);
    stage.addEventListener("pointercancel", stopDrag);
    return container;
  }

  async function updatePreview() {
    if (cutGridBox) renderCutGridOverlay();
    if (!livePane) return;
    if (!st.files.length) {
      livePane.innerHTML = previewType === "bg"
        ? '<p class="hint">이미지를 올리거나 <kbd class="kbd">Ctrl+V</kbd>로 붙여넣으면 원본/배경 제거 비교 슬라이더가 여기에 표시됩니다.</p>'
        : '<p class="hint">이미지를 올리면 여기에 미리보기가 표시됩니다.</p>';
      if (bgChatBox) bgChatBox.classList.add("hidden");
      return;
    }
    if (previewType === "outline" || previewType === "resize") {
      const img = await loadImage(URL.createObjectURL(selectedFile()));
      let cv;
      if (previewType === "outline") cv = canvasOutline(img, outline ? +outline.value : 0);
      else {
        const spec = (await getSpecs())[el(".opt-platform").value];
        cv = canvasResize(img, spec.w, spec.h, spec.margin || 0.92, outline ? +outline.value : 0);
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
        if (previewType === "bg" && data.items && data.items[0]) {
          if (liveBeforeUrl) URL.revokeObjectURL(liveBeforeUrl);
          liveBeforeUrl = URL.createObjectURL(file);
          livePane.appendChild(renderBeforeAfterSlider(liveBeforeUrl, data.items[0].preview));
          if (bgChatBox && bgChatImg) {
            bgChatImg.src = data.items[0].preview;
            bgChatBox.classList.remove("hidden");
          }
        } else {
          data.items.forEach((it) => { const im = new Image(); im.src = it.preview; im.className = "pv"; livePane.appendChild(im); });
        }
        const warns = data.items[0] && data.items[0].warnings;
        if (warns && warns.length) { const p = document.createElement("p"); p.className = "hint"; p.textContent = "⚠️ " + warns.join(" / "); livePane.appendChild(p); }
        if (mode === "sheet") { const p = document.createElement("p"); p.className = "hint"; p.textContent = `${data.items.length}개 컷 감지`; livePane.appendChild(p); }
      } catch (e) { livePane.innerHTML = `<p class="hint">미리보기 실패: ${esc(e.message)}</p>`; }
    }, 220);
  }

  function renderReorder() {
    if (!reorder) return;
    reorder.innerHTML = "";
    st.files.forEach((f, i) => {
      const d = document.createElement("div");
      d.className = "rthumb" + (i === st.live ? " active" : "");
      d.draggable = true;
      d.innerHTML = `<img src="${URL.createObjectURL(f)}" alt=""/><span class="rn">${i + 1}</span><button type="button" class="rdel" aria-label="이미지 삭제">×</button>`;
      d.querySelector(".rdel").addEventListener("click", (e) => {
        e.stopPropagation();
        st.files.splice(i, 1);
        if (st.live >= st.files.length) st.live = Math.max(0, st.files.length - 1);
        if (upCount) upCount.textContent = st.files.length;
        runBtn.disabled = !st.files.length;
        if (!st.files.length) dropText.innerHTML = defaultDrop;
        else dropText.textContent = `${st.files.length}장 선택됨 — 다시 올리면 교체 (Ctrl+V로 추가)`;
        renderReorder(); updatePreview();
      });
      d.addEventListener("click", () => { st.live = i; renderReorder(); updatePreview(); });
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

  function setFiles(files, { append = false } = {}) {
    const merged = append ? [...st.files, ...files] : [...files];
    if (merged.length > MAX) setStatus(status, `최대 ${MAX}장까지입니다. 앞 ${MAX}장만 사용합니다.`, "err");
    st.files = merged.slice(0, MAX);
    st.live = append ? Math.max(0, st.files.length - 1) : 0;
    if (upCount) upCount.textContent = st.files.length;
    runBtn.disabled = !st.files.length;
    if (st.files.length) dropText.textContent = `${st.files.length}장 선택됨 — 다시 올리면 교체 (Ctrl+V로 추가)`;
    else dropText.innerHTML = defaultDrop;
    renderReorder(); updatePreview();
  }
  (window.__tools = window.__tools || {})[section.id] = (files) => setFiles(files, { append: false });
  (window.__toolPaste = window.__toolPaste || {})[section.id] = (files) => {
    setFiles(files, { append: true });
    setStatus(status, `📋 클립보드 이미지 ${files.length}장 붙여넣기 완료 — 미리보기 자동 처리 중`, "ok");
  };

  if (outline && outlineVal) outline.addEventListener("input", () => { outlineVal.textContent = outline.value; updatePreview(); });
  [el(".opt-platform"), el(".opt-removebg"), el(".opt-rows"), el(".opt-cols")].forEach((c) => c && c.addEventListener("change", updatePreview));
  [el(".opt-rows"), el(".opt-cols")].forEach((c) => c && c.addEventListener("input", () => {
    renderCutGridOverlay();
    updatePreview();
  }));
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
      st.jobId = data.job_id; st.items = data.items;
      renderCells(grid, data.items, st.bg, {});
      doneEl.textContent = grid.querySelectorAll(".cell").length;
      toChk.hidden = false; if (toOutline) toOutline.hidden = false;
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
  dlBtn.addEventListener("click", () => dlZip(st.jobId));
}

// ============================================================================
// CHECKER — 검수 · 미리보기 (브라우저에서 검증, 서버 무관 · 이미지를 수정하지 않음)
// ============================================================================
(function setupChecker() {
  let items = [], bg = "checker", current = [], chkDragFrom = -1;
  let lastServerReport = null, serverFilter = "all", lastSpec = null;
  const fileIds = new WeakMap();
  let nextFileId = 1;
  const getFileId = (f) => {
    if (!f) return "";
    let id = fileIds.get(f);
    if (!id) { id = `f${nextFileId++}`; fileIds.set(f, id); }
    return id;
  };
  const findCurrentIndexById = (fileId) => (fileId ? current.findIndex((f) => getFileId(f) === fileId) : -1);
  const grid = $("chkGrid"), box = $("chkBox"), preview = $("chkPreview"), platSel = $("chkPlatform"), chkList = $("chkList");
  const srvStatus = $("chkServerStatus"), srvSummary = $("chkServerSummary"), srvFilterBar = $("chkServerFilter");
  const srvTableWrap = $("chkServerTableWrap"), srvRevalBtn = $("chkServerRevalidate"), srvOptBtn = $("chkAutoOptimizeBtn"), srvZipBtn = $("chkServerZipBtn");
  const iphoneEl = qs(preview, ".iphone"), themeToggle = $("chkThemeToggle"), haloHint = $("chkHaloHint");

  function applyMessengerTheme(theme) {
    if (iphoneEl) {
      iphoneEl.classList.remove("iphone-dark", "iphone-kakao-light", "iphone-kakao-dark");
      if (theme === "kakao-dark") iphoneEl.classList.add("iphone-dark", "iphone-kakao-dark");
      else if (theme === "kakao-light") iphoneEl.classList.add("iphone-kakao-light");
    }
    if (themeToggle) {
      qsa(themeToggle, "button").forEach((b) => b.classList.toggle("active", b.dataset.theme === theme));
    }
    if (haloHint) haloHint.classList.toggle("hidden", theme !== "kakao-dark");
  }
  function applyChatBg(val, forcedTheme = null) {  // 폰 채팅 배경 (checker | hex 색)
    const c = qs(preview, ".i-chat"); if (!c) return;
    c.classList.remove("chat-checker", "chat-dark"); c.style.background = "";
    const theme = forcedTheme || (val === "checker" ? "transparent" : (val === "#191919" || val === "#000000" ? "kakao-dark" : "kakao-light"));
    applyMessengerTheme(theme);
    if (val === "checker") c.classList.add("chat-checker");
    else if (val === "#191919" || val === "#000000") c.classList.add("chat-dark");
    else c.style.background = val;
  }
  function applyCellBg(cell, val) {
    cell.classList.remove("checker", "light", "dark");
    const th = qs(cell, ".thumb"); if (th) th.style.background = "";
    if (val === "checker") cell.classList.add("checker");
    else if (th) th.style.background = val;
  }
  const setBg = (val, forcedTheme = null) => {
    bg = val;
    applyChatBg(val, forcedTheme);
    qsa(grid, ".cell").forEach((c) => applyCellBg(c, val));
  };
  const aHash = (img) => {  // 평균 해시(8×8) — 중복 컷 비교용
    const s = 8, cv = document.createElement("canvas"); cv.width = s; cv.height = s;
    const ctx = cv.getContext("2d", { willReadFrequently: true });
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, s, s); ctx.drawImage(img, 0, 0, s, s);
    const d = ctx.getImageData(0, 0, s, s).data, g = [];
    for (let i = 0; i < d.length; i += 4) g.push(d[i] * .299 + d[i + 1] * .587 + d[i + 2] * .114);
    const m = g.reduce((a, b) => a + b, 0) / g.length;
    return g.map((v) => (v > m ? 1 : 0));
  };
  const hamming = (a, b) => { let n = 0; for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) n++; return n; };
  function hasHole(img) {  // 미채색(내부 구멍): 실루엣 안쪽에 갇힌 투명 영역 비율
    const s = 64, cv = document.createElement("canvas"); cv.width = s; cv.height = s;
    const ctx = cv.getContext("2d", { willReadFrequently: true }); ctx.drawImage(img, 0, 0, s, s);
    const d = ctx.getImageData(0, 0, s, s).data, N = s * s;
    const opaque = new Uint8Array(N), out = new Uint8Array(N), stack = [];
    for (let i = 0; i < N; i++) opaque[i] = d[i * 4 + 3] > 40 ? 1 : 0;
    const seed = (x, y) => { if (x < 0 || x >= s || y < 0 || y >= s) return; const i = y * s + x; if (!opaque[i] && !out[i]) { out[i] = 1; stack.push(i); } };
    for (let x = 0; x < s; x++) { seed(x, 0); seed(x, s - 1); }
    for (let y = 0; y < s; y++) { seed(0, y); seed(s - 1, y); }
    while (stack.length) { const i = stack.pop(), x = i % s, y = (i / s) | 0; seed(x - 1, y); seed(x + 1, y); seed(x, y - 1); seed(x, y + 1); }
    let holes = 0; for (let i = 0; i < N; i++) if (!opaque[i] && !out[i]) holes++;
    return holes / N > 0.006;  // 안쪽 투명 0.6% 초과 → 미채색 의심
  }


  function hasAlpha(img) {  // 투명 픽셀 존재 여부 (속도 위해 200px로 축소 후 알파 스캔)
    const w = Math.min(img.naturalWidth, 200) || 1, h = Math.min(img.naturalHeight, 200) || 1;
    const cv = document.createElement("canvas"); cv.width = w; cv.height = h;
    const ctx = cv.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, w, h);
    const d = ctx.getImageData(0, 0, w, h).data;
    for (let i = 3; i < d.length; i += 4) if (d[i] < 250) return true;
    return false;
  }

  function dominantColor(img) {  // 불투명 픽셀의 대표색(거친 양자화 최빈값) — 세트 색감 비교용
    const s = 48, cv = document.createElement("canvas"); cv.width = s; cv.height = s;
    const ctx = cv.getContext("2d", { willReadFrequently: true }); ctx.drawImage(img, 0, 0, s, s);
    const d = ctx.getImageData(0, 0, s, s).data, buckets = {};
    for (let i = 0; i < d.length; i += 4) {
      if (d[i + 3] < 200) continue;
      const key = ((d[i] & 0xE0) << 16) | ((d[i + 1] & 0xE0) << 8) | (d[i + 2] & 0xE0);
      buckets[key] = (buckets[key] || 0) + 1;
    }
    let best = -1, bestN = 0;
    for (const k in buckets) if (buckets[k] > bestN) { bestN = buckets[k]; best = +k; }
    return best < 0 ? null : [(best >> 16) & 0xFF, (best >> 8) & 0xFF, best & 0xFF];
  }
  const colorDist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

  async function inspect(files) {
    const spec = (await getSpecs())[platSel.value];
    const out = [];
    for (const f of files) {
      const url = URL.createObjectURL(f), img = await loadImage(url), issues = [];
      const W = img.naturalWidth, H = img.naturalHeight;
      if (W !== spec.w || H !== spec.h) issues.push(`크기 ${W}×${H} → 필요 ${spec.w}×${spec.h}`);
      if (!hasAlpha(img)) issues.push("투명 배경 아님");
      if (spec.max_bytes && f.size > spec.max_bytes) issues.push(`용량 ${Math.round(f.size / 1024)}KB → ≤${spec.max_bytes / 1024 | 0}KB`);
      const bb = alphaBBox(img), em = Math.max(2, Math.round(Math.min(W, H) * 0.015));
      if (bb.w > 1 && (bb.x <= em || bb.y <= em || bb.x + bb.w >= W - em || bb.y + bb.h >= H - em))
        issues.push("가장자리 잘림·여백 부족");
      if (bb.w > 1 && bb.w * bb.h < W * H * 0.30) issues.push("캐릭터가 너무 작음");
      const dom = dominantColor(img);
      if (dom && 0.299 * dom[0] + 0.587 * dom[1] + 0.114 * dom[2] < 55) issues.push("어두운 색 위주(다크 배경 확인)");
      out.push({ name: f.name, url, issues, dom, sig: aHash(img), hole: hasHole(img) });
    }
    return { spec, out };
  }

  function setMetrics() {  // 세트 품질 지표(색튐·중복·미채색·통과) — 그리드 마크와 체크리스트가 공용
    const doms = items.map((i) => i.dom).filter(Boolean);
    const outlier = new Set();
    if (doms.length >= 3) {  // 대표색 중심에서 크게 벗어난(튀는) 이미지
      const c = [0, 1, 2].map((k) => doms.reduce((s, d) => s + d[k], 0) / doms.length);
      items.forEach((it, idx) => { if (it.dom && colorDist(it.dom, c) > 96) outlier.add(idx); });
    }
    const dup = new Set();  // 해밍거리 ≤5 → 거의 동일(뒤쪽을 중복 표시)
    for (let i = 0; i < items.length; i++) for (let j = i + 1; j < items.length; j++)
      if (items[i].sig && items[j].sig && hamming(items[i].sig, items[j].sig) <= 5) dup.add(j);
    return { outlier, dup, hole: items.filter((i) => i.hole).length,
             pass: items.filter((i) => !i.issues.length).length, consist: doms.length >= 3 };
  }
  function render(spec) {
    lastSpec = spec;
    const met = setMetrics();
    grid.innerHTML = "";
    items.forEach((it, idx) => {
      const ok = !it.issues.length;
      const cell = document.createElement("div");
      cell.className = "cell" + (ok ? " pass" : " fail");
      cell.draggable = true;
      const sw = it.dom ? `<span class="dom-sw" style="background:rgb(${it.dom.join(",")})" title="대표색"></span>` : "";
      const mark = met.outlier.has(idx) ? `<span class="out-mark" title="세트 색감에서 튀는 이미지">색 튐</span>` : "";
      const dupMark = met.dup.has(idx) ? `<span class="dup-mark" title="다른 컷과 거의 동일(중복)">중복</span>` : "";
      const holeMark = it.hole ? `<span class="hole-mark" title="내부에 채색 안 된(투명) 구멍 의심">미채색?</span>` : "";
      cell.innerHTML = `<span class="chk-badge">${ok ? "✓" : "!"}</span>${mark}${dupMark}${holeMark}` +
        `<img class="thumb" src="${it.url}" alt=""/>` +
        `<div class="cap${ok ? "" : " fail-cap"}" title="${it.issues.join(" / ").replace(/"/g, "&quot;")}">${sw}${esc(ok ? it.name : it.issues[0])}</div>`;
      applyCellBg(cell, bg);
      cell.addEventListener("click", () => { $("chkPreviewImg").src = it.url; preview.hidden = false; });
      cell.addEventListener("dragstart", () => { chkDragFrom = idx; cell.classList.add("drag"); });
      cell.addEventListener("dragend", () => { chkDragFrom = -1; qsa(grid, ".cell").forEach((x) => x.classList.remove("drag", "over")); });
      cell.addEventListener("dragover", (e) => { e.preventDefault(); cell.classList.add("over"); });
      cell.addEventListener("dragleave", () => cell.classList.remove("over"));
      cell.addEventListener("drop", (e) => {
        e.preventDefault();
        if (chkDragFrom >= 0 && chkDragFrom !== idx) {
          const [mIt] = items.splice(chkDragFrom, 1); items.splice(idx, 0, mIt);
          if (current.length === items.length) {
            const [mFile] = current.splice(chkDragFrom, 1); current.splice(idx, 0, mFile);
          }
          if (lastServerReport && Array.isArray(lastServerReport.items) && lastServerReport.items.length === items.length) {
            const [mRep] = lastServerReport.items.splice(chkDragFrom, 1);
            lastServerReport.items.splice(idx, 0, mRep);
            renderServerTable();
          }
          render(lastSpec || spec);
        }
      });
      grid.appendChild(cell);
    });
    box.hidden = !items.length;  // preview(폰)는 항상 표시
    if (items.length && !$("chkPreviewImg").getAttribute("src")) $("chkPreviewImg").src = items[0].url;
    renderChecklist(spec, met);
  }

  function renderChecklist(spec, met) {  // 통합 제출 체크리스트(규격 요구사항 + 세트 품질 + 실시간 상태)
    if (!chkList || !spec) return;
    met = met || setMetrics();
    const n = items.length;
    const allOk = (pred) => n > 0 && items.every((it) => !it.issues.some(pred));
    const M = (ok) => (n === 0 ? "◻︎" : ok ? "✅" : "❌");
    const cnt = n === spec.count ? "" : n < spec.count ? ` · ${spec.count - n}개 부족` : ` · ${n - spec.count}개 초과`;
    const rows = [
      [n === 0 ? "◻︎" : n === spec.count ? "✅" : "❌", `개수 ${spec.count}장`, n ? `현재 ${n}장${cnt}` : ""],
      [M(allOk((x) => x.startsWith("크기"))), `크기 ${spec.w}×${spec.h}px`, ""],
      [M(allOk((x) => x === "투명 배경 아님")), "투명 배경 PNG", ""],
    ];
    if (spec.max_bytes) rows.push([M(allOk((x) => x.startsWith("용량"))), `장당 ${Math.round(spec.max_bytes / 1024)}KB 이하`, ""]);
    rows.push([M(met.dup.size === 0), "중복 컷 없음", met.dup.size ? `중복 ${met.dup.size}개` : ""]);
    rows.push([M(met.hole === 0), "미채색(내부 구멍) 없음", met.hole ? `${met.hole}개 의심` : ""]);
    if (met.consist) rows.push([met.outlier.size === 0 ? "✅" : "❌", "세트 색 일관성", met.outlier.size ? `튀는 ${met.outlier.size}개` : ""]);
    if (spec.main) rows.push(["◻︎", `대표 이미지 ${spec.main[0]}×${spec.main[1]}px`, "ZIP에 자동 생성"]);
    if (spec.tab) rows.push(["◻︎", `탭 이미지 ${spec.tab[0]}×${spec.tab[1]}px`, "자동 생성"]);
    const fail = n - met.pass;
    const status = n ? `업로드 ${n}장 · 통과 ${met.pass}${fail ? " · 문제 " + fail : ""}` : "이미지를 올리면 상태가 표시돼요";
    const li = rows.map(([m, t, x]) => `<li>${m} ${esc(t)}${x ? ` <small>(${esc(x)})</small>` : ""}</li>`).join("");
    chkList.innerHTML = `<h4>📋 ${esc(spec.label)} 제출 체크리스트 <small class="chk-status">${esc(status)}</small></h4>`
      + `<ul class="chk-req">${li}</ul>`
      + (spec.notes ? `<p class="chk-notes">${esc(spec.notes)}</p>` : "")
      + `<p class="hint">※ 출시 전 각 플랫폼 공식 가이드에서 최신 규격을 재확인하세요.</p>`;
  }
  const showChecklist = async () => renderChecklist((await getSpecs())[platSel.value]);

  const STATUS_META = {
    pass: { cls: "pass", text: "PASS" },
    warn: { cls: "warn", text: "WARN" },
    fail: { cls: "fail", text: "FAIL" },
  };
  const badgeHtml = (status) => {
    const m = STATUS_META[status] || STATUS_META.warn;
    return `<span class="vbadge ${m.cls}">${m.text}</span>`;
  };

  function updateServerZipBtn(report, overallStatus, failChecks) {
    if (!srvZipBtn) return;
    if (!current.length) {
      srvZipBtn.hidden = true;
      srvZipBtn.disabled = true;
      srvZipBtn.classList.remove("is-pass", "is-warn", "is-fail");
      return;
    }
    srvZipBtn.hidden = false;
    srvZipBtn.disabled = false;
    srvZipBtn.classList.remove("is-pass", "is-warn", "is-fail");
    if (!report) {
      srvZipBtn.textContent = "📦 검수 완료 세트 ZIP 생성";
      srvZipBtn.title = "현재 업로드된 이미지를 선택 플랫폼 규격 ZIP으로 생성합니다.";
      return;
    }
    if (overallStatus === "pass") {
      srvZipBtn.classList.add("is-pass");
      srvZipBtn.textContent = "📦 검수 완료 세트 ZIP 생성";
      srvZipBtn.title = "모든 규격 검수를 통과했습니다. 클릭하면 납품용 ZIP을 생성합니다.";
    } else if (overallStatus === "warn") {
      srvZipBtn.classList.add("is-warn");
      srvZipBtn.textContent = "📦 검수 완료 세트 ZIP 생성 (경고 확인)";
      srvZipBtn.title = "경고 항목이 있지만 납품 ZIP을 생성할 수 있습니다.";
    } else {
      srvZipBtn.classList.add("is-fail");
      srvZipBtn.textContent = `⚠️ 검수 세트 ZIP 생성 (실패 ${failChecks}건)`;
      srvZipBtn.title = `규격 미달 항목 ${failChecks}건이 남아 있습니다. 그래도 ZIP을 생성할 수 있습니다.`;
    }
  }

  function updateAutoOptimizeBtn(report) {
    if (!srvOptBtn) return;
    if (!current.length) {
      srvOptBtn.hidden = true;
      srvOptBtn.disabled = true;
      srvOptBtn.classList.remove("is-needed");
      return;
    }
    srvOptBtn.hidden = false;
    srvOptBtn.disabled = false;
    const failedCount = report && report.summary ? (report.summary.failed_files || 0) : 0;
    srvOptBtn.classList.toggle("is-needed", failedCount > 0);
    srvOptBtn.textContent = failedCount > 0
      ? `🛠️ 규격 자동 보정 (${failedCount}장)`
      : "🛠️ 규격 자동 보정";
    srvOptBtn.title = failedCount > 0
      ? `규격 미달 이미지 ${failedCount}장을 선택한 플랫폼 규격에 맞게 자동 보정하고 재검수합니다.`
      : "업로드된 이미지를 선택한 플랫폼 규격에 맞게 자동 보정하고 재검수합니다.";
  }

  function downloadSingleFile(file) {
    if (!file) return;
    const url = URL.createObjectURL(file);
    const a = document.createElement("a");
    a.href = url;
    a.download = file.name || "optimized.png";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function optimizeSingleFile(file, itemReport) {
    const needsBgRemove = Boolean(
      itemReport && (itemReport.checks || []).some((c) => c.id === "transparency" && c.status === "fail")
    );
    const fd = new FormData();
    fd.append("file", file, file.name || "emoticon.png");
    fd.append("platform", platSel.value);
    fd.append("kind", "main");
    fd.append("remove_bg", needsBgRemove ? "true" : "false");
    const res = await fetch("/api/optimize", { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const msg = res.status === 429
        ? (err.detail || "요청 한도(429)를 초과했습니다. 잠시 후 다시 시도해주세요.")
        : (err.detail || "규격 자동 보정 실패");
      const error = new Error(msg);
      error.status = res.status;
      throw error;
    }
    const blob = await res.blob();
    const actions = res.headers.get("X-Optimize-Actions") || "";
    const sizeKb = res.headers.get("X-Size-KB") || "";
    const stem = (file.name || "emoticon").replace(/\.[^.]+$/, "");
    const outFile = new File([blob], `${stem}.png`, { type: blob.type || "image/png" });
    return { file: outFile, actions, sizeKb };
  }

  function resetServerPanel() {
    lastServerReport = null;
    if (srvRevalBtn) srvRevalBtn.disabled = true;
    updateAutoOptimizeBtn(null);
    updateServerZipBtn(null, "", 0);
    if (srvSummary) { srvSummary.innerHTML = ""; srvSummary.hidden = true; }
    if (srvFilterBar) srvFilterBar.hidden = true;
    if (srvTableWrap) { srvTableWrap.innerHTML = ""; srvTableWrap.hidden = true; }
    if (srvStatus) setStatus(srvStatus, "이미지를 올리면 서버가 파일 형식·해상도·용량·투명 배경·DPI·안전 여백을 자동 검수합니다.");
  }

  function renderServerTable() {
    if (!lastServerReport || !srvTableWrap) return;
    const data = lastServerReport;
    const matchFilter = (st) => {
      if (serverFilter === "fail") return st === "fail";
      if (serverFilter === "issue") return st === "fail" || st === "warn";
      return true;
    };
    const rows = [];
    const cc = data.count_check;
    if (cc && matchFilter(cc.status)) {
      rows.push(
        `<tr class="val-row val-${esc(cc.status)}">` +
          `<td>${esc(cc.label)}</td>` +
          `<td class="val-actual">${esc(cc.actual)}</td>` +
          `<td>${esc(cc.expected)}</td>` +
          `<td>${badgeHtml(cc.status)}</td>` +
          `<td class="val-msg">${esc(cc.message)}</td>` +
        `</tr>`
      );
    }
    (data.items || []).forEach((item, idx) => {
      const checks = (item.checks || []).filter((c) => matchFilter(c.status));
      if (!checks.length) return;
      const itemStatus = !item.passed ? "fail" : (item.summary && item.summary.warnings > 0 ? "warn" : "pass");
      const m = item.meta || {};
      const metaParts = [];
      if (m.width && m.height) metaParts.push(`${m.width}×${m.height}px`);
      if (m.size_kb != null) metaParts.push(`${m.size_kb}KB`);
      if (m.format) metaParts.push(m.format);
      if (m.dpi) metaParts.push(`${m.dpi}dpi`);
      const fileId = item._fileId || "";
      const matchedIdx = findCurrentIndexById(fileId);
      const optBtnHtml = !item.passed && matchedIdx >= 0
        ? `<button type="button" class="mini val-row-opt" data-file-id="${esc(fileId)}">🛠️ 자동 보정</button>`
        : "";
      const dlBtnHtml = matchedIdx >= 0
        ? `<button type="button" class="mini val-row-dl" data-file-id="${esc(fileId)}">⬇️ 다운로드</button>`
        : "";
      rows.push(
        `<tr class="val-file-row"><td colspan="5">` +
          `${badgeHtml(itemStatus)} ${esc(item.filename || `#${idx + 1}`)}` +
          (metaParts.length ? `<span class="val-file-meta">${esc(metaParts.join(" · "))}</span>` : "") +
          (optBtnHtml || dlBtnHtml ? `<span class="val-file-actions">${optBtnHtml}${dlBtnHtml}</span>` : "") +
        `</td></tr>`
      );
      checks.forEach((c) => {
        rows.push(
          `<tr class="val-row val-${esc(c.status)}">` +
            `<td>${esc(c.label)}</td>` +
            `<td class="val-actual">${esc(c.actual)}</td>` +
            `<td>${esc(c.expected)}</td>` +
            `<td>${badgeHtml(c.status)}</td>` +
            `<td class="val-msg">${esc(c.message)}</td>` +
          `</tr>`
        );
      });
    });
    if (!rows.length) {
      srvTableWrap.innerHTML = `<p class="val-empty-msg">선택한 필터 조건에 해당하는 항목이 없습니다.</p>`;
    } else {
      srvTableWrap.innerHTML =
        `<table class="val-table">` +
          `<thead><tr><th>검수 항목</th><th>실제 값</th><th>규격 기준</th><th>상태</th><th>상세 메시지</th></tr></thead>` +
          `<tbody>${rows.join("")}</tbody>` +
        `</table>`;
    }
    srvTableWrap.hidden = false;
    qsa(srvTableWrap, ".val-row-opt").forEach((btn) => btn.addEventListener("click", async () => {
      const fileId = btn.dataset.fileId || "";
      const idx = findCurrentIndexById(fileId);
      if (idx < 0 || !current[idx]) return;
      btn.disabled = true;
      btn.textContent = "보정 중…";
      setStatus(srvStatus, `🛠️ ${current[idx].name} 규격 자동 보정 중… (POST /api/optimize)`);
      try {
        const repItem = (lastServerReport && lastServerReport.items || []).find((it) => it._fileId === fileId) || null;
        const { file: fixed, actions, sizeKb } = await optimizeSingleFile(current[idx], repItem);
        current[idx] = fixed;
        const { validated } = await run(current);
        if (validated) {
          const detail = [sizeKb ? `${sizeKb}KB` : "", actions].filter(Boolean).join(" · ");
          setStatus(srvStatus, `✅ ${fixed.name} 자동 보정 및 재검수 완료${detail ? ` (${detail})` : ""}`, "ok");
        } else {
          setStatus(srvStatus, `⚠️ ${fixed.name} 보정은 완료되었으나 서버 재검수에 실패했습니다. '🔄 서버 재검수'를 다시 시도해주세요.`, "err");
        }
      } catch (e) {
        setStatus(srvStatus, "⚠️ 자동 보정 실패: " + e.message, "err");
        btn.disabled = false;
        btn.textContent = "🛠️ 자동 보정";
      }
    }));
    qsa(srvTableWrap, ".val-row-dl").forEach((btn) => btn.addEventListener("click", () => {
      const idx = findCurrentIndexById(btn.dataset.fileId || "");
      if (idx >= 0 && current[idx]) downloadSingleFile(current[idx]);
    }));
  }

  function renderServerReport(data) {
    lastServerReport = data;
    const sum = data.summary || {};
    const warnChecks = (data.items || []).reduce((acc, it) => acc + ((it.summary && it.summary.warnings) || 0), 0)
      + (data.count_check && data.count_check.status === "warn" ? 1 : 0);
    const failChecks = (data.items || []).reduce((acc, it) => acc + ((it.summary && it.summary.failed) || 0), 0)
      + (data.count_check && data.count_check.status === "fail" ? 1 : 0);
    const overallStatus = !data.passed ? "fail" : (warnChecks > 0 ? "warn" : "pass");
    if (srvSummary) {
      srvSummary.innerHTML =
        badgeHtml(overallStatus) +
        `<span class="val-stat-chip">파일 통과 <b>${sum.passed_files ?? 0}</b> / ${sum.total_files ?? 0}</span>` +
        `<span class="val-stat-chip">실패 파일 <b>${sum.failed_files ?? 0}</b></span>` +
        `<span class="val-stat-chip">실패 항목 <b>${failChecks}</b></span>` +
        `<span class="val-stat-chip">경고 항목 <b>${warnChecks}</b></span>` +
        `<span class="val-stat-chip">권장 개수 <b>${sum.expected_count ?? "-"}</b>장</span>`;
      srvSummary.hidden = false;
    }
    if (srvFilterBar) srvFilterBar.hidden = false;
    if (srvStatus) {
      if (overallStatus === "pass") setStatus(srvStatus, `✅ ${data.label || data.platform} 서버 규격 검수 통과`, "ok");
      else if (overallStatus === "warn") setStatus(srvStatus, `⚠️ 규격 통과(경고 ${warnChecks}건 확인 필요)`);
      else setStatus(srvStatus, `❌ 규격 미달 항목 ${failChecks}건 — 아래 빨간색 항목을 수정하세요`, "err");
    }
    updateAutoOptimizeBtn(data);
    updateServerZipBtn(data, overallStatus, failChecks);
    if (window.__recordWork) {
      const stLabel = overallStatus === "pass" ? "PASS" : overallStatus === "warn" ? "WARN" : "FAIL";
      window.__recordWork({
        mode: "validate",
        platform: data.platform || platSel.value,
        title: `${data.label || data.platform || platSel.value} 규격 검수`,
        summary: `파일 ${sum.passed_files ?? 0}/${sum.total_files ?? 0} 통과 · 실패 ${failChecks}건 · 경고 ${warnChecks}건`,
        promptText: "",
        payload: {
          platform: data.platform || platSel.value,
          overallStatus,
          statusLabel: stLabel,
          passedFiles: sum.passed_files ?? 0,
          totalFiles: sum.total_files ?? 0,
          failedFiles: sum.failed_files ?? 0,
          failChecks,
          warnChecks,
        },
      });
    }
    renderServerTable();
  }

  async function runServerValidate(files) {
    if (!files || !files.length || !srvStatus) return false;
    if (srvRevalBtn) srvRevalBtn.disabled = true;
    setStatus(srvStatus, `서버 규격 검수 중… (${files.length}장 → POST /api/validate)`);
    const snapshotIds = files.map((f) => getFileId(f));
    const fd = new FormData();
    fd.append("platform", platSel.value);
    files.forEach((f) => fd.append("files", f, f.name || "emote.png"));
    try {
      const res = await fetch("/api/validate", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "서버 검수 실패");
      (data.items || []).forEach((it, i) => { it._fileId = snapshotIds[i] || ""; });
      renderServerReport(data);
      return true;
    } catch (e) {
      lastServerReport = null;
      if (srvSummary) srvSummary.hidden = true;
      if (srvFilterBar) srvFilterBar.hidden = true;
      if (srvTableWrap) srvTableWrap.hidden = true;
      updateAutoOptimizeBtn(null);
      updateServerZipBtn(null, "", 0);
      setStatus(srvStatus, "⚠️ 서버 검수 오류: " + e.message, "err");
      return false;
    } finally {
      if (srvRevalBtn) srvRevalBtn.disabled = !current.length;
    }
  }

  if (srvOptBtn) {
    srvOptBtn.addEventListener("click", async () => {
      if (!current.length) return;
      const repItems = (lastServerReport && lastServerReport.items) || [];
      const failedTargets = repItems
        .filter((it) => !it.passed)
        .map((it) => ({ fileId: it._fileId || "", repItem: it }))
        .filter((t) => findCurrentIndexById(t.fileId) >= 0);
      const targets = failedTargets.length
        ? failedTargets
        : current.map((f) => {
            const fid = getFileId(f);
            return { fileId: fid, repItem: repItems.find((it) => it._fileId === fid) || null };
          });
      const prevLabel = srvOptBtn.textContent;
      srvOptBtn.disabled = true;
      srvOptBtn.textContent = "🛠️ 보정 중…";
      setStatus(srvStatus, `🛠️ ${targets.length}장 규격 자동 보정 중… (POST /api/optimize)`);
      let doneCount = 0;
      let lastSizeKb = "";
      try {
        for (const t of targets) {
          const curIdx = findCurrentIndexById(t.fileId);
          if (curIdx < 0 || !current[curIdx]) continue;
          const { file: fixed, sizeKb } = await optimizeSingleFile(current[curIdx], t.repItem);
          current[curIdx] = fixed;
          doneCount += 1;
          lastSizeKb = sizeKb;
        }
        const { validated } = await run(current);
        if (validated) {
          const sizeNote = doneCount === 1 && lastSizeKb ? ` · ${lastSizeKb}KB` : "";
          setStatus(srvStatus, `✅ ${doneCount}장 규격 자동 보정 및 재검수 완료${sizeNote}`, "ok");
        } else {
          setStatus(srvStatus, `⚠️ ${doneCount}장 보정은 완료되었으나 서버 재검수에 실패했습니다. '🔄 서버 재검수'를 다시 시도해주세요.`, "err");
        }
      } catch (e) {
        if (doneCount > 0) await run(current);
        if (e && e.status === 429) {
          setStatus(
            srvStatus,
            `⚠️ 요청 한도(429) 초과로 ${doneCount}/${targets.length}장까지만 보정되었습니다. 잠시 후 다시 시도해주세요.`,
            "err"
          );
        } else {
          setStatus(srvStatus, "⚠️ 규격 자동 보정 실패: " + e.message, "err");
        }
      } finally {
        srvOptBtn.disabled = !current.length;
        if (!lastServerReport) srvOptBtn.textContent = prevLabel;
      }
    });
  }

  if (srvZipBtn) {
    srvZipBtn.addEventListener("click", async () => {
      if (!current.length) return;
      const rep = lastServerReport;
      const failChecks = rep
        ? (rep.items || []).reduce((acc, it) => acc + ((it.summary && it.summary.failed) || 0), 0)
          + (rep.count_check && rep.count_check.status === "fail" ? 1 : 0)
        : 0;
      if (rep && !rep.passed) {
        const proceed = window.confirm(
          `규격 미달(FAIL) 항목이 ${failChecks}건 남아 있습니다.\n그래도 현재 업로드된 이미지(${current.length}장)로 납품 ZIP을 생성할까요?`
        );
        if (!proceed) return;
      }
      const prevLabel = srvZipBtn.textContent;
      srvZipBtn.disabled = true;
      srvZipBtn.textContent = "📦 ZIP 생성 중…";
      setStatus(srvStatus, `📦 ${current.length}장 납품 ZIP 패키징 중…`);
      try {
        const spec = lastSpec || (await getSpecs())[platSel.value];
        const cap = (spec && spec.count) ? spec.count : current.length;
        const filesToPack = current.slice(0, cap);
        const params = {
          platform: platSel.value,
          mode: "individual",
          remove_bg: "off",
          outline_px: 0,
          slots: JSON.stringify(filesToPack.map((_, i) => i)),
        };
        const data = await apiProcess(params, filesToPack);
        const mainExtra = spec && spec.main ? "&main_slot=0" : "";
        dlZip(data.job_id, mainExtra);
        const clipped = current.length > filesToPack.length ? ` (플랫폼 상한 ${cap}장 기준)` : "";
        setStatus(srvStatus, `✅ 납품 ZIP 생성 완료 (${data.items.length}장${clipped}) — 다운로드가 시작됩니다.`, "ok");
      } catch (e) {
        setStatus(srvStatus, "⚠️ ZIP 생성 실패: " + e.message, "err");
      } finally {
        srvZipBtn.disabled = !current.length;
        srvZipBtn.textContent = prevLabel;
      }
    });
  }

  if (srvFilterBar) {
    qsa(srvFilterBar, ".vf").forEach((btn) => btn.addEventListener("click", () => {
      qsa(srvFilterBar, ".vf").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      serverFilter = btn.dataset.filter || "all";
      renderServerTable();
    }));
  }
  if (srvRevalBtn) srvRevalBtn.addEventListener("click", () => { if (current.length) runServerValidate(current); });

  async function run(files) {
    const [{ spec, out }, validated] = await Promise.all([inspect(files), runServerValidate(files)]);
    items = out;
    render(spec);
    return { validated };
  }

  wireDropzone($("chkZone"), $("chkInput"), async (files) => {
    current = files; $("chkText").textContent = `${files.length}개 검사 중…`;
    await run(files); $("chkText").textContent = `${files.length}개 검사됨 — 다시 올리면 교체 (Ctrl+V로 추가)`;
  });
  platSel.addEventListener("change", () => { showChecklist(); if (current.length) run(current); });
  showChecklist();  // 진입 시 기본 플랫폼 체크리스트 표시
  $("chkReset").addEventListener("click", () => {
    items = []; current = []; grid.innerHTML = ""; box.hidden = true;
    $("chkPreviewImg").removeAttribute("src");  // 폰은 유지하고 스티커만 비움
    $("chkText").innerHTML = '검사할 이모티콘 PNG를 끌어놓거나 클릭 · <kbd class="kbd">Ctrl+V</kbd> 붙여넣기 (여러 장)';
    showChecklist();  // 체크리스트를 미검사 상태로 되돌림
    resetServerPanel();
  });
  qsa($("chatBgPicker"), ".cbp").forEach((chip) => chip.addEventListener("click", () => {
    qsa($("chatBgPicker"), ".cbp").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    setBg(chip.dataset.bg);
  }));
  if (themeToggle) {
    const THEME_BG_MAP = {
      "kakao-light": "#b2c7d9",
      "kakao-dark": "#191919",
      transparent: "checker",
    };
    qsa(themeToggle, "button").forEach((btn) => btn.addEventListener("click", () => {
      const theme = btn.dataset.theme || "transparent";
      const targetBg = THEME_BG_MAP[theme] || "checker";
      qsa($("chatBgPicker"), ".cbp").forEach((c) => c.classList.toggle("active", c.dataset.bg === targetBg));
      setBg(targetBg, theme);
    }));
  }

  // 다른 탭(도구 결과)에서 이미지를 검수로 원클릭 이관
  window.__sendToChecker = async (files, platform) => {
    const nav = document.querySelector('.nav-item[data-view="check"]');
    if (nav) nav.click();
    if (platform && [...platSel.options].some((o) => o.value === platform)) platSel.value = platform;
    current = files;
    $("chkText").textContent = `${files.length}개 검사 중…`;
    await run(files);
    $("chkText").textContent = `${files.length}개 검사됨 — 다시 올리면 교체 (Ctrl+V로 추가)`;
  };
  window.__checkerPaste = async (files) => {
    current = [...current, ...files];
    $("chkText").textContent = `${current.length}개 검사 중…`;
    await run(current);
    $("chkText").textContent = `${current.length}개 검사됨 (클립보드 추가됨) — 다시 올리면 교체`;
  };
})();

// ============================================================================
// 움직이는 변환 — 정적 이미지 → 모션 프리셋 반복 WebP (실시간 캔버스 FPS/루프 미리보기)
// ============================================================================
(function setupAnimate() {
  let file = null, blobUrl = null, srcImg = null, srcTrimmed = null, srcUrl = null;
  let loopMode = "infinite";  // infinite | once | pingpong
  let playing = true, frameIdx = 0, rafId = 0, lastTick = 0, accum = 0;
  const TOTAL_FRAMES = 16;
  const PINGPONG_FORWARD = Math.max(2, Math.min(Math.floor(TOTAL_FRAMES / 2) + 1, 13));  // 9 (0..8)
  const PINGPONG_SEQ = [
    ...Array.from({ length: PINGPONG_FORWARD }, (_, i) => i),
    ...Array.from({ length: Math.max(0, PINGPONG_FORWARD - 2) }, (_, i) => PINGPONG_FORWARD - 2 - i),
  ];  // 0..8 + 7..1 = 16 frames (emoticon/images.py animate() 와 동일)

  const zone = $("animZone"), input = $("animInput"), text = $("animText"), src = $("animSrcPreview");
  const motionSel = $("animMotion"), platSel = $("animPlatform"), fps = $("animFps"), fpsVal = $("animFpsVal");
  const loopToggle = $("animLoopMode"), timingInfo = $("animTimingInfo");
  const previewControls = $("animPreviewControls"), playToggle = $("animPlayToggle");
  const restartBtn = $("animRestartBtn"), frameCounter = $("animFrameCounter"), liveBg = $("animLiveBg");
  const runBtn = $("animRun"), dl = $("animDownload"), status = $("animStatus"), preview = $("animPreview");
  if (!zone) return;

  const LOOP_LABELS = { infinite: "무한 반복", once: "1회 재생", pingpong: "왕복 반복" };

  function trimTransparentCanvas(img) {  // prepare(raw_bytes, "off") 의 알파 트림과 동일하게 투명 여백 제거
    const rw = img.naturalWidth || img.width || 1;
    const rh = img.naturalHeight || img.height || 1;
    const s = Math.min(1, 1080 / Math.max(rw, rh));
    const sw = Math.max(1, Math.round(rw * s)), sh = Math.max(1, Math.round(rh * s));
    const full = document.createElement("canvas");
    full.width = sw; full.height = sh;
    const fctx = full.getContext("2d", { willReadFrequently: true });
    fctx.drawImage(img, 0, 0, sw, sh);
    const d = fctx.getImageData(0, 0, sw, sh).data;
    let x0 = sw, y0 = sh, x1 = -1, y1 = -1;
    for (let y = 0; y < sh; y++) {
      for (let x = 0; x < sw; x++) {
        if (d[(y * sw + x) * 4 + 3] > 0) {
          if (x < x0) x0 = x;
          if (x > x1) x1 = x;
          if (y < y0) y0 = y;
          if (y > y1) y1 = y;
        }
      }
    }
    if (x1 < 0) return full;
    const tw = x1 - x0 + 1, th = y1 - y0 + 1;
    const trimmed = document.createElement("canvas");
    trimmed.width = tw; trimmed.height = th;
    trimmed.getContext("2d").drawImage(full, x0, y0, tw, th, 0, 0, tw, th);
    return trimmed;
  }

  function currentFps() {
    return Math.max(4, Math.min(20, parseInt(fps.value, 10) || 12));
  }
  function updateTimingBadge() {
    const f = currentFps();
    const ms = Math.round(1000 / f);
    if (fpsVal) fpsVal.textContent = String(f);
    if (timingInfo) timingInfo.textContent = `${f} fps · ${ms}ms/프레임 · ${LOOP_LABELS[loopMode] || "무한 반복"}`;
  }

  let liveCanvas = null, liveCtx = null;
  function ensureLiveCanvas() {
    if (!liveCanvas) {
      liveCanvas = document.createElement("canvas");
      liveCanvas.id = "animLiveCanvas";
      liveCanvas.width = 260;
      liveCanvas.height = 260;
      liveCtx = liveCanvas.getContext("2d");
    }
    if (!preview.contains(liveCanvas)) {
      preview.innerHTML = "";
      preview.appendChild(liveCanvas);
    }
    if (previewControls) previewControls.classList.remove("hidden");
  }

  function drawMotionFrame(idx) {
    const drawable = srcTrimmed || srcImg;
    if (!drawable || !liveCanvas || !liveCtx) return;
    const cw = liveCanvas.width, ch = liveCanvas.height;
    liveCtx.clearRect(0, 0, cw, ch);
    const iw = drawable.naturalWidth || drawable.width || 1;
    const ih = drawable.naturalHeight || drawable.height || 1;
    const scale = Math.min((cw * 0.72) / iw, (ch * 0.72) / ih);
    const nw = Math.max(1, iw * scale), nh = Math.max(1, ih * scale);
    const t = loopMode === "pingpong"
      ? PINGPONG_SEQ[idx % PINGPONG_SEQ.length] / (PINGPONG_FORWARD - 1)
      : idx / TOTAL_FRAMES;
    const motion = (motionSel && motionSel.value) || "bounce";

    liveCtx.save();
    liveCtx.translate(cw / 2, ch / 2);
    if (motion === "shake") {
      liveCtx.translate(Math.sin(t * 4 * Math.PI) * cw * 0.05, 0);
    } else if (motion === "pulse") {
      const s = 1 + Math.sin(t * 2 * Math.PI) * 0.08;
      liveCtx.scale(s, s);
    } else if (motion === "spin") {
      liveCtx.rotate(-t * 2 * Math.PI);
    } else if (motion === "wobble") {
      liveCtx.rotate((-Math.sin(t * 2 * Math.PI) * 9 * Math.PI) / 180);
    } else if (motion === "fade") {
      liveCtx.globalAlpha = 0.35 + 0.65 * Math.abs(Math.sin(t * Math.PI));
    } else {
      liveCtx.translate(0, -Math.abs(Math.sin(t * 2 * Math.PI)) * ch * 0.10);
    }
    liveCtx.drawImage(drawable, -nw / 2, -nh / 2, nw, nh);
    liveCtx.restore();
    if (frameCounter) frameCounter.textContent = `${idx + 1} / ${TOTAL_FRAMES}`;
  }

  function stopLiveLoop() {
    if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
  }
  function syncPlayButton() {
    if (playToggle) playToggle.textContent = playing ? "⏸ 일시정지" : "▶ 재생";
  }
  function advanceFrame() {
    if (loopMode === "once") {
      if (frameIdx < TOTAL_FRAMES - 1) {
        frameIdx += 1;
      } else {
        playing = false;
        accum = 0;
        syncPlayButton();
      }
    } else {
      frameIdx = (frameIdx + 1) % TOTAL_FRAMES;
    }
  }
  function tick(now) {
    if (!srcImg) { stopLiveLoop(); return; }
    const frameMs = 1000 / currentFps();
    if (!lastTick) lastTick = now;
    const dt = Math.max(0, now - lastTick);
    lastTick = now;
    if (playing) {
      accum = Math.min(accum + dt, frameMs * 4);
      let advanced = false;
      while (accum >= frameMs && playing) {
        accum -= frameMs;
        advanceFrame();
        advanced = true;
      }
      if (advanced) drawMotionFrame(frameIdx);
    } else {
      accum = 0;
    }
    rafId = requestAnimationFrame(tick);
  }

  function startLivePreview({ reset = false } = {}) {
    if (!srcImg) return;
    ensureLiveCanvas();
    if (reset) { frameIdx = 0; playing = true; accum = 0; lastTick = 0; syncPlayButton(); }
    else { accum = Math.min(accum, 1000 / currentFps()); }
    drawMotionFrame(frameIdx);
    if (!rafId) rafId = requestAnimationFrame(tick);
  }

  (async () => {
    try {
      const m = await (await fetch("/api/motions")).json();
      Object.entries(m).forEach(([k, v]) => { const o = document.createElement("option"); o.value = k; o.textContent = v; motionSel.appendChild(o); });
    } catch { /* 모션 로드 실패해도 기본 bounce */ }
  })();

  updateTimingBadge();
  fps.addEventListener("input", () => {
    updateTimingBadge();
    if (srcImg) startLivePreview({ reset: false });
  });
  if (motionSel) {
    motionSel.addEventListener("change", () => {
      if (srcImg) startLivePreview({ reset: true });
    });
  }
  if (loopToggle) {
    qsa(loopToggle, "button").forEach((btn) => btn.addEventListener("click", () => {
      qsa(loopToggle, "button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      loopMode = btn.dataset.loopMode || "infinite";
      updateTimingBadge();
      if (srcImg) startLivePreview({ reset: true });
    }));
  }
  if (playToggle) {
    playToggle.addEventListener("click", () => {
      if (!srcImg) return;
      if (!playing && loopMode === "once" && frameIdx >= TOTAL_FRAMES - 1) {
        frameIdx = 0;
      }
      playing = !playing;
      syncPlayButton();
      lastTick = 0;
      accum = 0;
      if (playing && !rafId) rafId = requestAnimationFrame(tick);
    });
  }
  if (restartBtn) {
    restartBtn.addEventListener("click", () => {
      if (!srcImg) return;
      startLivePreview({ reset: true });
    });
  }
  if (liveBg) {
    qsa(liveBg, ".chip").forEach((chip) => chip.addEventListener("click", () => {
      qsa(liveBg, ".chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      preview.classList.remove("live-checker", "live-light", "live-dark");
      preview.classList.add("live-" + chip.dataset.bg);
    }));
  }

  const setAnimFile = (f) => {
    file = f;
    if (srcUrl) URL.revokeObjectURL(srcUrl);
    srcUrl = URL.createObjectURL(file);
    src.src = srcUrl;
    src.hidden = false;
    text.textContent = file.name;
    runBtn.disabled = false;
    dl.hidden = true;
    loadImage(srcUrl).then((img) => {
      srcImg = img;
      srcTrimmed = trimTransparentCanvas(img);
      startLivePreview({ reset: true });
      setStatus(status, "▶️ 실시간 캔버스 미리보기 재생 중 — FPS·반복 모드를 조절해 보세요.");
    }).catch(() => {});
  };
  wireDropzone(zone, input, (files) => setAnimFile(files[0]));
  window.__animPaste = (files) => {
    setAnimFile(files[0]);
    setStatus(status, "📋 클립보드 이미지를 불러왔습니다.", "ok");
  };
  runBtn.addEventListener("click", async () => {
    if (!file) return;
    runBtn.disabled = true; setStatus(status, "WebP 생성 중…");
    const fd = new FormData();
    fd.append("file", file);
    fd.append("motion", motionSel.value || "bounce");
    fd.append("platform", platSel.value);
    fd.append("fps", String(currentFps()));
    fd.append("loop", loopMode === "once" ? "1" : "0");
    fd.append("pingpong", loopMode === "pingpong" ? "true" : "false");
    try {
      const res = await fetch("/api/animate", { method: "POST", body: fd });
      if (!res.ok) { const e = await res.json().catch(() => ({})); throw new Error(e.detail || "생성 실패"); }
      const blob = await res.blob();
      if (blobUrl) URL.revokeObjectURL(blobUrl);
      blobUrl = URL.createObjectURL(blob);
      stopLiveLoop();
      if (previewControls) previewControls.classList.add("hidden");
      preview.innerHTML = `<img src="${blobUrl}" alt="animated" style="max-height:260px" />`;
      dl.href = blobUrl; dl.hidden = false;
      setStatus(status, `✅ WebP 생성 완료 (${currentFps()}fps · ${LOOP_LABELS[loopMode]}) — 다운로드하거나 설정을 바꿔 다시 미리보세요`, "ok");
    } catch (e) { setStatus(status, "⚠️ " + e.message, "err"); }
    finally { runBtn.disabled = false; }
  });
})();

// 인스타툰: 스토리 → 컷 분할 + 프롬프트, 업로드 컷 → 4:5 캐러셀
(function setupToon() {
  const splitBtn = $("toonSplit"), storyEl = $("toonStory"), charEl = $("toonChar");
  const styleCards = $("toonStyleCards"), panelsR = $("toonPanels"), panelsVal = $("toonPanelsVal");
  const out = $("toonPanels_out"), storyStatus = $("toonStoryStatus");
  const zone = $("toonZone"), input = $("toonInput"), zoneText = $("toonZoneText");
  const bubble = $("toonBubble"), layoutSel = $("toonLayout"), composeBtn = $("toonCompose"), slidesEl = $("toonSlides");
  const dl = $("toonDownload"), composeStatus = $("toonComposeStatus");
  if (!splitBtn) return;
  let files = [], jobId = "", selStyle = "";  // 화풍은 예시 카드로 선택 (기본: 원본 유지)

  qsa(styleCards, ".style-card").forEach((card) => card.addEventListener("click", () => {
    qsa(styleCards, ".style-card").forEach((c) => c.classList.remove("active"));
    card.classList.add("active");
    selStyle = card.dataset.style;
  }));
  panelsR.addEventListener("input", () => (panelsVal.textContent = panelsR.value));

  function copyBtn(label, text, cls) {
    const b = document.createElement("button");
    b.className = cls; b.textContent = label;
    b.addEventListener("click", () => copyToBtn(b, text, { back: label }));
    return b;
  }
  function renderPanels(list) {
    out.innerHTML = "";
    list.forEach((p) => {
      const card = document.createElement("div"); card.className = "toon-panel";
      const head = document.createElement("div"); head.className = "tp-head"; head.textContent = `컷 ${p.index}`;
      card.appendChild(head);
      const dlg = document.createElement("div"); dlg.className = "tp-dlg" + (p.dialogue ? "" : " muted");
      if (p.dialogue) { dlg.append("💬 " + p.dialogue + " ", copyBtn("대사 복사", p.dialogue, "mini")); }
      else dlg.textContent = "대사 없음";
      card.appendChild(dlg);
      const pre = document.createElement("pre"); pre.className = "tp-prompt"; pre.textContent = p.prompt;
      card.appendChild(pre);
      card.appendChild(copyBtn("프롬프트 복사", p.prompt, "btn sm"));
      out.appendChild(card);
    });
  }

  splitBtn.addEventListener("click", async () => {
    const story = storyEl.value.trim();
    if (!story) { setStatus(storyStatus, "⚠️ 이야기를 입력해주세요.", "err"); return; }
    splitBtn.disabled = true; setStatus(storyStatus, "AI가 컷을 나누는 중…");
    // 캐릭터: 입력 텍스트 우선, 없으면 '스케치로 세트 만들기'에서 분석한 캐릭터 DNA 재사용
    const charText = charEl.value.trim();
    const character = charText || (CS.pack && CS.pack.character) || null;
    const body = { story, character, style: selStyle || CS.style || "", panels: +panelsR.value };
    if (CS.props && CS.props.length) body.props = CS.props;
    try {
      const data = await postJSON("/api/toon/story", body, "컷 분할 실패");
      renderPanels(data.panels);
      if (window.__recordWork) {
        const shortStory = story.length > 36 ? story.slice(0, 36) + "…" : story;
        const allPrompts = (data.panels || []).map((p) => `[컷 ${p.index}]${p.dialogue ? ` 대사: ${p.dialogue}` : ""}\n${p.prompt}`).join("\n\n");
        window.__recordWork({
          mode: "toon",
          platform: "toon",
          title: shortStory,
          summary: `${data.count}컷 인스타툰 스토리보드` + (selStyle ? ` · 화풍 ${selStyle}` : ""),
          promptText: allPrompts,
          payload: { story, charText, style: selStyle || "", panelsCount: +panelsR.value, panels: data.panels || [] },
        });
      }
      setStatus(storyStatus, `✅ ${data.count}컷 완성 — 컷별 프롬프트를 복사해 무료 웹에서 그림을 만드세요`, "ok");
    } catch (e) { setStatus(storyStatus, "⚠️ " + e.message, "err"); }
    finally { splitBtn.disabled = false; }
  });

  wireDropzone(zone, input, (fl) => {
    files = [...fl].slice(0, 12);
    zoneText.textContent = `${files.length}장 선택됨`;
    composeBtn.disabled = files.length === 0;
  });
  composeBtn.addEventListener("click", async () => {
    if (!files.length) return;
    composeBtn.disabled = true; setStatus(composeStatus, "캐러셀 합성 중…");
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("bubble", bubble.checked ? "on" : "off");
    const [lay, wh] = layoutSel.value.split("|");  // "grid4|1080x1350"
    fd.append("layout", lay);
    fd.append("canvas", wh || "1080x1350");
    try {
      const res = await fetch("/api/toon/compose", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "합성 실패");
      jobId = data.job_id;
      slidesEl.innerHTML = data.items.map((it, i) => `<figure class="ts-slide"><img src="${it.preview}" alt="컷 ${i + 1}" /><figcaption>${i + 1}</figcaption></figure>`).join("");
      dl.hidden = false;
      setStatus(composeStatus, `✅ ${data.count}장 완성 — 순서대로 인스타 캐러셀에 올리세요`, "ok");
    } catch (e) { setStatus(composeStatus, "⚠️ " + e.message, "err"); }
    finally { composeBtn.disabled = false; }
  });
  dl.addEventListener("click", (e) => { e.preventDefault(); dlZip(jobId); });
  window.__restoreToonWork = (payload) => {
    if (!payload) return;
    storyEl.value = payload.story || "";
    charEl.value = payload.charText || "";
    selStyle = payload.style || "";
    qsa(styleCards, ".style-card").forEach((c) => c.classList.toggle("active", c.dataset.style === selStyle));
    if (payload.panelsCount) {
      panelsR.value = String(payload.panelsCount);
      panelsVal.textContent = String(payload.panelsCount);
    }
    if (Array.isArray(payload.panels) && payload.panels.length) {
      renderPanels(payload.panels);
      setStatus(storyStatus, `📂 저장된 ${payload.panels.length}컷 인스타툰 작업을 복원했습니다.`, "ok");
    }
    showView("toon");
  };
})();

// 이미지 만들기: 주제 + 예술 화풍 → 단일 이미지 프롬프트
(function setupArtImg() {
  const gen = $("artGen");
  if (!gen) return;
  const subj = $("artSubject"), det = $("artDetails"), cards = $("artStyleCards"), out = $("artOut"), status = $("artStatus");
  let sel = "";  // 기본: 사실적(화풍 지정 없음)
  qsa(cards, ".style-card").forEach((c) => c.addEventListener("click", () => {
    qsa(cards, ".style-card").forEach((x) => x.classList.remove("active"));
    c.classList.add("active");
    sel = c.dataset.style;
  }));
  gen.addEventListener("click", async () => {
    const s = subj.value.trim();
    if (!s) { setStatus(status, "⚠️ 무엇을 그릴지 입력해주세요.", "err"); return; }
    gen.disabled = true; setStatus(status, "만드는 중…");
    try {
      const d = await postJSON("/api/image-prompt", { subject: s, style: sel, details: det.value.trim() }, "실패");
      out.innerHTML = "";
      const pre = document.createElement("pre"); pre.className = "tp-prompt"; pre.textContent = d.prompt;
      const b = document.createElement("button"); b.className = "btn sm"; b.textContent = "프롬프트 복사";
      b.addEventListener("click", () => copyToBtn(b, d.prompt, { back: "프롬프트 복사" }));
      out.append(pre, b);
      if (window.__recordWork) {
        const shortSubj = s.length > 36 ? s.slice(0, 36) + "…" : s;
        window.__recordWork({
          mode: "artimg",
          platform: "artimg",
          title: shortSubj,
          summary: `${sel || "사실적"} · 단일 이미지 프롬프트`,
          promptText: d.prompt || "",
          payload: { subject: s, style: sel, details: det.value.trim(), prompt: d.prompt || "" },
        });
      }
      setStatus(status, "✅ 완성 — 복사해서 무료 웹(ChatGPT/Gemini)에 붙여넣으세요", "ok");
    } catch (e) { setStatus(status, "⚠️ " + e.message, "err"); }
    finally { gen.disabled = false; }
  });
  window.__restoreArtWork = (payload) => {
    if (!payload) return;
    subj.value = payload.subject || "";
    det.value = payload.details || "";
    sel = payload.style || "";
    qsa(cards, ".style-card").forEach((c) => c.classList.toggle("active", c.dataset.style === sel));
    if (payload.prompt) {
      out.innerHTML = "";
      const pre = document.createElement("pre"); pre.className = "tp-prompt"; pre.textContent = payload.prompt;
      const b = document.createElement("button"); b.className = "btn sm"; b.textContent = "프롬프트 복사";
      b.addEventListener("click", () => copyToBtn(b, payload.prompt, { back: "프롬프트 복사" }));
      out.append(pre, b);
      setStatus(status, "📂 저장된 이미지 프롬프트를 복원했습니다.", "ok");
    }
    showView("artimg");
  };
})();

// 문의·피드백: 서버 파일에 접수 (유형·내용 필수, 이메일 선택·도메인 드롭다운)
(function setupFeedback() {
  const send = $("fbSend");
  if (!send) return;
  const msg = $("fbMessage"), status = $("fbStatus");
  const local = $("fbEmailLocal"), domain = $("fbEmailDomain"), dsel = $("fbEmailSelect");
  // 도메인 선택 → 입력칸 채우고 잠금 / "직접 입력" → 비우고 편집 가능
  dsel.addEventListener("change", () => {
    if (dsel.value) { domain.value = dsel.value; domain.readOnly = true; }
    else { domain.value = ""; domain.readOnly = false; domain.focus(); }
  });
  const email = () => {
    const l = local.value.trim(), d = domain.value.trim();
    return l && d ? `${l}@${d}` : "";
  };
  const refresh = () => { send.disabled = !msg.value.trim(); };  // 내용 필수(유형은 기본 선택됨)
  msg.addEventListener("input", refresh); refresh();

  send.addEventListener("click", async () => {
    const message = msg.value.trim();
    if (!message) { setStatus(status, "⚠️ 내용을 입력해주세요.", "err"); return; }
    const picked = document.querySelector('input[name="fbtype"]:checked');
    send.disabled = true; setStatus(status, "보내는 중…");
    try {
      const d = await postJSON("/api/feedback", { type: picked ? picked.value : "기타", message, email: email() }, "접수 실패");
      msg.value = ""; local.value = ""; domain.value = ""; dsel.value = ""; domain.readOnly = false;
      refresh();
      setStatus(status, "✅ 접수됐어요. 소중한 의견 감사합니다!", "ok");
    } catch (e) { setStatus(status, "⚠️ " + e.message, "err"); }
    finally { refresh(); }
  });
})();

// PWA: 서비스워커 등록(홈 화면 설치·오프라인 앱 셸)
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}

// 운영 대시보드: ADMIN_KEY로 사용량·문의 조회
(function setupAdmin() {
  const load = $("adminLoad");
  if (!load) return;
  const key = $("adminKey"), status = $("adminStatus"), stats = $("adminStats"), fb = $("adminFeedback");
  load.addEventListener("click", async () => {
    const k = key.value.trim();
    if (!k) { setStatus(status, "⚠️ 관리자 키를 입력하세요.", "err"); return; }
    load.disabled = true; setStatus(status, "불러오는 중…");
    try {
      const q = "?key=" + encodeURIComponent(k);
      const get = (u) => fetch(u).then((r) => (r.ok ? r.json() : Promise.reject(new Error("인증 실패 또는 오류"))));
      const [s, f] = await Promise.all([get("/api/admin/stats" + q), get("/api/admin/feedback" + q)]);
      stats.innerHTML = '<div class="stat-cards">'
        + `<div class="stat"><b>${s.feedback_count}</b><span>문의</span></div>`
        + `<div class="stat"><b>${s.jobs_active}</b><span>진행 job</span></div>`
        + Object.entries(s.usage).map(([n, v]) => `<div class="stat"><b>${v}</b><span>${esc(n)}</span></div>`).join("")
        + "</div>";
      fb.innerHTML = "<h3>문의 내역</h3>" + (f.items.length
        ? f.items.map((it) => `<div class="fb-item"><span class="fb-meta">${esc(it.ts)} · ${esc(it.type)}${it.email ? " · " + esc(it.email) : ""}</span><p>${esc(it.message)}</p></div>`).join("")
        : "<p class='hint'>문의 없음</p>");
      setStatus(status, "✅ 불러왔어요", "ok");
    } catch (e) { stats.innerHTML = ""; fb.innerHTML = ""; setStatus(status, "⚠️ " + e.message, "err"); }
    finally { load.disabled = false; }
  });
})();

// 온보딩 투어: 첫 방문 자동 표시 + 홈 "둘러보기"로 재실행
(function setupTour() {
  const modal = $("tourModal");
  if (!modal) return;
  const slides = qsa($("tourSlides"), ".tour-slide"), dotsBox = $("tourDots");
  const prev = $("tourPrev"), next = $("tourNext"), close = $("tourClose"), open = $("tourOpen");
  slides.forEach(() => dotsBox.appendChild(document.createElement("span")));
  const dots = qsa(dotsBox, "span");
  let i = 0;
  const show = (n) => {
    i = Math.max(0, Math.min(n, slides.length - 1));
    slides.forEach((s, k) => s.classList.toggle("active", k === i));
    dots.forEach((d, k) => d.classList.toggle("on", k === i));
    prev.style.visibility = i === 0 ? "hidden" : "visible";
    next.textContent = i === slides.length - 1 ? "시작하기 🚀" : "다음";
  };
  const openTour = () => { show(0); modal.classList.remove("hidden"); };
  const closeTour = () => { modal.classList.add("hidden"); try { localStorage.setItem("tourSeen", "1"); } catch { /* noop */ } };
  prev.addEventListener("click", () => show(i - 1));
  next.addEventListener("click", () => (i === slides.length - 1 ? closeTour() : show(i + 1)));
  close.addEventListener("click", closeTour);
  modal.addEventListener("click", (e) => { if (e.target === modal) closeTour(); });
  if (open) open.addEventListener("click", openTour);
  try { if (!localStorage.getItem("tourSeen")) openTour(); } catch { /* noop */ }
})();

// ============================================================================
// 전역 클립보드 이미지 붙여넣기 (Ctrl+V / Cmd+V)
// ============================================================================
(function setupClipboardPaste() {
  document.addEventListener("paste", (e) => {
    const cd = e.clipboardData;
    if (!cd || !cd.items) return;
    const rawImages = [];
    for (let i = 0; i < cd.items.length; i++) {
      const item = cd.items[i];
      if (item.kind === "file" && item.type && item.type.startsWith("image/")) {
        const f = item.getAsFile();
        if (f) rawImages.push(f);
      }
    }
    if (!rawImages.length) return;
    const activeView = document.querySelector(".view:not(.hidden)");
    if (!activeView) return;
    const ts = new Date().toISOString().replace(/[-:T.Z]/g, "").slice(0, 14);
    const files = rawImages.map((f, idx) => {
      const ext = (f.type.split("/")[1] || "png").replace("jpeg", "jpg");
      const name = f.name && f.name !== "image.png" ? f.name : `clipboard-${ts}-${idx + 1}.${ext}`;
      return new File([f], name, { type: f.type || "image/png" });
    });
    const vid = activeView.id;
    if (window.__toolPaste && window.__toolPaste[vid]) {
      e.preventDefault();
      window.__toolPaste[vid](files);
    } else if (vid === "view-check" && window.__checkerPaste) {
      e.preventDefault();
      window.__checkerPaste(files);
    } else if (vid === "view-create" && window.__createPaste) {
      e.preventDefault();
      window.__createPaste(files);
    } else if (vid === "view-animate" && window.__animPaste) {
      e.preventDefault();
      window.__animPaste(files);
    }
  });
})();

// ============================================================================
// 내 작업 (최근 작업 히스토리 · localStorage: emoticon_studio_history_v1)
// ============================================================================
(function setupMyWorkHistory() {
  const STORAGE_KEY = "emoticon_studio_history_v1";
  const MAX_ITEMS = 20;
  const MY_WORK_BACKUP_SCHEMA = "emoticon-studio-my-work";
  const MY_WORK_BACKUP_VERSION = 1;
  const MY_WORK_BACKUP_MAX_BYTES = 5 * 1024 * 1024;
  const ALLOWED_MODES = new Set(["prompt", "toon", "artimg", "validate"]);
  const SAFE_IMAGE_DATA_URL_RE = /^data:image\/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$/i;
  const UNSAFE_URL_KEY_RE = /(thumb|thumbnail|preview|src|url|avatar)/i;
  const DANGEROUS_SCHEME_RE = /^\s*(?:javascript|vbscript|data:text\/html|data:image\/svg\+xml)/i;

  const openBtn = $("myWorkOpen"), countBadge = $("myWorkCount");
  const modal = $("myWorkModal"), closeBtn = $("myWorkClose"), clearBtn = $("myWorkClearBtn");
  const exportBtn = $("myWorkExportBtn"), importBtn = $("myWorkImportBtn"), importInput = $("myWorkImportInput");
  const toastEl = $("myWorkToast");
  const totalEl = $("myWorkTotal"), filterBar = $("myWorkFilter"), listEl = $("myWorkList");
  if (!openBtn || !modal || !listEl) return;

  let toastTimer = null;
  function showMyWorkToast(msg, cls = "ok") {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.className = "mywork-toast" + (cls ? " " + cls : "");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.classList.add("hidden");
    }, 3600);
  }

  function isSafeThumbnailUrl(url) {
    if (typeof url !== "string") return false;
    const trimmed = url.trim();
    if (!trimmed || trimmed.length > 2 * 1024 * 1024) return false;
    return SAFE_IMAGE_DATA_URL_RE.test(trimmed);
  }

  function sanitizePayload(value, depth = 0) {
    if (depth > 6 || value === null || value === undefined) return null;
    if (typeof value === "boolean") return value;
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    if (typeof value === "string") {
      if (DANGEROUS_SCHEME_RE.test(value)) return "";
      return value.slice(0, 20000);
    }
    if (Array.isArray(value)) {
      return value.slice(0, 200).map((v) => sanitizePayload(v, depth + 1));
    }
    if (typeof value === "object") {
      const out = {};
      for (const [k, v] of Object.entries(value)) {
        if (k === "__proto__" || k === "constructor" || k === "prototype") continue;
        if (UNSAFE_URL_KEY_RE.test(k) && typeof v === "string") {
          if (isSafeThumbnailUrl(v)) out[k] = v.trim();
          continue;
        }
        out[k] = sanitizePayload(v, depth + 1);
      }
      return out;
    }
    return null;
  }

  function sanitizeBackupItem(raw) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
    const id = typeof raw.id === "string" ? raw.id.trim() : "";
    if (!id || id.length > 128) return null;
    if (typeof raw.ts !== "number" || !Number.isFinite(raw.ts) || raw.ts <= 0) return null;
    const mode = typeof raw.mode === "string" ? raw.mode.trim() : "";
    if (!ALLOWED_MODES.has(mode)) return null;

    const item = {
      id,
      ts: Math.floor(raw.ts),
      mode,
      platform: typeof raw.platform === "string" ? raw.platform.trim().slice(0, 64) : "",
      title: typeof raw.title === "string" ? raw.title.trim().slice(0, 120) : "",
      summary: typeof raw.summary === "string" ? raw.summary.trim().slice(0, 240) : "",
      promptText: typeof raw.promptText === "string" ? raw.promptText.slice(0, 20000) : "",
      payload: raw.payload && typeof raw.payload === "object" && !Array.isArray(raw.payload)
        ? sanitizePayload(raw.payload)
        : null,
    };

    const rawThumb = typeof raw.thumbnail === "string" ? raw.thumbnail : (typeof raw.thumb === "string" ? raw.thumb : "");
    if (rawThumb && isSafeThumbnailUrl(rawThumb)) {
      item.thumbnail = rawThumb.trim();
    }
    return item;
  }

  function parseMyWorkBackupPayload(parsed) {
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("지원하지 않는 백업 파일 형식입니다.");
    }
    if (parsed.schema !== MY_WORK_BACKUP_SCHEMA) {
      throw new Error("이모티콘 스튜디오 백업 파일(schema)이 아닙니다.");
    }
    if (parsed.version !== MY_WORK_BACKUP_VERSION) {
      throw new Error(`지원하지 않는 백업 버전입니다 (v${parsed.version}).`);
    }
    if (!Array.isArray(parsed.items)) {
      throw new Error("백업 파일의 작업 목록(items)이 올바르지 않습니다.");
    }
    if (!parsed.items.length) {
      throw new Error("백업 파일에 저장된 작업이 없습니다.");
    }
    const items = [];
    let skipped = 0;
    for (const raw of parsed.items) {
      const clean = sanitizeBackupItem(raw);
      if (clean) items.push(clean);
      else skipped += 1;
    }
    if (!items.length) {
      throw new Error("복원할 수 있는 유효한 작업 항목이 없습니다.");
    }
    return { items, skipped };
  }

  function exportMyWorkBackup() {
    const items = loadHistory();
    if (!items.length) {
      showMyWorkToast("⚠️ 백업할 작업이 없습니다.", "err");
      return false;
    }
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    const ymd = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}`;
    const filename = `emoticon-studio-backup-${ymd}.json`;
    const payload = {
      schema: MY_WORK_BACKUP_SCHEMA,
      version: MY_WORK_BACKUP_VERSION,
      exported_at: now.toISOString(),
      items,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showMyWorkToast(`💾 ${items.length}건 백업 저장 완료 (${filename})`, "ok");
    return true;
  }

  async function importMyWorkBackup(file) {
    if (!file) return false;
    if (typeof file.size === "number" && file.size > MY_WORK_BACKUP_MAX_BYTES) {
      showMyWorkToast("⚠️ 백업 파일 크기는 최대 5MB까지 지원합니다.", "err");
      return false;
    }
    let parsed;
    try {
      const text = await file.text();
      parsed = JSON.parse(text);
    } catch {
      showMyWorkToast("⚠️ 올바른 JSON 파일이 아닙니다.", "err");
      return false;
    }
    let result;
    try {
      result = parseMyWorkBackupPayload(parsed);
    } catch (e) {
      showMyWorkToast(`⚠️ ${e.message || "백업 파일 검증에 실패했습니다."}`, "err");
      return false;
    }

    const existing = loadHistory();
    const byId = new Map();
    existing.forEach((it) => byId.set(it.id, it));

    let restoredCount = 0;
    result.items.forEach((it) => {
      const prev = byId.get(it.id);
      if (!prev || it.ts >= prev.ts) {
        byId.set(it.id, it);
      }
      restoredCount += 1;
    });

    const merged = [...byId.values()]
      .sort((a, b) => b.ts - a.ts)
      .slice(0, MAX_ITEMS);

    if (!saveHistory(merged)) {
      showMyWorkToast("⚠️ 브라우저 저장 공간이 부족해 복원에 실패했습니다.", "err");
      return false;
    }
    renderList();
    const skipNote = result.skipped ? ` · 형식 오류 ${result.skipped}건 제외` : "";
    showMyWorkToast(`✅ ${restoredCount}건 복원 완료 (현재 ${merged.length}건 보관${skipNote})`, "ok");
    return true;
  }

  const MODE_META = {
    prompt: { label: "✨ 프롬프트", cls: "mode-prompt" },
    toon: { label: "📖 인스타툰", cls: "mode-toon" },
    artimg: { label: "🖼️ 이미지", cls: "mode-artimg" },
    validate: { label: "🔍 규격 검수", cls: "mode-validate" },
  };
  const PLAT_LABELS = {
    kakao_static: "카톡 고정콘",
    kakao_animated: "카톡 움직이는",
    kakao_big: "카톡 큰",
    mini_static: "카톡 미니콘",
    naver_ogq: "네이버 OGQ",
    line_sticker: "라인 스티커",
    line_emoji: "라인 이모티콘",
    slack: "슬랙",
    telegram: "텔레그램",
    canva: "캔바",
    toon: "인스타툰",
    artimg: "단일 이미지",
  };
  let activeFilter = "all";

  function loadHistory() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) return [];
      return parsed.filter((it) => it && typeof it === "object" && typeof it.id === "string" && typeof it.ts === "number");
    } catch {
      return [];
    }
  }

  function saveHistory(list) {
    const trimmed = list.slice(0, MAX_ITEMS);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed));
      return true;
    } catch {
      // QuotaExceededError 등 발생 시 오래된 항목을 줄이고 payload를 경량화해 재시도
      const compact = trimmed.map((it) => ({
        ...it,
        promptText: typeof it.promptText === "string" ? it.promptText.slice(0, 6000) : "",
        payload: it.mode === "prompt" && it.payload
          ? { platform: it.payload.platform, style: it.payload.style, props: it.payload.props, situations: it.payload.situations }
          : it.payload,
      }));
      for (let len = compact.length; len >= 1; len = Math.floor(len / 2)) {
        try {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(compact.slice(0, len)));
          return true;
        } catch { /* 더 줄여서 재시도 */ }
      }
      return false;
    }
  }

  function formatTime(ts) {
    try {
      const d = new Date(ts);
      const pad = (n) => String(n).padStart(2, "0");
      return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
    } catch {
      return "";
    }
  }

  function updateBadges(list) {
    const n = list.length;
    if (countBadge) {
      countBadge.textContent = String(n);
      countBadge.classList.toggle("empty", n === 0);
    }
    if (totalEl) totalEl.textContent = `${n}건`;
    if (clearBtn) clearBtn.disabled = n === 0;
    if (exportBtn) exportBtn.disabled = n === 0;
  }

  function restoreWork(item) {
    closeModal();
    if (item.mode === "prompt" && item.payload && item.payload.pack && window.__restorePromptWork) {
      window.__restorePromptWork(item.payload);
      return;
    }
    if (item.mode === "toon" && item.payload && window.__restoreToonWork) {
      window.__restoreToonWork(item.payload);
      return;
    }
    if (item.mode === "artimg" && item.payload && window.__restoreArtWork) {
      window.__restoreArtWork(item.payload);
      return;
    }
    if (item.mode === "validate") {
      showView("check");
      const platSel = $("chkPlatform");
      const targetPlat = (item.payload && item.payload.platform) || item.platform;
      if (platSel && targetPlat && [...platSel.options].some((o) => o.value === targetPlat)) {
        platSel.value = targetPlat;
        platSel.dispatchEvent(new Event("change"));
      }
      return;
    }
    // 경량화된 prompt 스냅샷 폴백: 뷰 이동 + 상황 복원
    if (item.mode === "prompt") {
      showView("create");
      if (item.payload && item.payload.situations) $("situations").value = item.payload.situations;
    }
  }

  function renderList() {
    const all = loadHistory();
    updateBadges(all);
    const filtered = activeFilter === "all" ? all : all.filter((it) => it.mode === activeFilter);
    listEl.innerHTML = "";
    if (!filtered.length) {
      listEl.innerHTML =
        `<div class="mw-empty">` +
          `<div class="mw-empty-ico">📂</div>` +
          (all.length
            ? `<p>선택한 유형의 저장된 작업이 없습니다.</p>`
            : `<p>아직 저장된 작업이 없습니다.<br/>프롬프트 생성, 인스타툰 컷 분할, 서버 규격 검수를 실행하면 자동으로 기록됩니다.</p>`) +
        `</div>`;
      return;
    }
    filtered.forEach((item) => {
      const meta = MODE_META[item.mode] || { label: item.mode || "작업", cls: "" };
      const platText = PLAT_LABELS[item.platform] || item.platform || "";
      const card = document.createElement("article");
      card.className = "mw-card";
      const valBadge = item.mode === "validate" && item.payload && item.payload.overallStatus
        ? `<span class="vbadge ${esc(item.payload.overallStatus)}">${esc(item.payload.statusLabel || item.payload.overallStatus.toUpperCase())}</span>`
        : "";
      card.innerHTML =
        `<div class="mw-meta">` +
          `<span class="mw-mode ${esc(meta.cls)}">${esc(meta.label)}</span>` +
          (platText ? `<span class="mw-plat">${esc(platText)}</span>` : "") +
          `<span class="mw-time">${esc(formatTime(item.ts))}</span>` +
        `</div>` +
        `<div class="mw-title">${esc(item.title || "제목 없음")}</div>` +
        `<div class="mw-summary">${valBadge}<span>${esc(item.summary || "")}</span></div>` +
        `<div class="mw-actions"></div>`;

      if (item.thumbnail && isSafeThumbnailUrl(item.thumbnail)) {
        const thumbImg = document.createElement("img");
        thumbImg.className = "mw-thumb";
        thumbImg.src = item.thumbnail;
        thumbImg.alt = item.title || "작업 썸네일";
        qs(card, ".mw-summary").prepend(thumbImg);
      }

      const actions = qs(card, ".mw-actions");
      const restoreBtn = document.createElement("button");
      restoreBtn.type = "button";
      restoreBtn.className = "btn sm primary";
      restoreBtn.textContent = item.mode === "validate" ? "🔍 검수 화면 열기" : "↩️ 복원";
      restoreBtn.addEventListener("click", () => restoreWork(item));
      actions.appendChild(restoreBtn);

      if (item.promptText) {
        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "btn sm";
        copyBtn.textContent = "📋 프롬프트 복사";
        copyBtn.addEventListener("click", () => copyToBtn(copyBtn, item.promptText, { done: "✅ 복사됨!", back: "📋 프롬프트 복사", ms: 1400 }));
        actions.appendChild(copyBtn);
      }

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn sm ghost mw-del";
      delBtn.textContent = "삭제";
      delBtn.addEventListener("click", () => {
        const next = loadHistory().filter((x) => x.id !== item.id);
        saveHistory(next);
        renderList();
      });
      actions.appendChild(delBtn);

      listEl.appendChild(card);
    });
  }

  function openModal() {
    renderList();
    modal.classList.remove("hidden");
  }
  function closeModal() {
    modal.classList.add("hidden");
    if (toastEl) toastEl.classList.add("hidden");
  }

  openBtn.addEventListener("click", openModal);
  if (closeBtn) closeBtn.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !modal.classList.contains("hidden")) closeModal();
  });

  if (exportBtn) {
    exportBtn.addEventListener("click", () => {
      exportMyWorkBackup();
    });
  }

  if (importBtn && importInput) {
    importBtn.addEventListener("click", () => {
      importInput.value = "";
      importInput.click();
    });
    importInput.addEventListener("change", async () => {
      const file = importInput.files && importInput.files[0];
      try {
        if (file) await importMyWorkBackup(file);
      } finally {
        importInput.value = "";
      }
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      if (!loadHistory().length) return;
      if (!window.confirm("저장된 작업 히스토리를 모두 삭제할까요?")) return;
      saveHistory([]);
      renderList();
    });
  }

  if (filterBar) {
    qsa(filterBar, ".mwf").forEach((btn) => btn.addEventListener("click", () => {
      qsa(filterBar, ".mwf").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeFilter = btn.dataset.mode || "all";
      renderList();
    }));
  }

  window.__recordWork = (entry) => {
    if (!entry || typeof entry !== "object") return;
    const list = loadHistory();
    const item = {
      id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`,
      ts: Date.now(),
      mode: String(entry.mode || "prompt"),
      platform: String(entry.platform || ""),
      title: String(entry.title || "").slice(0, 120),
      summary: String(entry.summary || "").slice(0, 240),
      promptText: typeof entry.promptText === "string" ? entry.promptText : "",
      payload: entry.payload || null,
    };
    list.unshift(item);
    saveHistory(list);
    updateBadges(loadHistory());
    if (!modal.classList.contains("hidden")) renderList();
  };

  // 초기 배지 동기화
  updateBadges(loadHistory());
})();

// ============================================================================
// STRATEGIC UPGRADE: SQLite 워크스페이스 · 원클릭 팩 프리뷰 · 심사 QA 리포트
// ============================================================================
(function () {
  const wsNameInput = $("wsNameInput");
  const wsSaveBtn = $("wsSaveBtn");
  const wsSelect = $("wsSelect");
  const wsLoadBtn = $("wsLoadBtn");
  const wsDeleteBtn = $("wsDeleteBtn");
  const wsStatus = $("wsStatus");

  const genPreviewBtn = $("genPreviewBtn");
  const runQaBtn = $("runQaBtn");
  const actionStatus = $("studioActionStatus");
  const previewPanel = $("packPreviewPanel");
  const previewGrid = $("packPreviewGrid");
  const previewMeta = $("previewMeta");
  const previewZipBtn = $("previewZipBtn");

  const qaPanel = $("qaReportPanel");
  const qaGrade = $("qaGrade");
  const qaScore = $("qaScore");
  const qaSummary = $("qaSummary");
  const qaCategories = $("qaCategories");
  const qaRisksWrap = $("qaRisksWrap");
  const qaRisks = $("qaRisks");
  const qaSuggestions = $("qaSuggestions");

  let activeWorkspaceId = "";
  let latestQaSnapshot = null;
  let previewJobId = "";
  let previewBgMode = "checker";

  async function refreshWorkspaces(selectId = "") {
    if (!wsSelect) return;
    try {
      const res = await fetch("/api/workspaces");
      if (!res.ok) return;
      const data = await res.json();
      const items = data.items || [];
      wsSelect.innerHTML = '<option value="">저장된 워크스페이스 선택…</option>';
      items.forEach((ws) => {
        const opt = document.createElement("option");
        opt.value = ws.id;
        const qaTag = ws.latest_qa_grade ? ` · QA ${ws.latest_qa_grade}(${ws.latest_qa_score})` : "";
        opt.textContent = `${ws.name} (${ws.platform}, ${ws.slot_count}컷${qaTag})`;
        wsSelect.appendChild(opt);
      });
      if (selectId) wsSelect.value = selectId;
    } catch { /* 오프라인/초기 로드 실패 무시 */ }
  }

  function currentCharacterObj() {
    if ($("charJson") && $("charJson").value.trim()) {
      try { return JSON.parse($("charJson").value); } catch { /* fall through */ }
    }
    return (CS.pack && CS.pack.character) || {};
  }

  function currentSlotList() {
    if (CS.pack && Array.isArray(CS.pack.prompts) && CS.pack.prompts.length) {
      return CS.pack.prompts;
    }
    const raw = $("situations") ? $("situations").value : "";
    return raw.split("\n").map((s) => s.trim()).filter(Boolean).map((line, i) => ({
      id: i + 1,
      expression: line,
      message: "",
      prompt_text: "",
    }));
  }

  async function saveWorkspace() {
    if (!wsSaveBtn) return;
    const platform = (CS.pack && CS.pack.platform) || createPlatform();
    const character = currentCharacterObj();
    const slots = currentSlotList();
    const name = (wsNameInput && wsNameInput.value.trim()) ||
      (character.name ? `${character.name} (${platform})` : `이모티콘 프로젝트 (${platform})`);

    wsSaveBtn.disabled = true;
    setStatus(wsStatus, "워크스페이스 저장 중…");
    try {
      const payload = {
        id: activeWorkspaceId || undefined,
        name,
        platform,
        style: CS.style || "",
        props: [...(CS.props || [])],
        character,
        slots,
        qa_snapshot: latestQaSnapshot || undefined,
      };
      const saved = await postJSON("/api/workspaces", payload, "워크스페이스 저장 실패");
      activeWorkspaceId = saved.id;
      if (wsNameInput) wsNameInput.value = saved.name;
      await refreshWorkspaces(saved.id);
      setStatus(wsStatus, `✅ "${saved.name}" 저장 완료 (슬롯 ${(saved.slots || []).length}개)`, "ok");
    } catch (e) {
      setStatus(wsStatus, "⚠️ " + e.message, "err");
    } finally {
      wsSaveBtn.disabled = false;
    }
  }

  async function loadWorkspace() {
    const id = wsSelect ? wsSelect.value : "";
    if (!id) { setStatus(wsStatus, "불러올 워크스페이스를 선택하세요.", "err"); return; }
    setStatus(wsStatus, "워크스페이스 불러오는 중…");
    try {
      const res = await fetch(`/api/workspaces/${encodeURIComponent(id)}`);
      const ws = await res.json();
      if (!res.ok) throw new Error(ws.detail || "불러오기 실패");

      activeWorkspaceId = ws.id;
      if (wsNameInput) wsNameInput.value = ws.name || "";
      const radio = document.querySelector(`input[name="platform"][value="${ws.platform}"]`);
      if (radio) radio.checked = true;
      CS.style = ws.style || "";
      CS.props = Array.isArray(ws.props) ? [...ws.props] : [];
      CS.pack = {
        platform: ws.platform,
        count: (ws.slots || []).length || 24,
        character: ws.character || {},
        spec_sheet: { platform: ws.platform, count: (ws.slots || []).length },
        reference_prompt: "",
        prompts: ws.slots || [],
      };

      $("c-step2").classList.remove("hidden");
      $("charJson").value = JSON.stringify(ws.character || {}, null, 2);
      $("sitNeed").textContent = String(CS.pack.count);
      $("situations").value = (ws.slots || []).map((s) => (s.message ? `${s.expression} "${s.message}"` : s.expression)).join("\n");
      updateSitCount();
      renderPrompts(ws.slots || []);
      if (ws.latest_qa) {
        latestQaSnapshot = ws.latest_qa;
      }
      setStatus(wsStatus, `✅ "${ws.name}" 불러오기 완료`, "ok");
      $("c-step2").scrollIntoView({ behavior: "smooth" });
    } catch (e) {
      setStatus(wsStatus, "⚠️ " + e.message, "err");
    }
  }

  async function deleteWorkspace() {
    const id = wsSelect ? wsSelect.value : "";
    if (!id) { setStatus(wsStatus, "삭제할 워크스페이스를 선택하세요.", "err"); return; }
    try {
      const res = await fetch(`/api/workspaces/${encodeURIComponent(id)}`, { method: "DELETE" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "삭제 실패");
      if (activeWorkspaceId === id) activeWorkspaceId = "";
      await refreshWorkspaces();
      setStatus(wsStatus, "🗑️ 워크스페이스를 삭제했습니다.", "ok");
    } catch (e) {
      setStatus(wsStatus, "⚠️ " + e.message, "err");
    }
  }

  async function runPackPreview() {
    if (!genPreviewBtn) return;
    const platform = (CS.pack && CS.pack.platform) || createPlatform();
    const character = currentCharacterObj();
    const prompts = currentSlotList();
    genPreviewBtn.disabled = true;
    setStatus(actionStatus, "원클릭 팩 프리뷰 생성 중…");
    try {
      const data = await postJSON("/api/generate-pack-preview", {
        platform,
        character,
        prompts,
        limit: Math.min(8, Math.max(1, prompts.length || 8)),
        workspace_id: activeWorkspaceId || undefined,
      }, "프리뷰 생성 실패");

      previewJobId = data.job_id || "";
      if (previewMeta) {
        previewMeta.textContent = `${data.provider} · ${data.width}×${data.height}px · ${data.count}/${data.total_slots}장`;
      }
      if (previewGrid) {
        previewGrid.innerHTML = "";
        renderCells(previewGrid, data.items || [], previewBgMode);
      }
      if (previewZipBtn) previewZipBtn.hidden = !previewJobId;
      if (previewPanel) previewPanel.classList.remove("hidden");
      setStatus(actionStatus, `✅ ${data.count}장 프리뷰 PNG 생성 완료!`, "ok");
    } catch (e) {
      setStatus(actionStatus, "⚠️ " + e.message, "err");
    } finally {
      genPreviewBtn.disabled = false;
    }
  }

  function renderQaReport(report) {
    if (!qaPanel) return;
    qaPanel.classList.remove("hidden");
    if (qaGrade) {
      qaGrade.textContent = report.grade || "-";
      qaGrade.className = "qa-grade grade-" + (report.grade || "C");
    }
    if (qaScore) qaScore.textContent = String(report.score ?? 0);
    if (qaSummary) qaSummary.textContent = report.summary || "";

    if (qaCategories) {
      qaCategories.innerHTML = (report.categories || []).map((c) => {
        const pct = c.max_score ? Math.round((c.score / c.max_score) * 100) : 0;
        return (
          `<div class="qa-cat">` +
            `<div class="qa-cat-top"><span>${esc(c.label)}</span><span>${c.score}/${c.max_score}</span></div>` +
            `<div class="qa-bar"><i class="${esc(c.status)}" style="width:${pct}%"></i></div>` +
            `<div class="qa-cat-detail">${esc(c.detail)}</div>` +
          `</div>`
        );
      }).join("");
    }

    const risks = report.risks || [];
    if (qaRisksWrap && qaRisks) {
      qaRisksWrap.hidden = !risks.length;
      qaRisks.innerHTML = risks.map((r) => (
        `<li><span class="qa-sev ${esc(r.severity)}">${esc(r.severity)}</span>` +
        `<b>${esc(r.title)}</b> — ${esc(r.detail)}</li>`
      )).join("");
    }

    if (qaSuggestions) {
      qaSuggestions.innerHTML = (report.suggestions || []).map((s) => `<li>${esc(s)}</li>`).join("");
    }
  }

  async function runQaReview() {
    if (!runQaBtn) return;
    const platform = (CS.pack && CS.pack.platform) || createPlatform();
    const prompts = currentSlotList();
    runQaBtn.disabled = true;
    setStatus(actionStatus, "심사 반려 리스크 분석 중…");
    try {
      const report = await postJSON("/api/qa-review", {
        platform,
        prompts,
        workspace_id: activeWorkspaceId || undefined,
      }, "QA 리포트 생성 실패");
      latestQaSnapshot = {
        platform: report.platform,
        score: report.score,
        grade: report.grade,
        summary: report.summary,
      };
      renderQaReport(report);
      setStatus(actionStatus, `✅ QA 리포트 완료: ${report.score}점 (${report.grade}등급)`, "ok");
    } catch (e) {
      setStatus(actionStatus, "⚠️ " + e.message, "err");
    } finally {
      runQaBtn.disabled = false;
    }
  }

  if (wsSaveBtn) wsSaveBtn.addEventListener("click", saveWorkspace);
  if (wsLoadBtn) wsLoadBtn.addEventListener("click", loadWorkspace);
  if (wsDeleteBtn) wsDeleteBtn.addEventListener("click", deleteWorkspace);
  if (genPreviewBtn) genPreviewBtn.addEventListener("click", runPackPreview);
  if (runQaBtn) runQaBtn.addEventListener("click", runQaReview);
  if (previewZipBtn) previewZipBtn.addEventListener("click", () => dlZip(previewJobId));
  if (previewPanel) {
    wireBgToggle(previewPanel, (bg) => {
      previewBgMode = bg;
      if (previewGrid) applyBg(previewGrid, bg);
    });
  }

  // ---- Monetization: Credit Balance Pill, Billing Modal, Approval Readiness Report ----
  const creditPill = $("creditBalancePill");
  const creditTierBadge = $("creditTierBadge");
  const creditBalanceText = $("creditBalanceText");
  const billingModal = $("billingModal");
  const billingClose = $("billingClose");
  const couponCodeInput = $("couponCodeInput");
  const couponRedeemBtn = $("couponRedeemBtn");
  const billingStatus = $("billingStatus");

  const runApprovalReportBtn = $("runApprovalReportBtn");
  const runApprovalCardBtn = $("runApprovalCardBtn");
  const approvalReportBody = $("approvalReportBody");
  const approvalOverallGrade = $("approvalOverallGrade");
  const approvalOverallScore = $("approvalOverallScore");
  const approvalReadinessLabel = $("approvalReadinessLabel");
  const approvalMatrix = $("approvalMatrix");
  const approvalChecklist = $("approvalChecklist");
  const approvalDownloadJsonBtn = $("approvalDownloadJsonBtn");
  const approvalPrintBtn = $("approvalPrintBtn");

  let latestApprovalReport = null;

  function billingWorkspaceId() {
    return activeWorkspaceId || "default";
  }

  function renderCreditPill(account) {
    if (!account) return;
    if (creditTierBadge) {
      const tier = account.plan_tier || "free";
      creditTierBadge.className = "credit-tier" + (tier === "pro_monthly" ? " tier-pro" : tier === "credit_pack" ? " tier-pack" : "");
      creditTierBadge.textContent = tier === "pro_monthly" ? "Pro" : tier === "credit_pack" ? "Credit Pack" : "Free";
    }
    if (creditBalanceText) {
      if (account.unlimited) {
        creditBalanceText.textContent = "24종 풀세트 무제한";
      } else {
        const rem = account.free_preview_remaining ?? 3;
        const lim = account.free_preview_limit ?? 3;
        creditBalanceText.textContent = `팩 크레딧 ${account.pack_credits ?? 0} · 프리뷰 ${rem}/${lim}`;
      }
    }
  }

  async function refreshBillingAccount() {
    try {
      const res = await fetch("/api/billing/plans?workspace_id=" + encodeURIComponent(billingWorkspaceId()));
      if (!res.ok) return;
      const data = await res.json();
      if (data && data.account) renderCreditPill(data.account);
    } catch {
      /* ignore network hiccup on initial load */
    }
  }

  function openBillingModal() {
    if (!billingModal) return;
    billingModal.classList.remove("hidden");
    refreshBillingAccount();
  }

  function closeBillingModal() {
    if (!billingModal) return;
    billingModal.classList.add("hidden");
  }

  async function startSandboxCheckout(planId) {
    setStatus(billingStatus, "샌드박스 결제 주문 생성 중…");
    try {
      const order = await postJSON("/api/billing/checkout", {
        workspace_id: billingWorkspaceId(),
        plan_id: planId,
        provider: "toss_payments",
      }, "주문 생성 실패");
      setStatus(
        billingStatus,
        `✅ [${order.mode.toUpperCase()}] 주문번호 ${order.order_id} (${Number(order.amount_krw).toLocaleString()}원) — ${order.message}`,
        "ok"
      );
    } catch (e) {
      setStatus(billingStatus, "⚠️ " + e.message, "err");
    }
  }

  async function redeemDemoCoupon() {
    const code = (couponCodeInput ? couponCodeInput.value : "").trim();
    if (!code) {
      setStatus(billingStatus, "⚠️ 쿠폰 코드를 입력해주세요. (예: EMOTICON2026)", "err");
      return;
    }
    if (couponRedeemBtn) couponRedeemBtn.disabled = true;
    setStatus(billingStatus, "쿠폰 적용 중…");
    try {
      const res = await postJSON("/api/billing/redeem", {
        workspace_id: billingWorkspaceId(),
        code,
      }, "쿠폰 적용 실패");
      if (res.account) renderCreditPill(res.account);
      if (couponCodeInput) couponCodeInput.value = "";
      setStatus(billingStatus, `🎉 ${res.message}`, "ok");
    } catch (e) {
      setStatus(billingStatus, "⚠️ " + e.message, "err");
    } finally {
      if (couponRedeemBtn) couponRedeemBtn.disabled = false;
    }
  }

  function renderApprovalReport(report) {
    latestApprovalReport = report;
    if (approvalReportBody) approvalReportBody.classList.remove("hidden");
    if (approvalDownloadJsonBtn) approvalDownloadJsonBtn.hidden = false;
    if (approvalPrintBtn) approvalPrintBtn.hidden = false;

    if (approvalOverallGrade) {
      approvalOverallGrade.textContent = report.overall_grade || "-";
      approvalOverallGrade.className = "qa-grade grade-" + (report.overall_grade || "C");
    }
    if (approvalOverallScore) {
      approvalOverallScore.textContent = String(report.overall_score ?? 0);
    }
    if (approvalReadinessLabel) {
      approvalReadinessLabel.textContent = report.readiness_label || "";
      approvalReadinessLabel.className = "approval-status-badge status-" + (report.readiness_status || "warn");
    }

    const statusKo = { pass: "통과", warn: "주의", fail: "반려위험" };
    if (approvalMatrix) {
      approvalMatrix.innerHTML = (report.platforms || []).map((p) => {
        const checksHtml = (p.checks || []).map((c) => (
          `<li><span>${esc(c.label)}</span><span class="chk-pill ${esc(c.status)}">${statusKo[c.status] || esc(c.status)}</span></li>`
        )).join("");
        return (
          `<div class="approval-plat">` +
            `<div class="approval-plat-head">` +
              `<span class="approval-plat-name">${esc(p.name)}</span>` +
              `<span class="chk-pill ${esc(p.status)}">${p.score}점 · ${esc(p.grade)}</span>` +
            `</div>` +
            `<div class="approval-plat-spec">${esc(p.spec_summary.canvas)} · 권장 ${p.expected_count}컷</div>` +
            `<ul class="approval-checks">${checksHtml}</ul>` +
          `</div>`
        );
      }).join("");
    }

    if (approvalChecklist) {
      approvalChecklist.innerHTML = (report.fix_checklist || []).map((item) => (
        `<li><span class="qa-sev ${esc(item.priority)}">${esc(item.priority)}</span>` +
        `<b>${esc(item.title)}</b> (${esc((item.platforms || []).join(", "))}) — ${esc(item.action)}</li>`
      )).join("");
    }
  }

  async function runApprovalReadinessReport() {
    const platform = (CS.pack && CS.pack.platform) || createPlatform();
    const prompts = currentSlotList();
    const character = currentCharacterObj();
    if (runApprovalReportBtn) runApprovalReportBtn.disabled = true;
    if (runApprovalCardBtn) runApprovalCardBtn.disabled = true;
    setStatus(actionStatus, "카카오톡 · LINE · 네이버 OGQ 심사 통과 리포트 생성 중…");
    try {
      const report = await postJSON("/api/qa/approval-report", {
        primary_platform: platform,
        prompts,
        character,
        workspace_id: activeWorkspaceId || undefined,
      }, "심사 통과 리포트 생성 실패");
      renderApprovalReport(report);
      setStatus(actionStatus, `🏆 3대 플랫폼 심사 통과 리포트 완료: ${report.overall_score}점 (${report.overall_grade}등급)`, "ok");
    } catch (e) {
      setStatus(actionStatus, "⚠️ " + e.message, "err");
    } finally {
      if (runApprovalReportBtn) runApprovalReportBtn.disabled = false;
      if (runApprovalCardBtn) runApprovalCardBtn.disabled = false;
    }
  }

  if (creditPill) creditPill.addEventListener("click", openBillingModal);
  if (billingClose) billingClose.addEventListener("click", closeBillingModal);
  if (billingModal) {
    billingModal.addEventListener("click", (e) => {
      if (e.target === billingModal) closeBillingModal();
    });
    billingModal.querySelectorAll("[data-checkout-plan]").forEach((btn) => {
      btn.addEventListener("click", () => startSandboxCheckout(btn.getAttribute("data-checkout-plan")));
    });
  }
  if (couponRedeemBtn) couponRedeemBtn.addEventListener("click", redeemDemoCoupon);
  if (runApprovalReportBtn) runApprovalReportBtn.addEventListener("click", runApprovalReadinessReport);
  if (runApprovalCardBtn) runApprovalCardBtn.addEventListener("click", runApprovalReadinessReport);
  if (approvalDownloadJsonBtn) {
    approvalDownloadJsonBtn.addEventListener("click", () => {
      if (!latestApprovalReport) return;
      const blob = new Blob([JSON.stringify(latestApprovalReport, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `approval_readiness_report_${latestApprovalReport.overall_score}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }
  if (approvalPrintBtn) {
    approvalPrintBtn.addEventListener("click", () => {
      if (!latestApprovalReport) return;
      const win = window.open("", "_blank", "width=760,height=680");
      if (!win) return;
      win.document.write(
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'><title>심사 통과 리포트</title>" +
        "<style>body{font-family:system-ui,-apple-system,sans-serif;padding:28px;line-height:1.6;white-space:pre-wrap}</style>" +
        "</head><body>" + esc(latestApprovalReport.printable_summary || "") + "</body></html>"
      );
      win.document.close();
      win.print();
    });
  }

  refreshWorkspaces();
  refreshBillingAccount();
})();
