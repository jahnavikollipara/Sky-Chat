/* Procedural animated sky canvas with drifting layered clouds and flocks of birds.
 * Upgraded from the original sky-chat.html canvas with manual theme toggle support. */
(() => {
  const cv = document.getElementById("sky");
  if (!cv) return;
  const g = cv.getContext("2d");
  const systemDark = matchMedia("(prefers-color-scheme: dark)");
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const isDark = () => {
    const attr = document.documentElement.getAttribute("data-theme");
    if (attr === "dark") return true;
    if (attr === "light") return false;
    return systemDark.matches;
  };

  const rnd = (x, y) => {
    const n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
    return n - Math.floor(n);
  };

  function noise(x, y, p) {
    const i = Math.floor(x);
    const j = Math.floor(y);
    const f = x - i;
    const h = y - j;
    const u = f * f * (3 - 2 * f);
    const v = h * h * (3 - 2 * h);
    const a = ((i % p) + p) % p;
    const b = (((i + 1) % p) + p) % p;
    return (
      (rnd(a, j) * (1 - u) + rnd(b, j) * u) * (1 - v) +
      (rnd(a, j + 1) * (1 - u) + rnd(b, j + 1) * u) * v
    );
  }

  function makeLayer(seed, cut) {
    const c = document.createElement("canvas");
    c.width = 512;
    c.height = 256;
    const x = c.getContext("2d");
    const im = x.createImageData(512, 256);
    for (let j = 0; j < 256; j++) {
      for (let i = 0; i < 512; i++) {
        let n = 0;
        let a = 0.5;
        let f = 5;
        for (let o = 0; o < 6; o++) {
          n += a * noise((i / 512) * f, (j / 256) * f * 1.6 + seed, f);
          a *= 0.52;
          f *= 2;
        }
        const k = (j * 512 + i) * 4;
        const al = Math.min(1, Math.max(0, (n - cut) * 4)) * Math.sin((Math.PI * j) / 256);
        im.data.set([255, 255, 255, al * 235], k);
      }
    }
    x.putImageData(im, 0, 0);
    return c;
  }

  const far = makeLayer(3, 0.52);
  const near = makeLayer(41, 0.56);
  let birds = [];
  let nextFlock = 1.2;
  let last = 0;

  function spawnFlock() {
    const n = 3 + ((Math.random() * 5) | 0);
    const y = innerHeight * (0.08 + Math.random() * 0.45);
    const s = 5 + Math.random() * 6;
    for (let i = 0; i < n; i++) {
      birds.push({
        x: -30 - i * s * 3 - Math.random() * 20,
        y: y + (i % 2 ? 1 : -1) * i * s * 1.2,
        s: s * (0.8 + Math.random() * 0.3),
        p: Math.random() * 6,
        v: 42 + s * 4,
      });
    }
  }

  function frame(ms) {
    const t = ms / 1000;
    const dt = Math.min(0.05, Math.max(0, t - last));
    last = t;

    const w = (cv.width = innerWidth);
    const h = (cv.height = innerHeight);
    const d = isDark();

    const gr = g.createLinearGradient(0, 0, 0, h);
    (d ? ["#050b1d", "#132345", "#2d3c5e"] : ["#2563ab", "#6da9df", "#e6f1fa"]).forEach(
      (color, idx) => gr.addColorStop(idx / 2, color)
    );
    g.fillStyle = gr;
    g.fillRect(0, 0, w, h);

    [
      [far, 6, 0, 0.72, 0.65],
      [near, 13, 0.34, 0.66, 0.92],
    ].forEach(([img, speed, yOff, hh, alpha]) => {
      const cw = Math.max(w * 1.3, 920);
      const offset = (t * speed) % cw;
      g.globalAlpha = d ? alpha * 0.16 : alpha;
      for (let x = offset - cw; x < w; x += cw) {
        g.drawImage(img, x, h * yOff, cw + 1, h * hh);
      }
    });
    g.globalAlpha = 1;

    if (!still && t > nextFlock) {
      spawnFlock();
      nextFlock = t + 10 + Math.random() * 11;
    }

    g.strokeStyle = d ? "rgba(186, 212, 255, 0.35)" : "rgba(28, 43, 61, 0.6)";
    g.lineCap = "round";
    birds.forEach((b) => {
      b.x += b.v * dt;
      const flap = Math.sin(t * 7 + b.p) * b.s * 0.58;
      const y = b.y + Math.sin(t + b.p) * 5;
      g.lineWidth = b.s * 0.16;
      g.beginPath();
      g.moveTo(b.x - b.s, y - flap);
      g.quadraticCurveTo(b.x - b.s * 0.4, y - b.s * 0.34 - flap * 0.3, b.x, y);
      g.quadraticCurveTo(b.x + b.s * 0.4, y - b.s * 0.34 - flap * 0.3, b.x + b.s, y - flap);
      g.stroke();
    });
    birds = birds.filter((b) => b.x < w + 50);

    if (!still) requestAnimationFrame(frame);
  }

  requestAnimationFrame(frame);
  if (still) {
    addEventListener("resize", () => requestAnimationFrame(frame));
    window.addEventListener("sky-theme-change", () => requestAnimationFrame(frame));
  }
})();
