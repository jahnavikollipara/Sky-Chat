/* Interactive Lesson Stage Player supporting array, flow, bars, and concept layouts. */
(() => {
  let activeStop = () => {};

  function el(tag, cls, text, parent) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (parent) parent.append(node);
    return node;
  }

  function renderVisual(container, scene) {
    container.innerHTML = "";
    const items = Array.isArray(scene.items) ? scene.items : [];
    const layout = String(scene.layout || "array").toLowerCase();
    const active = Array.isArray(scene.active) && scene.active.length === 2 ? scene.active : null;
    const marks = scene.marks && typeof scene.marks === "object" ? scene.marks : {};

    const row = el("div", `stage-row layout-${layout}`, "", container);

    if (!items.length) {
      el("div", "stage-empty", "Text-only scene", row);
      return;
    }

    let maxNum = 1;
    if (layout === "bars") {
      const nums = items.map((x) => {
        const cleaned = String(x).replace(/[^0-9.]/g, "");
        return Math.max(0.5, parseFloat(cleaned) || 1);
      });
      maxNum = Math.max(...nums, 1);
    }

    items.forEach((val, idx) => {
      const isOff = active && (idx < active[0] || idx > active[1]);
      const mark = marks[String(idx)];

      if (layout === "flow" && idx > 0) {
        el("span", "flow-arrow", "→", row);
      }

      if (layout === "bars") {
        const cleaned = String(val).replace(/[^0-9.]/g, "");
        const n = Math.max(0.5, parseFloat(cleaned) || 1);
        const col = el("div", "bar-col" + (isOff ? " off" : "") + (mark ? " hit" : ""), "", row);
        el("span", "bar-val", val, col);
        const bar = el("div", "bar-fill", "", col);
        bar.style.height = `${Math.round(28 + (n / maxNum) * 92)}px`;
        if (mark) el("small", "bar-mark", mark, col);
        return;
      }

      const cls =
        (layout === "flow" ? "flow-card" : layout === "concept" ? "concept-card" : "cell") +
        (isOff ? " off" : "") +
        (mark ? " hit" : "");
      const box = el("div", cls, val, row);
      if (mark) el("small", "mark-tag", mark, box);
    });
  }

  function mountPlayer(container, lesson, options = {}) {
    const compact = Boolean(options.compact);
    const showActions = Boolean(options.onEdit || options.onRender);
    const theme = options.theme || "whiteboard";
    const startIndex = Math.max(0, Math.min(options.sceneIndex || 0, (lesson.scenes?.length || 1) - 1));

    container.innerHTML = "";
    container.classList.add("lesson-player");

    const card = el("div", `player-card theme-${theme}` + (compact ? " compact" : ""), "", container);

    const head = el("div", "player-head", "", card);
    const titleWrap = el("div", "", "", head);
    if (lesson.topic) el("span", "player-topic", lesson.topic, titleWrap);
    el("strong", "player-title", lesson.title || "Visual Lesson", titleWrap);
    const counter = el("span", "player-counter", "", head);

    const dots = el("div", "player-dots", "", card);
    const stage = el("div", "player-stage", "", card);
    const visual = el("div", "player-visual", "", stage);
    const formula = el("div", "player-formula", "", stage);
    const cap = el("p", "player-caption", "", stage);

    const bar = el("progress", "player-progress", "", card);
    const controls = el("div", "player-controls", "", card);

    const nav = el("div", "player-nav", "", controls);
    const backBtn = el("button", "btn-ghost sm", "← Prev", nav);
    const playBtn = el("button", "btn-primary sm", "▶ Play", nav);
    const nextBtn = el("button", "btn-ghost sm", "Next →", nav);
    const voiceBtn = el("button", "btn-ghost sm", "🔊 Voice", nav);

    const scenes = Array.isArray(lesson.scenes) && lesson.scenes.length ? lesson.scenes : [{ say: "No scenes yet.", items: [] }];
    const n = scenes.length;
    bar.max = n;

    let i = startIndex;
    let playing = false;
    let sound = true;
    let runId = 0;
    let timer = null;

    const dotBtns = scenes.map((_, idx) => {
      const b = el("button", "dot", "", dots);
      b.type = "button";
      b.title = `Scene ${idx + 1}`;
      b.onclick = () => {
        stopIt();
        i = idx;
        show();
        options.onSceneChange?.(i);
      };
      return b;
    });

    function show() {
      const scene = scenes[i] || { say: "", items: [] };
      renderVisual(visual, scene);
      if (scene.formula) {
        formula.textContent = scene.formula;
        formula.hidden = false;
      } else {
        formula.hidden = true;
      }
      cap.textContent = scene.say || "";
      counter.textContent = `Scene ${i + 1} / ${n}`;
      bar.value = i + 1;
      dotBtns.forEach((d, idx) => d.classList.toggle("active", idx === i));
    }

    function stopIt() {
      runId++;
      playing = false;
      clearTimeout(timer);
      window.speechSynthesis?.cancel();
      playBtn.textContent = "▶ Play";
    }

    function step() {
      show();
      options.onSceneChange?.(i);
      const id = runId;
      const text = String(scenes[i].say || "");
      const done = () => {
        if (id !== runId) return;
        runId++;
        clearTimeout(timer);
        if (i < n - 1) {
          i++;
          timer = setTimeout(step, 550);
        } else {
          stopIt();
        }
      };

      if (sound && window.speechSynthesis && text) {
        const u = new SpeechSynthesisUtterance(text);
        u.rate = 0.96;
        u.onend = done;
        u.onerror = done;
        window.speechSynthesis.speak(u);
        timer = setTimeout(done, 4500 + text.length * 130);
      } else {
        timer = setTimeout(done, 2200 + text.length * 55);
      }
    }

    function start() {
      activeStop();
      activeStop = stopIt;
      if (i >= n - 1) i = 0;
      playing = true;
      playBtn.textContent = "❚❚ Pause";
      step();
    }

    playBtn.type = backBtn.type = nextBtn.type = voiceBtn.type = "button";
    playBtn.onclick = () => (playing ? stopIt() : start());
    backBtn.onclick = () => {
      stopIt();
      i = Math.max(0, i - 1);
      show();
      options.onSceneChange?.(i);
    };
    nextBtn.onclick = () => {
      stopIt();
      i = Math.min(n - 1, i + 1);
      show();
      options.onSceneChange?.(i);
    };
    voiceBtn.onclick = () => {
      stopIt();
      sound = !sound;
      voiceBtn.textContent = sound ? "🔊 Voice" : "🔇 Muted";
    };

    if (showActions) {
      const actions = el("div", "player-actions", "", controls);
      if (options.onEdit) {
        const editBtn = el("button", "btn-soft sm", "✎ Edit in Studio", actions);
        editBtn.type = "button";
        editBtn.onclick = () => {
          stopIt();
          options.onEdit(lesson);
        };
      }
      if (options.onRender) {
        const renBtn = el("button", "btn-accent sm", "🎬 Render MP4", actions);
        renBtn.type = "button";
        renBtn.onclick = () => {
          stopIt();
          options.onRender(lesson);
        };
      }
    }

    show();
    return {
      stop: stopIt,
      setScene(idx) {
        stopIt();
        i = Math.max(0, Math.min(idx, n - 1));
        show();
      },
      setTheme(nextTheme) {
        card.className = `player-card theme-${nextTheme}` + (compact ? " compact" : "");
      },
    };
  }

  window.SkyPlayer = {
    mount: mountPlayer,
    stopAll: () => activeStop(),
  };
})();
