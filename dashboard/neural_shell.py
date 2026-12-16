"""3D rotating particle-torus Neural Shell visualization with curved signal splines."""
from __future__ import annotations

import json
from typing import Any


def build_neural_shell_html(
    *,
    title: str = "NEURAL SHELL",
    subtitle: str = "ADAPTIVE GATEWAY · SIGNAL TOPOLOGY",
    badges: list[str] | None = None,
    inputs: list[dict[str, Any]] | None = None,
    outputs: list[dict[str, Any]] | None = None,
    active: bool = True,
    height: int = 370,
) -> str:
    """Return self-contained HTML/JS for a 3D particle torus with live input/output signal curves."""
    payload = json.dumps(
        {
            "title": title,
            "subtitle": subtitle,
            "badges": badges or [],
            "inputs": inputs or [],
            "outputs": outputs or [],
            "active": bool(active),
        }
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Chakra+Petch:ital,wght@0,500;0,600;0,700;1,600;1,700&family=Orbitron:wght@600;700;800;900&display=swap" rel="stylesheet" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 100%;
    height: 100%;
    overflow: hidden;
    background: transparent;
    font-family: 'Chakra Petch', 'Segoe UI', sans-serif;
    color: #e8eef7;
    user-select: none;
  }}
  .shell-frame {{
    position: relative;
    width: 100%;
    height: {int(height)}px;
    border-radius: 14px;
    overflow: hidden;
    border: 1.25px solid #866bb3;
    background:
      radial-gradient(circle at 50% 54%, rgba(167, 139, 250, 0.16), transparent 48%),
      radial-gradient(circle at 22% 50%, rgba(102, 227, 187, 0.08), transparent 42%),
      radial-gradient(circle at 80% 50%, rgba(243, 190, 105, 0.08), transparent 42%),
      linear-gradient(180deg, #322354 0%, #241840 55%, #1c1233 100%);
    box-shadow: 0 10px 28px rgba(45, 36, 70, 0.16);
  }}
  .grid-overlay {{
    position: absolute;
    inset: 0;
    pointer-events: none;
    background-image:
      linear-gradient(rgba(196, 181, 253, 0.075) 1px, transparent 1px),
      linear-gradient(90deg, rgba(196, 181, 253, 0.075) 1px, transparent 1px);
    background-size: 32px 32px;
  }}
  .topbar {{
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 36px;
    padding: 0 14px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid rgba(196, 181, 253, 0.18);
    background: rgba(34, 22, 59, 0.78);
    z-index: 3;
    pointer-events: none;
  }}
  .title-group {{
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 11px;
    letter-spacing: 0.08em;
  }}
  .diamond {{
    width: 8px;
    height: 8px;
    transform: rotate(45deg);
    background: #66e3bb;
    box-shadow: 0 0 10px rgba(102, 227, 187, 0.8);
  }}
  .diamond.idle {{
    background: #f3be69;
    box-shadow: 0 0 8px rgba(243, 190, 105, 0.7);
  }}
  .title-main {{
    font-family: 'Orbitron', 'Chakra Petch', sans-serif;
    font-weight: 800;
    letter-spacing: 0.06em;
    transform: skewX(-11deg);
    color: #e8eef7;
  }}
  .title-sub {{
    color: #bfb2dc;
    font-size: 10px;
    letter-spacing: 0.05em;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  @media (max-width: 820px) {{
    .title-sub {{ display: none; }}
  }}
  .badges {{
    display: flex;
    gap: 7px;
    align-items: center;
  }}
  .pill {{
    font-size: 10px;
    letter-spacing: 0.05em;
    color: #ddd6fe;
    background: rgba(49, 34, 82, 0.88);
    border: 1px solid rgba(196, 181, 253, 0.28);
    padding: 3px 8px;
    border-radius: 6px;
  }}
  canvas {{
    position: relative;
    display: block;
    width: 100%;
    height: 100%;
    z-index: 2;
  }}
</style>
</head>
<body>
<div class="shell-frame">
  <div class="grid-overlay"></div>
  <div class="topbar">
    <div class="title-group">
      <span class="diamond {'idle' if not active else ''}"></span>
      <span class="title-main" id="shellTitle"></span>
      <span class="title-sub" id="shellSub"></span>
    </div>
    <div class="badges" id="shellBadges"></div>
  </div>
  <canvas id="shellCanvas"></canvas>
</div>
<script>
(() => {{
  const DATA = {payload};
  document.getElementById("shellTitle").textContent = DATA.title;
  document.getElementById("shellSub").textContent = DATA.subtitle;
  const badgeBox = document.getElementById("shellBadges");
  for (const b of DATA.badges) {{
    const el = document.createElement("span");
    el.className = "pill";
    el.textContent = b;
    badgeBox.appendChild(el);
  }}

  const canvas = document.getElementById("shellCanvas");
  const ctx = canvas.getContext("2d");

  // Deterministic PRNG for repeatable neural torus particle shell.
  let seed = 902107;
  const rand = () => {{
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  }};
  const lerp = (a, b, t) => a + (b - a) * t;
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  // Build 3D torus particles + radial filament spikes.
  const particles = [];
  const spikes = [];
  const R = 104;
  const rTube = 42;
  const N_U = 46;
  const N_V = 22;

  for (let iu = 0; iu < N_U; iu++) {{
    const u0 = (iu / N_U) * Math.PI * 2;
    for (let iv = 0; iv < N_V; iv++) {{
      const v0 = (iv / N_V) * Math.PI * 2;
      const u = u0 + (rand() - 0.5) * 0.09;
      const v = v0 + (rand() - 0.5) * 0.14;
      const wave = 1 + 0.045 * Math.sin(u * 5 + v * 3);
      const rad = rTube * wave;
      const x = (R + rad * Math.cos(v)) * Math.cos(u);
      const y = rad * Math.sin(v);
      const z = (R + rad * Math.cos(v)) * Math.sin(u);

      const tone = rand();
      let color;
      if (tone < 0.36) color = [96, 165, 250];       // electric blue
      else if (tone < 0.66) color = [56, 214, 245];  // cyan
      else if (tone < 0.86) color = [102, 227, 187]; // ElasticLLM mint
      else if (tone < 0.95) color = [243, 190, 105]; // warm amber spark
      else color = [238, 246, 255];                  // crisp white crest

      particles.push({{
        x, y, z,
        size: lerp(1.05, 2.15, rand()),
        color,
        phase: rand() * Math.PI * 2,
        twinkle: rand() > 0.72,
      }});

      // Add subtle outward radial spikes on select outer-rim nodes (like reference Neural Shell).
      if (Math.cos(v) > 0.52 && rand() < 0.13) {{
        const nx = Math.cos(v) * Math.cos(u);
        const ny = Math.sin(v);
        const nz = Math.cos(v) * Math.sin(u);
        const spikeLen = lerp(10, 26, rand());
        spikes.push({{
          x1: x, y1: y, z1: z,
          x2: x + nx * spikeLen,
          y2: y + ny * spikeLen,
          z2: z + nz * spikeLen,
          amber: rand() < 0.58,
          phase: rand() * Math.PI * 2,
        }});
      }}
    }}
  }}

  // Pointer parallax for interactive 3D tilt.
  let targetTiltX = 0.44;
  let targetTiltZ = 0.0;
  let tiltX = 0.44;
  let tiltZ = 0.0;
  canvas.addEventListener("mousemove", (e) => {{
    const rect = canvas.getBoundingClientRect();
    const nx = ((e.clientX - rect.left) / Math.max(1, rect.width) - 0.5) * 2;
    const ny = ((e.clientY - rect.top) / Math.max(1, rect.height) - 0.5) * 2;
    targetTiltX = 0.44 + ny * 0.14;
    targetTiltZ = nx * 0.10;
  }});
  canvas.addEventListener("mouseleave", () => {{
    targetTiltX = 0.44;
    targetTiltZ = 0.0;
  }});

  // Pulse states along input/output Bezier curves.
  const inCount = Math.max(1, DATA.inputs.length);
  const outCount = Math.max(1, DATA.outputs.length);
  const inPulses = [];
  const outPulses = [];
  for (let i = 0; i < inCount * 2; i++) {{
    inPulses.push({{
      idx: i % inCount,
      t: (i / (inCount * 2)) + rand() * 0.25,
      speed: DATA.active ? lerp(0.35, 0.62, rand()) : lerp(0.14, 0.26, rand()),
    }});
  }}
  for (let i = 0; i < outCount * 2; i++) {{
    outPulses.push({{
      idx: i % outCount,
      t: (i / (outCount * 2)) + rand() * 0.25,
      speed: DATA.active ? lerp(0.32, 0.56, rand()) : lerp(0.14, 0.25, rand()),
    }});
  }}

  function resize() {{
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {{
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }}
  }}

  function colorRGB(hex, fallback) {{
    if (!hex || typeof hex !== "string" || !hex.startsWith("#") || hex.length !== 7) return fallback;
    return [
      parseInt(hex.slice(1, 3), 16),
      parseInt(hex.slice(3, 5), 16),
      parseInt(hex.slice(5, 7), 16),
    ];
  }}

  function evalCubic(p0, p1, p2, p3, t) {{
    const mt = 1 - t;
    const mt2 = mt * mt;
    const t2 = t * t;
    return [
      mt2 * mt * p0[0] + 3 * mt2 * t * p1[0] + 3 * mt * t2 * p2[0] + t2 * t * p3[0],
      mt2 * mt * p0[1] + 3 * mt2 * t * p1[1] + 3 * mt * t2 * p2[1] + t2 * t * p3[1],
    ];
  }}

  function drawCard(x, y, w, h, item, alignRight) {{
    const rgb = colorRGB(item.color, [102, 227, 187]);
    ctx.save();
    ctx.fillStyle = "rgba(38, 25, 66, 0.88)";
    ctx.strokeStyle = `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0.34)`;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, 8);
    ctx.fill();
    ctx.stroke();

    // Accent bar
    ctx.fillStyle = `rgb(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}})`;
    ctx.beginPath();
    ctx.roundRect(alignRight ? x + w - 3 : x, y + 6, 3, h - 12, 2);
    ctx.fill();

    // Measure sub tag first so label never collides with it
    let subW = 0;
    const subText = item.sub ? String(item.sub) : "";
    if (subText) {{
      ctx.font = "600 8.5px 'Chakra Petch', 'Segoe UI', sans-serif";
      subW = Math.min(ctx.measureText(subText).width, w * 0.36);
      ctx.fillStyle = `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0.92)`;
      ctx.textAlign = "right";
      ctx.fillText(subText, x + w - 9, y + 14.5, subW);
    }}

    // Label (clipped safely before subText)
    ctx.font = "600 9px 'Chakra Petch', 'Segoe UI', sans-serif";
    ctx.fillStyle = "#bfb2dc";
    ctx.textAlign = "left";
    const maxLabelW = Math.max(40, w - 22 - (subW ? subW + 8 : 0));
    ctx.fillText(String(item.label || "").toUpperCase(), x + 10, y + 14.5, maxLabelW);

    // Value
    ctx.font = "italic 700 11px 'Orbitron', 'Chakra Petch', sans-serif";
    ctx.fillStyle = "#eef4fc";
    ctx.fillText(String(item.value || "—"), x + 10, y + 31, w - 20);

    // Subtle progress bar if ratio provided
    if (typeof item.ratio === "number") {{
      const barW = w - 20;
      const barY = y + h - 7;
      ctx.fillStyle = "rgba(155, 177, 207, 0.14)";
      ctx.fillRect(x + 10, barY, barW, 2.5);
      ctx.fillStyle = `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0.85)`;
      ctx.fillRect(x + 10, barY, barW * clamp(item.ratio, 0.04, 1), 2.5);
    }}
    ctx.restore();
  }}

  function project3D(x, y, z, rotY, tX, tZ, cx, cy, scale) {{
    // Rotate Y
    const cosY = Math.cos(rotY);
    const sinY = Math.sin(rotY);
    const x1 = x * cosY - z * sinY;
    const z1 = x * sinY + z * cosY;
    // Rotate X tilt
    const cosX = Math.cos(tX);
    const sinX = Math.sin(tX);
    const y2 = y * cosX - z1 * sinX;
    const z2 = y * sinX + z1 * cosX;
    // Subtle Z tilt
    const cosZ = Math.cos(tZ);
    const sinZ = Math.sin(tZ);
    const x3 = x1 * cosZ - y2 * sinZ;
    const y3 = x1 * sinZ + y2 * cosZ;

    const fov = 420;
    const persp = fov / (fov + z2 + 120);
    return {{
      sx: cx + x3 * persp * scale,
      sy: cy + y3 * persp * scale,
      z: z2,
      persp,
    }};
  }}

  let last = performance.now();
  function frame(now) {{
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const t = now * 0.001;
    resize();

    tiltX = lerp(tiltX, targetTiltX, 0.08);
    tiltZ = lerp(tiltZ, targetTiltZ, 0.08);

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.width / dpr;
    const h = canvas.height / dpr;
    const topPad = 46;
    const bodyH = h - topPad - 10;

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, w, h);

    const cx = w * 0.5;
    const cy = topPad + bodyH * 0.51;
    const torusScale = clamp(Math.min(w / 760, bodyH / 280), 0.65, 1.38);

    // Side card columns (hide side cards gracefully on ultra-narrow viewports < 560px)
    const showSides = w >= 560;
    const cardW = clamp(w * 0.21, 168, 224);
    const cardH = 44;
    const leftX = 14;
    const rightX = w - cardW - 14;

    const inAnchors = [];
    const outAnchors = [];

    if (showSides) {{
      const inStep = DATA.inputs.length > 1 ? (bodyH - cardH - 12) / (DATA.inputs.length - 1) : 0;
      for (let i = 0; i < DATA.inputs.length; i++) {{
        const cyCard = DATA.inputs.length === 1 ? cy - cardH * 0.5 : topPad + 6 + i * inStep;
        drawCard(leftX, cyCard, cardW, cardH, DATA.inputs[i], false);
        inAnchors.push({{
          x: leftX + cardW,
          y: cyCard + cardH * 0.5,
          color: colorRGB(DATA.inputs[i].color, [102, 227, 187]),
        }});
      }}

      const outStep = DATA.outputs.length > 1 ? (bodyH - cardH - 12) / (DATA.outputs.length - 1) : 0;
      for (let i = 0; i < DATA.outputs.length; i++) {{
        const cyCard = DATA.outputs.length === 1 ? cy - cardH * 0.5 : topPad + 6 + i * outStep;
        drawCard(rightX, cyCard, cardW, cardH, DATA.outputs[i], true);
        outAnchors.push({{
          x: rightX,
          y: cyCard + cardH * 0.5,
          color: colorRGB(DATA.outputs[i].color, [131, 170, 255]),
        }});
      }}
    }}

    // Curved signal splines connecting left inputs -> torus & torus -> right outputs
    const torusLeftX = cx - 96 * torusScale;
    const torusRightX = cx + 96 * torusScale;

    if (showSides) {{
      for (let i = 0; i < inAnchors.length; i++) {{
        const a = inAnchors[i];
        const frac = inAnchors.length > 1 ? (i / (inAnchors.length - 1) - 0.5) : 0;
        const tx = torusLeftX + Math.abs(frac) * 28 * torusScale;
        const ty = cy + frac * 54 * torusScale;
        const c1 = [lerp(a.x, tx, 0.45), a.y];
        const c2 = [lerp(a.x, tx, 0.62), ty];

        ctx.strokeStyle = `rgba(${{a.color[0]}},${{a.color[1]}},${{a.color[2]}},0.28)`;
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.bezierCurveTo(c1[0], c1[1], c2[0], c2[1], tx, ty);
        ctx.stroke();

        // Anchor dot
        ctx.fillStyle = `rgba(${{a.color[0]}},${{a.color[1]}},${{a.color[2]}},0.9)`;
        ctx.beginPath();
        ctx.arc(a.x, a.y, 2.5, 0, Math.PI * 2);
        ctx.fill();

        a.curve = [[a.x, a.y], c1, c2, [tx, ty]];
      }}

      for (const p of inPulses) {{
        p.t += p.speed * dt;
        if (p.t > 1) p.t -= 1;
        const a = inAnchors[p.idx];
        if (!a || !a.curve) continue;
        const [px, py] = evalCubic(a.curve[0], a.curve[1], a.curve[2], a.curve[3], p.t);
        const g = ctx.createRadialGradient(px, py, 0, px, py, 7);
        g.addColorStop(0, "rgba(255,255,255,0.95)");
        g.addColorStop(0.4, `rgba(${{a.color[0]}},${{a.color[1]}},${{a.color[2]}},0.7)`);
        g.addColorStop(1, `rgba(${{a.color[0]}},${{a.color[1]}},${{a.color[2]}},0)`);
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(px, py, 7, 0, Math.PI * 2);
        ctx.fill();
      }}

      for (let i = 0; i < outAnchors.length; i++) {{
        const a = outAnchors[i];
        const frac = outAnchors.length > 1 ? (i / (outAnchors.length - 1) - 0.5) : 0;
        const sx = torusRightX - Math.abs(frac) * 28 * torusScale;
        const sy = cy + frac * 54 * torusScale;
        const c1 = [lerp(sx, a.x, 0.38), sy];
        const c2 = [lerp(sx, a.x, 0.55), a.y];

        ctx.strokeStyle = `rgba(${{a.color[0]}},${{a.color[1]}},${{a.color[2]}},0.28)`;
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        ctx.bezierCurveTo(c1[0], c1[1], c2[0], c2[1], a.x, a.y);
        ctx.stroke();

        ctx.fillStyle = `rgba(${{a.color[0]}},${{a.color[1]}},${{a.color[2]}},0.9)`;
        ctx.beginPath();
        ctx.arc(a.x, a.y, 2.5, 0, Math.PI * 2);
        ctx.fill();

        a.curve = [[sx, sy], c1, c2, [a.x, a.y]];
      }}

      for (const p of outPulses) {{
        p.t += p.speed * dt;
        if (p.t > 1) p.t -= 1;
        const a = outAnchors[p.idx];
        if (!a || !a.curve) continue;
        const [px, py] = evalCubic(a.curve[0], a.curve[1], a.curve[2], a.curve[3], p.t);
        const g = ctx.createRadialGradient(px, py, 0, px, py, 7);
        g.addColorStop(0, "rgba(255,255,255,0.95)");
        g.addColorStop(0.4, `rgba(${{a.color[0]}},${{a.color[1]}},${{a.color[2]}},0.7)`);
        g.addColorStop(1, `rgba(${{a.color[0]}},${{a.color[1]}},${{a.color[2]}},0)`);
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(px, py, 7, 0, Math.PI * 2);
        ctx.fill();
      }}
    }}

    // Soft core aura inside the torus center
    const coreGlow = ctx.createRadialGradient(cx, cy, 8, cx, cy, 130 * torusScale);
    coreGlow.addColorStop(0, "rgba(102, 227, 187, 0.14)");
    coreGlow.addColorStop(0.55, "rgba(56, 189, 248, 0.08)");
    coreGlow.addColorStop(1, "rgba(8, 15, 26, 0)");
    ctx.fillStyle = coreGlow;
    ctx.beginPath();
    ctx.arc(cx, cy, 130 * torusScale, 0, Math.PI * 2);
    ctx.fill();

    // Project & depth-sort 3D torus particles + radial spikes
    const rotY = t * (DATA.active ? 0.34 : 0.16);
    const drawList = [];

    for (const sp of spikes) {{
      const p1 = project3D(sp.x1, sp.y1, sp.z1, rotY, tiltX, tiltZ, cx, cy, torusScale);
      const p2 = project3D(sp.x2, sp.y2, sp.z2, rotY, tiltX, tiltZ, cx, cy, torusScale);
      drawList.push({{ kind: "spike", z: (p1.z + p2.z) * 0.5, p1, p2, sp }});
    }}

    for (const pt of particles) {{
      const p = project3D(pt.x, pt.y, pt.z, rotY, tiltX, tiltZ, cx, cy, torusScale);
      drawList.push({{ kind: "pt", z: p.z, p, pt }});
    }}

    drawList.sort((a, b) => b.z - a.z);

    for (const item of drawList) {{
      const depthFade = clamp((160 - item.z) / 280, 0.18, 1.0);
      if (item.kind === "spike") {{
        const pulse = 0.5 + 0.5 * Math.sin(t * 2.8 + item.sp.phase);
        const col = item.sp.amber ? "243, 190, 105" : "102, 227, 187";
        ctx.strokeStyle = `rgba(${{col}},${{(depthFade * (0.28 + 0.45 * pulse)).toFixed(3)}})`;
        ctx.lineWidth = 1.0;
        ctx.beginPath();
        ctx.moveTo(item.p1.sx, item.p1.sy);
        ctx.lineTo(item.p2.sx, item.p2.sy);
        ctx.stroke();

        ctx.fillStyle = `rgba(${{col}},${{(depthFade * (0.55 + 0.45 * pulse)).toFixed(3)}})`;
        ctx.beginPath();
        ctx.arc(item.p2.sx, item.p2.sy, 1.5 * item.p2.persp, 0, Math.PI * 2);
        ctx.fill();
      }} else {{
        const pt = item.pt;
        const tw = pt.twinkle ? (0.65 + 0.35 * Math.sin(t * 3.1 + pt.phase)) : 1.0;
        const alpha = clamp(depthFade * tw * 0.95, 0.12, 0.98);
        const rad = pt.size * item.p.persp * torusScale;
        ctx.fillStyle = `rgba(${{pt.color[0]}},${{pt.color[1]}},${{pt.color[2]}},${{alpha.toFixed(3)}})`;
        ctx.beginPath();
        ctx.arc(item.p.sx, item.p.sy, rad, 0, Math.PI * 2);
        ctx.fill();
      }}
    }}

    ctx.restore();
    requestAnimationFrame(frame);
  }}
  requestAnimationFrame(frame);
}})();
</script>
</body>
</html>
"""
