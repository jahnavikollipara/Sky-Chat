/* Sky Studio — full frontend application controller */
(() => {
  const $ = (id) => document.getElementById(id);

  const state = {
    view: "chat",
    status: null,
    demos: [],
    videos: [],
    chats: [],
    currentChatId: null,
    messages: [],
    lesson: null,
    selectedScene: 0,
    studioPlayer: null,
    activeJobStream: null,
    activeJobId: null,
    generating: false,
    modalVideo: null,
  };

  const VIEW_META = {
    chat: ["Create Lesson", "Ask any doubt — preview on the whiteboard or render a narrated MP4"],
    studio: ["Video Studio", "Edit scenes, choose board theme & voice, and render via Whiteboard (Pillow + FFmpeg)"],
    library: ["Video Library", "Watch, download MP4 & .srt subtitles, or re-edit your rendered lessons"],
    pipeline: ["Pipeline Status", "Live health check for Ollama, Pillow, Piper/FFmpeg Voice & FFmpeg"],
  };

  // --- Theme toggle ---
  const savedTheme = localStorage.getItem("sky-theme");
  if (savedTheme === "dark" || savedTheme === "light") {
    document.documentElement.setAttribute("data-theme", savedTheme);
  }
  $("theme-toggle").onclick = () => {
    const cur = document.documentElement.getAttribute("data-theme");
    const sysDark = matchMedia("(prefers-color-scheme: dark)").matches;
    const isCurrentlyDark = cur ? cur === "dark" : sysDark;
    const next = isCurrentlyDark ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("sky-theme", next);
    window.dispatchEvent(new Event("sky-theme-change"));
  };

  // --- Helpers ---
  function fmtDuration(sec) {
    const s = Math.max(0, Math.round(Number(sec) || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${String(r).padStart(2, "0")}`;
  }

  function fmtSize(bytes) {
    const b = Number(bytes) || 0;
    if (b >= 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1)} MB`;
    return `${Math.max(1, Math.round(b / 1024))} KB`;
  }

  function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // --- Navigation ---
  function switchView(name) {
    state.view = name;
    document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
    $(`view-${name}`).classList.add("active");
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
    const [title, sub] = VIEW_META[name] || VIEW_META.chat;
    $("view-title").textContent = title;
    $("view-sub").textContent = sub;
    $("sidebar").classList.remove("open");

    if (name === "library") loadVideos();
    if (name === "pipeline") loadStatus();
    if (name === "studio") renderStudio();
  }

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.onclick = () => switchView(btn.dataset.view);
  });
  $("menu-btn").onclick = () => $("sidebar").classList.toggle("open");
  $("open-studio-btn").onclick = () => switchView("studio");

  // --- Tool Status ---
  async function loadStatus() {
    try {
      const res = await fetch("/api/status");
      const data = await res.json();
      state.status = data;
      renderStatusUI(data);
    } catch (err) {
      $("conn-label").textContent = "Server unreachable";
    }
  }

  function updateEngineUI() {
    const engine = $("opt-engine")?.value || "whiteboard";
    if (engine === "whiteboard") {
      $("engine-flow-label").textContent = "Pillow → Piper / FFmpeg → Final MP4";
      $("render-btn").textContent = "🖊 Render Whiteboard MP4";
      $("job-stages").innerHTML = `
        <div class="stage-badge" data-stage="voice">1. Voice + SRT</div>
        <div class="stage-badge" data-stage="whiteboard">2. Whiteboard</div>
        <div class="stage-badge" data-stage="ffmpeg">3. FFmpeg MP4</div>`;
    } else {
      $("engine-flow-label").textContent = "Piper → Manim → MoviePy → FFmpeg";
      $("render-btn").textContent = "🎬 Render Manim MP4";
      $("job-stages").innerHTML = `
        <div class="stage-badge" data-stage="piper">1. Piper</div>
        <div class="stage-badge" data-stage="manim">2. Manim</div>
        <div class="stage-badge" data-stage="moviepy">3. MoviePy</div>
        <div class="stage-badge" data-stage="ffmpeg">4. FFmpeg</div>`;
    }
    if (state.status) updateRenderWarning(state.status);
  }

  function updateRenderWarning(data) {
    const tools = data.tools || [];
    const engine = $("opt-engine")?.value || "whiteboard";
    const warn = $("render-warning");
    if (engine === "whiteboard") {
      const missing = tools.filter((t) => ["pillow", "ffmpeg"].includes(t.id) && !t.installed).map((t) => t.name);
      if (missing.length) {
        warn.textContent = `Install ${missing.join(" & ")} (pip install pillow imageio-ffmpeg) to render Whiteboard MP4s. Live previews work right now!`;
        warn.hidden = false;
      } else {
        const piper = tools.find((t) => t.id === "piper");
        if (piper?.status !== "ready") {
          warn.textContent = piper?.has_flite
            ? "Piper voice not installed — FFmpeg flite voice will be used automatically."
            : "Piper voice optional — Windows Speech fallback active until a .onnx voice model is added.";
          warn.hidden = false;
        } else {
          warn.hidden = true;
        }
      }
    } else {
      const missing = tools.filter((t) => ["manim", "moviepy", "ffmpeg"].includes(t.id) && !t.installed).map((t) => t.name);
      if (missing.length) {
        warn.textContent = `Manim engine needs ${missing.join(", ")}. Switch to Whiteboard engine or install them via setup.ps1.`;
        warn.hidden = false;
      } else {
        warn.hidden = true;
      }
    }
  }

  function renderStatusUI(data) {
    const tools = data.tools || [];
    const coreIds = ["ollama", "pillow", "piper", "ffmpeg"];
    const coreTools = tools.filter((t) => coreIds.includes(t.id));
    const readyCount = coreTools.filter((t) => t.status === "ready").length;
    $("badge-tools").textContent = `${readyCount}/${coreTools.length}`;

    // Sidebar dots (Whiteboard pipeline core)
    const dots = $("mini-tool-dots");
    dots.innerHTML = coreTools
      .map((t) => `<span class="tool-dot ${t.status}" title="${escapeHtml(t.detail)}">${escapeHtml(t.name.split(" ")[0])}</span>`)
      .join("");

    // Connection label
    const ollama = tools.find((t) => t.id === "ollama");
    if (ollama?.status === "ready") {
      $("conn-label").textContent = `Ollama ready (${ollama.models.length} model${ollama.models.length === 1 ? "" : "s"})`;
      const sel = $("model-select");
      const prev = sel.value;
      sel.innerHTML = "";
      ollama.models.forEach((m) => sel.add(new Option(m, m)));
      if (prev && ollama.models.includes(prev)) sel.value = prev;
      sel.hidden = false;
    } else {
      $("conn-label").textContent = "Demo mode (Ollama offline)";
      $("model-select").hidden = true;
    }

    // Piper voices dropdown
    const piper = tools.find((t) => t.id === "piper");
    const voiceSel = $("opt-voice");
    voiceSel.innerHTML = "";
    if (piper?.voices?.length) {
      piper.voices.forEach((v) => voiceSel.add(new Option(v.name, v.name)));
    } else {
      const fb = piper?.has_flite ? "FFmpeg flite fallback" : "Windows Speech fallback";
      voiceSel.add(new Option(`Auto (Piper if found, else ${fb})`, "en_US-lessac-medium"));
    }

    updateRenderWarning(data);

    // Full tool cards on Pipeline view
    const grid = $("tool-grid");
    grid.innerHTML = tools
      .map(
        (t) => `
        <div class="tool-card">
          <div class="tool-card-head">
            <div>
              <h3>${escapeHtml(t.name)}</h3>
              <div class="tool-role">${escapeHtml(t.role)}</div>
            </div>
            <span class="status-pill ${t.status}">${t.status}</span>
          </div>
          <p class="topbar-sub">${escapeHtml(t.detail)}</p>
          ${
            t.id === "ollama" && t.models?.length
              ? `<div class="video-meta">${t.models.map((m) => `<span class="video-tag">${escapeHtml(m)}</span>`).join("")}</div>`
              : ""
          }
          ${
            t.id === "piper" && t.voices?.length
              ? `<div class="video-meta">${t.voices.map((v) => `<span class="video-tag">${escapeHtml(v.name)}</span>`).join("")}</div>`
              : ""
          }
          ${
            t.status !== "ready" && t.install_cmd
              ? `<div class="cmd-box"><code>${escapeHtml(t.install_cmd)}</code>
                 <button class="btn-ghost sm copy-btn" data-copy="${escapeHtml(t.install_cmd)}" type="button">Copy</button></div>`
              : t.path
                ? `<div class="topbar-sub" style="font-size:0.72rem;word-break:break-all;">${escapeHtml(t.path)}</div>`
                : ""
          }
        </div>`
      )
      .join("");
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".copy-btn");
    if (!btn) return;
    navigator.clipboard?.writeText(btn.dataset.copy || "");
    const orig = btn.textContent;
    btn.textContent = "Copied!";
    setTimeout(() => (btn.textContent = orig), 1200);
  });

  $("refresh-status-btn").onclick = loadStatus;

  // --- Demos & Chats ---
  async function loadDemos() {
    try {
      const res = await fetch("/api/demos");
      const data = await res.json();
      state.demos = data.demos || [];
      if (!state.lesson && state.demos.length) {
        state.lesson = deepClone(state.demos[0]);
      }
    } catch {}
  }

  async function loadChats() {
    try {
      const res = await fetch("/api/chats");
      const data = await res.json();
      state.chats = data.chats || [];
      renderChatHistory();
    } catch {}
  }

  function renderChatHistory() {
    const list = $("chat-history");
    if (!state.chats.length) {
      list.innerHTML = `<div class="topbar-sub" style="padding:4px 8px;">No saved chats yet</div>`;
      return;
    }
    list.innerHTML = state.chats
      .map(
        (c) => `
        <button class="history-item" type="button" data-chat-id="${escapeHtml(c.id)}">
          <span>${escapeHtml(c.title)}</span>
          <span class="history-del" data-del-chat="${escapeHtml(c.id)}" title="Delete chat">×</span>
        </button>`
      )
      .join("");

    list.querySelectorAll("[data-chat-id]").forEach((btn) => {
      btn.onclick = async (e) => {
        const delId = e.target.dataset?.delChat;
        if (delId) {
          e.stopPropagation();
          await fetch(`/api/chats/${delId}`, { method: "DELETE" });
          if (state.currentChatId === delId) resetChat();
          loadChats();
          return;
        }
        const res = await fetch(`/api/chats/${btn.dataset.chatId}`);
        if (!res.ok) return;
        const { chat } = await res.json();
        window.SkyPlayer.stopAll();
        state.currentChatId = chat.id;
        state.messages = chat.messages || [];
        renderChatLog();
        switchView("chat");
      };
    });
  }

  async function persistChat() {
    if (!state.messages.length) return;
    const firstUser = state.messages.find((m) => m.role === "user");
    const title = firstUser ? firstUser.text.slice(0, 52) : "New Chat";
    try {
      const res = await fetch("/api/chats", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: state.currentChatId, title, messages: state.messages }),
      });
      const { chat } = await res.json();
      state.currentChatId = chat.id;
      loadChats();
    } catch {}
  }

  function resetChat() {
    window.SkyPlayer.stopAll();
    state.currentChatId = null;
    state.messages = [];
    renderChatLog();
  }

  $("new-chat-btn").onclick = () => {
    resetChat();
    switchView("chat");
  };

  function renderChatLog() {
    const log = $("chat-log");
    log.innerHTML = "";
    if (!state.messages.length) {
      log.innerHTML = `
        <div class="welcome-card">
          <h2>Turn any doubt into a whiteboard lesson</h2>
          <p>Ask any question. Ollama acts as your lecturer to write scenes, Pillow draws the animated whiteboard, Piper or FFmpeg adds voice &amp; subtitles, and FFmpeg exports the final MP4.</p>
          <div class="pipeline-ribbon">
            <span class="pipe-chip">Doubt</span><span class="pipe-arrow">→</span>
            <span class="pipe-chip">Ollama Lecturer</span><span class="pipe-arrow">→</span>
            <span class="pipe-chip">Pillow Whiteboard</span><span class="pipe-arrow">→</span>
            <span class="pipe-chip">Piper / FFmpeg Voice</span><span class="pipe-arrow">→</span>
            <span class="pipe-chip">FFmpeg MP4</span>
          </div>
          <div class="chip-grid">
            <button class="chip-btn" type="button" data-prompt="Explain binary search">Explain binary search</button>
            <button class="chip-btn" type="button" data-prompt="How does bubble sort work?">How does bubble sort work?</button>
            <button class="chip-btn" type="button" data-prompt="How do clouds form?">How do clouds form?</button>
            <button class="chip-btn" type="button" data-prompt="Stack vs Queue">Stack vs Queue</button>
          </div>
        </div>`;
      log.querySelectorAll("[data-prompt]").forEach((b) => {
        b.onclick = () => askDoubt(b.dataset.prompt);
      });
      return;
    }

    state.messages.forEach((m) => {
      if (m.role === "user") {
        const d = document.createElement("div");
        d.className = "msg me";
        d.textContent = m.text;
        log.append(d);
      } else if (m.lesson) {
        const wrap = document.createElement("div");
        wrap.className = "msg bot lesson-msg";
        if (m.notice) {
          const note = document.createElement("div");
          note.className = "msg-notice";
          note.textContent = m.notice;
          wrap.append(note);
        }
        const host = document.createElement("div");
        wrap.append(host);
        window.SkyPlayer.mount(host, m.lesson, {
          theme: $("opt-theme").value || "whiteboard",
          onEdit: (lesson) => openInStudio(lesson),
          onRender: (lesson) => {
            openInStudio(lesson);
            startRender();
          },
        });
        log.append(wrap);
      } else {
        const d = document.createElement("div");
        d.className = "msg bot";
        d.textContent = m.text;
        log.append(d);
      }
    });
    log.scrollTop = log.scrollHeight;
  }

  async function askDoubt(text) {
    const doubt = text.trim();
    if (!doubt || state.generating) return;
    window.SkyPlayer.stopAll();
    state.generating = true;
    $("send-btn").disabled = true;

    state.messages.push({ role: "user", text: doubt });
    state.messages.push({ role: "bot", text: "Building your visual lesson…" });
    renderChatLog();

    try {
      const res = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          doubt,
          model: $("model-select").value || "llama3.2",
          allow_demo_fallback: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to generate lesson.");

      state.messages[state.messages.length - 1] = {
        role: "bot",
        lesson: data.lesson,
        notice: data.notice || null,
        source: data.source,
        model: data.model,
      };
      state.lesson = deepClone(data.lesson);
      state.selectedScene = 0;
      persistChat();
    } catch (err) {
      state.messages[state.messages.length - 1] = {
        role: "bot",
        text: err.message,
      };
    } finally {
      state.generating = false;
      $("send-btn").disabled = false;
      renderChatLog();
    }
  }

  $("chat-form").onsubmit = (e) => {
    e.preventDefault();
    const val = $("chat-input").value;
    $("chat-input").value = "";
    askDoubt(val);
  };
  $("chat-input").onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      $("chat-form").requestSubmit();
    }
  };
  $("quick-chips").onclick = (e) => {
    if (e.target.classList.contains("chip-btn")) askDoubt(e.target.textContent);
  };

  // --- Studio Storyboard Editor ---
  function openInStudio(lesson) {
    state.lesson = deepClone(lesson);
    state.selectedScene = 0;
    switchView("studio");
  }

  function formatMarksInput(marks) {
    if (!marks || typeof marks !== "object") return "";
    return Object.entries(marks)
      .map(([k, v]) => `${k}:${v}`)
      .join(", ");
  }

  function parseMarksInput(str) {
    const out = {};
    str
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .forEach((pair) => {
        const idx = pair.indexOf(":");
        if (idx === -1) return;
        const k = pair.slice(0, idx).trim();
        const v = pair.slice(idx + 1).trim();
        if (/^\d+$/.test(k) && v) out[k] = v;
      });
    return out;
  }

  function parseActiveInput(str) {
    const m = str.trim().match(/^(\d+)\s*[-,:]\s*(\d+)$/);
    if (!m) return null;
    const a = Number(m[1]);
    const b = Number(m[2]);
    return [Math.min(a, b), Math.max(a, b)];
  }

  function renderStudioPreview() {
    if (!state.lesson) return;
    const host = $("studio-preview");
    state.studioPlayer = window.SkyPlayer.mount(host, state.lesson, {
      compact: true,
      theme: $("opt-theme").value || "whiteboard",
      sceneIndex: state.selectedScene,
      onSceneChange: (idx) => {
        state.selectedScene = idx;
        document.querySelectorAll(".scene-card").forEach((c, k) => c.classList.toggle("selected", k === idx));
      },
    });
  }

  function renderStudio() {
    if (!state.lesson) {
      state.lesson = state.demos.length
        ? deepClone(state.demos[0])
        : {
            title: "My Visual Lesson",
            topic: "General",
            summary: "",
            scenes: [{ say: "Welcome to Sky Studio!", layout: "concept", items: ["Idea", "Example", "Takeaway"], active: [0, 2], marks: {}, formula: "" }],
          };
    }

    $("st-title").value = state.lesson.title || "";
    $("st-topic").value = state.lesson.topic || "";
    $("st-summary").value = state.lesson.summary || "";

    const list = $("scene-list");
    list.innerHTML = "";
    state.lesson.scenes.forEach((sc, idx) => {
      const card = document.createElement("div");
      card.className = "scene-card" + (idx === state.selectedScene ? " selected" : "");
      card.innerHTML = `
        <div class="scene-card-head">
          <span class="scene-pill">Scene ${idx + 1}</span>
          <div class="scene-actions">
            <button class="icon-btn" data-act="up" title="Move up" type="button">↑</button>
            <button class="icon-btn" data-act="down" title="Move down" type="button">↓</button>
            <button class="icon-btn" data-act="dup" title="Duplicate" type="button">⧉</button>
            <button class="icon-btn" data-act="del" title="Delete" type="button">✕</button>
          </div>
        </div>
        <div class="field">
          <label>Narration (Piper Voice & Caption)</label>
          <textarea rows="2" data-f="say">${escapeHtml(sc.say || "")}</textarea>
        </div>
        <div class="field-row">
          <div class="field">
            <label>Layout</label>
            <select data-f="layout">
              <option value="array" ${sc.layout === "array" ? "selected" : ""}>Array / Boxes</option>
              <option value="flow" ${sc.layout === "flow" ? "selected" : ""}>Flowchart Steps</option>
              <option value="bars" ${sc.layout === "bars" ? "selected" : ""}>Bar Chart</option>
              <option value="concept" ${sc.layout === "concept" ? "selected" : ""}>Concept Cards</option>
            </select>
          </div>
          <div class="field">
            <label>Formula / Highlight</label>
            <input type="text" data-f="formula" value="${escapeHtml(sc.formula || "")}" placeholder="e.g. mid = (low + high) // 2" />
          </div>
        </div>
        <div class="field">
          <label>Items (comma-separated)</label>
          <input type="text" data-f="items" value="${escapeHtml((sc.items || []).join(", "))}" />
        </div>
        <div class="field-row">
          <div class="field">
            <label>Active Range (e.g. 0-4)</label>
            <input type="text" data-f="active" value="${sc.active ? `${sc.active[0]}-${sc.active[1]}` : ""}" placeholder="optional" />
          </div>
          <div class="field">
            <label>Pointer Marks (e.g. 0:low, 4:mid)</label>
            <input type="text" data-f="marks" value="${escapeHtml(formatMarksInput(sc.marks))}" placeholder="index:label" />
          </div>
        </div>
      `;

      card.addEventListener("click", (e) => {
        const act = e.target.dataset?.act;
        if (act) {
          e.stopPropagation();
          const scenes = state.lesson.scenes;
          if (act === "up" && idx > 0) {
            [scenes[idx - 1], scenes[idx]] = [scenes[idx], scenes[idx - 1]];
            state.selectedScene = idx - 1;
            renderStudio();
          } else if (act === "down" && idx < scenes.length - 1) {
            [scenes[idx + 1], scenes[idx]] = [scenes[idx], scenes[idx + 1]];
            state.selectedScene = idx + 1;
            renderStudio();
          } else if (act === "dup") {
            scenes.splice(idx + 1, 0, deepClone(scenes[idx]));
            state.selectedScene = idx + 1;
            renderStudio();
          } else if (act === "del" && scenes.length > 1) {
            scenes.splice(idx, 1);
            state.selectedScene = Math.max(0, idx - 1);
            renderStudio();
          }
          return;
        }
        if (state.selectedScene !== idx) {
          state.selectedScene = idx;
          document.querySelectorAll(".scene-card").forEach((c, k) => c.classList.toggle("selected", k === idx));
          state.studioPlayer?.setScene(idx);
        }
      });

      card.querySelectorAll("[data-f]").forEach((input) => {
        input.addEventListener("input", () => {
          const f = input.dataset.f;
          if (f === "say") sc.say = input.value;
          else if (f === "layout") sc.layout = input.value;
          else if (f === "formula") sc.formula = input.value;
          else if (f === "items") sc.items = input.value.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 10);
          else if (f === "active") sc.active = parseActiveInput(input.value);
          else if (f === "marks") sc.marks = parseMarksInput(input.value);
          renderStudioPreview();
        });
      });

      list.append(card);
    });

    renderStudioPreview();
  }

  $("st-title").oninput = () => {
    if (!state.lesson) return;
    state.lesson.title = $("st-title").value;
    renderStudioPreview();
  };
  $("st-topic").oninput = () => {
    if (!state.lesson) return;
    state.lesson.topic = $("st-topic").value;
    renderStudioPreview();
  };
  $("st-summary").oninput = () => {
    if (!state.lesson) return;
    state.lesson.summary = $("st-summary").value;
  };
  $("opt-theme").onchange = () => {
    state.studioPlayer?.setTheme($("opt-theme").value);
  };
  $("opt-engine").onchange = updateEngineUI;
  $("add-scene-btn").onclick = () => {
    if (!state.lesson) return;
    state.lesson.scenes.push({
      say: "Describe the next step clearly.",
      layout: "array",
      items: ["Step 1", "Step 2", "Step 3"],
      active: [0, 2],
      marks: { "0": "new" },
      formula: "",
    });
    state.selectedScene = state.lesson.scenes.length - 1;
    renderStudio();
  };

  // --- Rendering (SSE) ---
  async function startRender() {
    if (!state.lesson) return;
    $("render-btn").disabled = true;
    try {
      const res = await fetch("/api/render", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          lesson: state.lesson,
          engine: $("opt-engine").value || "whiteboard",
          quality: $("opt-quality").value,
          theme: $("opt-theme").value,
          voice: $("opt-voice").value,
          speed: Number($("opt-speed").value) || 1.0,
          include_intro: $("opt-intro").checked,
          model: $("model-select").value || "demo",
          source: state.status?.ollama_ready ? "ollama" : "demo",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not start render.");
      watchJob(data.job);
    } catch (err) {
      $("job-panel").hidden = false;
      $("job-result").innerHTML = `<div class="job-err-banner">${escapeHtml(err.message)}</div>`;
      $("render-btn").disabled = false;
    }
  }

  function watchJob(job) {
    state.activeJobStream?.close();
    state.activeJobId = job.id;
    $("badge-jobs").hidden = false;
    $("job-panel").hidden = false;
    $("job-result").innerHTML = "";
    updateJobUI(job);

    const es = new EventSource(`/api/jobs/${job.id}/stream`);
    state.activeJobStream = es;
    es.onmessage = (ev) => {
      const payload = JSON.parse(ev.data);
      updateJobUI(payload);
      if (["completed", "failed", "cancelled"].includes(payload.status)) {
        es.close();
        state.activeJobStream = null;
        $("render-btn").disabled = false;
        $("badge-jobs").hidden = true;
        if (payload.status === "completed") loadVideos();
      }
    };
    es.onerror = () => {
      es.close();
      state.activeJobStream = null;
      $("render-btn").disabled = false;
    };
  }

  function updateJobUI(job) {
    const engine = job.options?.engine || $("opt-engine")?.value || "whiteboard";
    const order = engine === "whiteboard" ? ["voice", "whiteboard", "ffmpeg"] : ["piper", "manim", "moviepy", "ffmpeg"];
    const curIdx = order.indexOf(job.stage);
    $("job-stages").innerHTML =
      engine === "whiteboard"
        ? `<div class="stage-badge" data-stage="voice">1. Voice + SRT</div>
           <div class="stage-badge" data-stage="whiteboard">2. Whiteboard</div>
           <div class="stage-badge" data-stage="ffmpeg">3. FFmpeg MP4</div>`
        : `<div class="stage-badge" data-stage="piper">1. Piper</div>
           <div class="stage-badge" data-stage="manim">2. Manim</div>
           <div class="stage-badge" data-stage="moviepy">3. MoviePy</div>
           <div class="stage-badge" data-stage="ffmpeg">4. FFmpeg</div>`;
    $("job-title").textContent = `Render: ${job.title}`;
    $("job-progress").value = job.progress || 0;
    $("job-message").textContent = job.message || job.status;
    $("job-logs").textContent = (job.logs || []).join("\n");
    $("job-logs").scrollTop = $("job-logs").scrollHeight;
    $("job-cancel-btn").hidden = !["queued", "running"].includes(job.status);

    document.querySelectorAll("#job-stages .stage-badge").forEach((b) => {
      const idx = order.indexOf(b.dataset.stage);
      b.classList.remove("active", "done");
      if (job.status === "completed") b.classList.add("done");
      else if (idx < curIdx) b.classList.add("done");
      else if (b.dataset.stage === job.stage) b.classList.add("active");
    });

    if (job.status === "completed" && job.video) {
      $("job-result").innerHTML = `
        <div class="job-done-banner">
          <span>✓ MP4 ready (${fmtDuration(job.video.duration)}, ${fmtSize(job.video.size_bytes)})</span>
          <button class="btn-primary sm" type="button" id="watch-new-video">▶ Watch</button>
        </div>`;
      $("watch-new-video").onclick = () => openVideoModal(job.video);
    } else if (job.status === "failed" || job.status === "cancelled") {
      $("job-result").innerHTML = `<div class="job-err-banner">${escapeHtml(job.error || job.message)}</div>`;
    }
  }

  $("render-btn").onclick = startRender;
  $("job-cancel-btn").onclick = async () => {
    if (!state.activeJobId) return;
    await fetch(`/api/jobs/${state.activeJobId}/cancel`, { method: "POST" });
  };

  // --- Video Library ---
  async function loadVideos() {
    try {
      const res = await fetch("/api/videos");
      const data = await res.json();
      state.videos = data.videos || [];
      $("badge-videos").textContent = String(state.videos.length);
      renderLibrary();
    } catch {}
  }

  function renderLibrary() {
    const grid = $("video-grid");
    if (!state.videos.length) {
      grid.innerHTML = `<div class="empty-state">No rendered videos yet. Open Create Lesson or Video Studio to build your first MP4.</div>`;
      return;
    }
    grid.innerHTML = "";
    state.videos.forEach((v) => {
      const card = document.createElement("div");
      card.className = "video-card";
      card.innerHTML = `
        <div class="video-thumb">
          ${v.thumbnail ? `<img src="${escapeHtml(v.thumbnail)}" alt="${escapeHtml(v.title)}" />` : ""}
          <div class="play-overlay">▶</div>
          <span class="dur-badge">${fmtDuration(v.duration)}</span>
        </div>
        <div class="video-body">
          <strong style="font-size:0.98rem;">${escapeHtml(v.title)}</strong>
          <div class="video-meta">
            <span class="video-tag">${escapeHtml(v.topic)}</span>
            <span class="video-tag">${escapeHtml(v.engine || "demo")}</span>
            <span>${escapeHtml(v.quality)}</span>
            <span>${fmtSize(v.size_bytes)}</span>
          </div>
          <div class="video-card-actions">
            <button class="btn-primary sm" data-act="watch" type="button">Watch</button>
            <button class="btn-soft sm" data-act="edit" type="button">Edit</button>
            <a class="btn-ghost sm" href="/api/videos/${escapeHtml(v.id)}/download" download>Download</a>
          </div>
        </div>
      `;
      card.querySelector(".video-thumb").onclick = () => openVideoModal(v);
      card.querySelector("[data-act='watch']").onclick = () => openVideoModal(v);
      card.querySelector("[data-act='edit']").onclick = () => openInStudio(v.lesson);
      grid.append(card);
    });
  }

  $("refresh-library-btn").onclick = loadVideos;

  function openVideoModal(video) {
    state.modalVideo = video;
    $("vm-title").textContent = video.title;
    $("vm-meta").textContent = `${video.topic} · ${fmtDuration(video.duration)} · ${fmtSize(video.size_bytes)} · ${video.quality} · theme: ${video.theme}`;
    $("vm-player").src = video.url;
    $("vm-download").href = `/api/videos/${video.id}/download`;
    $("vm-download").download = video.filename;
    const srtLink = $("vm-srt");
    if (video.srt_filename) {
      srtLink.href = `/api/videos/${video.id}/subtitles`;
      srtLink.download = video.srt_filename;
      srtLink.hidden = false;
    } else {
      srtLink.hidden = true;
    }
    const ch = $("vm-chapters");
    ch.innerHTML = (video.lesson?.scenes || [])
      .map((s, idx) => `<div class="chapter-item"><strong>Scene ${idx + 1}:</strong> ${escapeHtml(s.say)}</div>`)
      .join("");
    $("video-modal").hidden = false;
    $("vm-player").play().catch(() => {});
  }

  function closeVideoModal() {
    $("vm-player").pause();
    $("vm-player").src = "";
    $("video-modal").hidden = true;
    state.modalVideo = null;
  }

  $("vm-close").onclick = closeVideoModal;
  $("video-modal").onclick = (e) => {
    if (e.target === $("video-modal")) closeVideoModal();
  };
  $("vm-edit").onclick = () => {
    if (!state.modalVideo) return;
    const lesson = state.modalVideo.lesson;
    closeVideoModal();
    openInStudio(lesson);
  };
  $("vm-delete").onclick = async () => {
    if (!state.modalVideo) return;
    if (!confirm(`Delete "${state.modalVideo.title}" from the Library?`)) return;
    await fetch(`/api/videos/${state.modalVideo.id}`, { method: "DELETE" });
    closeVideoModal();
    loadVideos();
  };

  // --- Boot ---
  async function boot() {
    updateEngineUI();
    renderChatLog();
    await Promise.all([loadStatus(), loadDemos(), loadVideos(), loadChats()]);
    if (state.lesson) renderStudio();
  }
  boot();
})();
