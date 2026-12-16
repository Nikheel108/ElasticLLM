"""Flowing animated spline line chart matching the Neural Shell aesthetic."""
from __future__ import annotations

import json
from typing import Any

import pandas as pd

_CHART_PALETTE = ["#38bdf8", "#f3be69", "#66e3bb", "#83aaff"]
_SERIES_COLORS = {
    "CPU %": "#38bdf8",
    "RAM %": "#f3be69",
    "GPU %": "#66e3bb",
    "Used": "#38bdf8",
    "Total": "#83aaff",
}


def build_trend_chart_html(
    frame: pd.DataFrame,
    x_name: str,
    y_names: list[str],
    *,
    alt: str = "",
    height: int = 245,
) -> str:
    """Return self-contained HTML/JS for a flowing, animated spline chart over real telemetry."""
    data = frame.reset_index() if frame.index.name == x_name else frame.copy()
    if data.empty or not y_names:
        return ""

    x_raw = data[x_name]
    if pd.api.types.is_datetime64_any_dtype(x_raw):
        labels = [ts.strftime("%H:%M:%S") if pd.notna(ts) else "" for ts in x_raw]
        short_labels = [ts.strftime("%H:%M") if pd.notna(ts) else "" for ts in x_raw]
    else:
        labels = [str(v) for v in x_raw]
        short_labels = labels

    series_payload: list[dict[str, Any]] = []
    max_val = 0.0
    is_percent = all(name.endswith("%") for name in y_names)
    for idx, name in enumerate(y_names):
        color = _SERIES_COLORS.get(name, _CHART_PALETTE[idx % len(_CHART_PALETTE)])
        vals: list[float | None] = []
        for raw in data[name]:
            if raw is None or pd.isna(raw):
                vals.append(None)
            else:
                v = float(raw)
                vals.append(round(v, 2))
                if v > max_val:
                    max_val = v
        series_payload.append({"name": str(name), "color": color, "values": vals})

    y_max = 100.0 if is_percent else max(1.0, max_val * 1.15)
    payload = json.dumps(
        {
            "labels": labels,
            "shortLabels": short_labels,
            "series": series_payload,
            "yMax": y_max,
            "isPercent": is_percent,
            "alt": alt,
        }
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@500;600;700&family=Orbitron:wght@600;700&display=swap" rel="stylesheet" />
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
  .chart-wrap {{
    position: relative;
    width: 100%;
    height: {int(height)}px;
    border-radius: 12px;
    border: 1.25px solid #866bb3;
    background:
      radial-gradient(circle at 50% 45%, rgba(167, 139, 250, 0.14), transparent 65%),
      linear-gradient(180deg, #322354 0%, #241840 55%, #1c1233 100%);
    box-shadow: 0 8px 24px rgba(45, 36, 70, 0.14);
    overflow: hidden;
  }}
  canvas {{
    display: block;
    width: 100%;
    height: 100%;
  }}
</style>
</head>
<body>
<div class="chart-wrap">
  <canvas id="trendCanvas" aria-label="{alt}"></canvas>
</div>
<script>
(() => {{
  const DATA = {payload};
  const canvas = document.getElementById("trendCanvas");
  const ctx = canvas.getContext("2d");

  const lerp = (a, b, t) => a + (b - a) * t;
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  function hexToRgb(hex) {{
    return [
      parseInt(hex.slice(1, 3), 16),
      parseInt(hex.slice(3, 5), 16),
      parseInt(hex.slice(5, 7), 16),
    ];
  }}

  // Build smooth Catmull-Rom cubic Bezier segments with overshoot clamping.
  function buildSplineSegments(points, yMinPx, yMaxPx) {{
    const segs = [];
    if (points.length < 2) return segs;
    const tension = 0.52;
    for (let i = 0; i < points.length - 1; i++) {{
      const p0 = points[Math.max(0, i - 1)];
      const p1 = points[i];
      const p2 = points[i + 1];
      const p3 = points[Math.min(points.length - 1, i + 2)];

      const cp1x = p1[0] + ((p2[0] - p0[0]) / 6) * tension * 2;
      const cp1y = clamp(p1[1] + ((p2[1] - p0[1]) / 6) * tension * 2, yMinPx, yMaxPx);
      const cp2x = p2[0] - ((p3[0] - p1[0]) / 6) * tension * 2;
      const cp2y = clamp(p2[1] - ((p3[1] - p1[1]) / 6) * tension * 2, yMinPx, yMaxPx);
      segs.push([p1, [cp1x, cp1y], [cp2x, cp2y], p2]);
    }}
    return segs;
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

  // Sample dense polyline along spline segments for silky comet-tail pulse travel.
  function sampleSplinePath(segs, samplesPerSeg = 6) {{
    const path = [];
    const cumLen = [0];
    if (!segs.length) return {{ path, cumLen, total: 0 }};
    path.push(segs[0][0]);
    for (const seg of segs) {{
      for (let k = 1; k <= samplesPerSeg; k++) {{
        const pt = evalCubic(seg[0], seg[1], seg[2], seg[3], k / samplesPerSeg);
        const prev = path[path.length - 1];
        const d = Math.hypot(pt[0] - prev[0], pt[1] - prev[1]);
        path.push(pt);
        cumLen.push(cumLen[cumLen.length - 1] + d);
      }}
    }}
    return {{ path, cumLen, total: cumLen[cumLen.length - 1] }};
  }}

  function pointAtDist(sampled, dist) {{
    const {{ path, cumLen, total }} = sampled;
    if (!path.length) return [0, 0];
    if (dist <= 0) return path[0];
    if (dist >= total) return path[path.length - 1];
    let lo = 0, hi = cumLen.length - 1;
    while (lo < hi - 1) {{
      const mid = (lo + hi) >> 1;
      if (cumLen[mid] <= dist) lo = mid;
      else hi = mid;
    }}
    const segLen = cumLen[hi] - cumLen[lo];
    const t = segLen > 0 ? (dist - cumLen[lo]) / segLen : 0;
    return [lerp(path[lo][0], path[hi][0], t), lerp(path[lo][1], path[hi][1], t)];
  }}

  const hiddenSeries = new Set();
  let legendHits = [];
  let hoverX = null;

  // Pulse states per series
  const pulses = [];
  DATA.series.forEach((s, si) => {{
    for (let k = 0; k < 2; k++) {{
      pulses.push({{
        seriesIdx: si,
        progress: k * 0.5 + si * 0.17,
        speed: 0.16 + si * 0.025,
      }});
    }}
  }});

  canvas.addEventListener("mousemove", (e) => {{
    const rect = canvas.getBoundingClientRect();
    hoverX = e.clientX - rect.left;
  }});
  canvas.addEventListener("mouseleave", () => {{ hoverX = null; }});
  canvas.addEventListener("click", (e) => {{
    const rect = canvas.getBoundingClientRect();
    const cx = e.clientX - rect.left;
    const cy = e.clientY - rect.top;
    for (const hit of legendHits) {{
      if (cx >= hit.x && cx <= hit.x + hit.w && cy >= hit.y && cy <= hit.y + hit.h) {{
        if (hiddenSeries.has(hit.name)) hiddenSeries.delete(hit.name);
        else if (hiddenSeries.size < DATA.series.length - 1) hiddenSeries.add(hit.name);
        return;
      }}
    }}
  }});

  function resize() {{
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {{
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }}
  }}

  let last = performance.now();
  function frame(now) {{
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const t = now * 0.001;
    resize();

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.width / dpr;
    const h = canvas.height / dpr;

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, w, h);

    const padL = 42;
    const padR = 18;
    const padT = 36;
    const padB = 26;
    const plotW = Math.max(40, w - padL - padR);
    const plotH = Math.max(40, h - padT - padB);
    const yMinPx = padT;
    const yMaxPx = padT + plotH;

    // 1. Horizontal & vertical subtle micro-grid
    const yTicks = 5;
    ctx.font = "600 10px 'Chakra Petch', sans-serif";
    for (let i = 0; i <= yTicks; i++) {{
      const frac = i / yTicks;
      const py = yMaxPx - frac * plotH;
      const val = Math.round(frac * DATA.yMax);

      ctx.strokeStyle = i === 0 ? "rgba(196, 181, 253, 0.28)" : "rgba(196, 181, 253, 0.10)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(padL, py);
      ctx.lineTo(padL + plotW, py);
      ctx.stroke();

      ctx.fillStyle = "#cbbde8";
      ctx.textAlign = "right";
      ctx.fillText(String(val), padL - 8, py + 3.5);
    }}

    const nPts = DATA.labels.length;
    const xTicks = Math.min(7, Math.max(2, Math.floor(plotW / 95)));
    if (nPts > 1) {{
      for (let i = 0; i <= xTicks; i++) {{
        const idx = Math.round((i / xTicks) * (nPts - 1));
        const px = padL + (idx / (nPts - 1)) * plotW;
        ctx.strokeStyle = "rgba(196, 181, 253, 0.08)";
        ctx.beginPath();
        ctx.moveTo(px, padT);
        ctx.lineTo(px, yMaxPx);
        ctx.stroke();

        ctx.fillStyle = "#cbbde8";
        ctx.textAlign = i === 0 ? "left" : (i === xTicks ? "right" : "center");
        ctx.fillText(DATA.shortLabels[idx] || "", px, yMaxPx + 15);
      }}
    }}

    // 2. Interactive centered legend
    legendHits = [];
    ctx.font = "600 11px 'Chakra Petch', sans-serif";
    let totalLegW = 0;
    const legMetrics = DATA.series.map((s) => {{
      const tw = ctx.measureText(s.name).width + 26;
      totalLegW += tw + 12;
      return tw;
    }});
    let lx = Math.max(padL, (w - totalLegW + 12) * 0.5);
    DATA.series.forEach((s, i) => {{
      const isHidden = hiddenSeries.has(s.name);
      const rgb = hexToRgb(s.color);
      ctx.globalAlpha = isHidden ? 0.38 : 1.0;
      ctx.fillStyle = `rgb(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}})`;
      ctx.beginPath();
      ctx.arc(lx + 6, 16, 4.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "rgba(255,255,255,0.45)";
      ctx.lineWidth = 1;
      ctx.stroke();

      ctx.fillStyle = "#cbd8ea";
      ctx.textAlign = "left";
      ctx.fillText(s.name, lx + 15, 19.5);
      legendHits.push({{ name: s.name, x: lx, y: 5, w: legMetrics[i], h: 22 }});
      lx += legMetrics[i] + 12;
    }});
    ctx.globalAlpha = 1.0;

    // 3. Draw flowing spline curves, subtle breathing wave & moving comet pulses
    const sampledBySeries = [];
    const ptsBySeries = [];

    DATA.series.forEach((s, si) => {{
      if (hiddenSeries.has(s.name)) {{
        sampledBySeries.push(null);
        ptsBySeries.push([]);
        return;
      }}
      const rgb = hexToRgb(s.color);
      const pts = [];
      for (let i = 0; i < nPts; i++) {{
        const v = s.values[i];
        if (v === null || v === undefined) continue;
        const px = nPts > 1 ? padL + (i / (nPts - 1)) * plotW : padL + plotW * 0.5;
        // Subtle organic vertical shimmer (< 0.8px) keeps slopes looking fluid without altering data.
        const ripple = Math.sin(t * 2.1 + i * 0.35 + si * 1.4) * 0.65;
        const py = clamp(yMaxPx - (v / DATA.yMax) * plotH + ripple, yMinPx, yMaxPx);
        pts.push([px, py, i, v]);
      }}
      ptsBySeries.push(pts);
      if (pts.length < 2) {{
        sampledBySeries.push(null);
        return;
      }}

      const segs = buildSplineSegments(pts, yMinPx, yMaxPx);
      const sampled = sampleSplinePath(segs, 6);
      sampledBySeries.push(sampled);

      // Area gradient fill under curve
      const areaGrad = ctx.createLinearGradient(0, padT, 0, yMaxPx);
      areaGrad.addColorStop(0, `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0.22)`);
      areaGrad.addColorStop(1, `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0.01)`);

      ctx.beginPath();
      ctx.moveTo(pts[0][0], yMaxPx);
      ctx.lineTo(pts[0][0], pts[0][1]);
      for (const seg of segs) {{
        ctx.bezierCurveTo(seg[1][0], seg[1][1], seg[2][0], seg[2][1], seg[3][0], seg[3][1]);
      }}
      ctx.lineTo(pts[pts.length - 1][0], yMaxPx);
      ctx.closePath();
      ctx.fillStyle = areaGrad;
      ctx.fill();

      // Base glowing spline stroke
      ctx.save();
      ctx.shadowBlur = 10;
      ctx.shadowColor = `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0.7)`;
      ctx.strokeStyle = `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0.88)`;
      ctx.lineWidth = 2.15;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (const seg of segs) {{
        ctx.bezierCurveTo(seg[1][0], seg[1][1], seg[2][0], seg[2][1], seg[3][0], seg[3][1]);
      }}
      ctx.stroke();

      // Traveling highlight shimmer wave along horizontal span
      const waveCenter = ((t * 0.22 + si * 0.38) % 1.35) - 0.175;
      const shimGrad = ctx.createLinearGradient(padL, 0, padL + plotW, 0);
      shimGrad.addColorStop(clamp(waveCenter - 0.12, 0, 1), "rgba(255,255,255,0)");
      shimGrad.addColorStop(clamp(waveCenter, 0, 1), "rgba(255,255,255,0.55)");
      shimGrad.addColorStop(clamp(waveCenter + 0.12, 0, 1), "rgba(255,255,255,0)");
      ctx.shadowBlur = 0;
      ctx.strokeStyle = shimGrad;
      ctx.lineWidth = 2.4;
      ctx.stroke();
      ctx.restore();

      // Live pulsing sonar beacon on latest rightmost point
      const tailPt = pts[pts.length - 1];
      const beacon = (t * 0.9 + si * 0.45) % 1;
      ctx.strokeStyle = `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},${{(0.7 * (1 - beacon)).toFixed(3)}})`;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.arc(tailPt[0], tailPt[1], 3 + beacon * 8, 0, Math.PI * 2);
      ctx.stroke();

      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(tailPt[0], tailPt[1], 2.4, 0, Math.PI * 2);
      ctx.fill();
    }});

    // 4. Traveling light orbs gliding along the curves
    for (const p of pulses) {{
      p.progress = (p.progress + p.speed * dt) % 1;
      const sampled = sampledBySeries[p.seriesIdx];
      if (!sampled || sampled.total <= 0) continue;
      const rgb = hexToRgb(DATA.series[p.seriesIdx].color);
      const dist = p.progress * sampled.total;

      for (let s = 4; s >= 0; s--) {{
        const d = Math.max(0, dist - s * 7);
        const [px, py] = pointAtDist(sampled, d);
        const fade = 1 - s / 5;
        ctx.fillStyle = `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},${{(0.85 * fade * fade).toFixed(3)}})`;
        ctx.beginPath();
        ctx.arc(px, py, 1.3 + 1.5 * fade, 0, Math.PI * 2);
        ctx.fill();
      }}
      const [hx, hy] = pointAtDist(sampled, dist);
      const orb = ctx.createRadialGradient(hx, hy, 0, hx, hy, 8);
      orb.addColorStop(0, "rgba(255, 255, 255, 0.96)");
      orb.addColorStop(0.4, `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0.72)`);
      orb.addColorStop(1, `rgba(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}},0)`);
      ctx.fillStyle = orb;
      ctx.beginPath();
      ctx.arc(hx, hy, 8, 0, Math.PI * 2);
      ctx.fill();
    }}

    // 5. Interactive hover crosshair & tooltip
    if (hoverX !== null && hoverX >= padL && hoverX <= padL + plotW && nPts > 1) {{
      const idx = clamp(Math.round(((hoverX - padL) / plotW) * (nPts - 1)), 0, nPts - 1);
      const snapX = padL + (idx / (nPts - 1)) * plotW;

      ctx.strokeStyle = "rgba(155, 177, 207, 0.35)";
      ctx.setLineDash([3, 3]);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(snapX, padT);
      ctx.lineTo(snapX, yMaxPx);
      ctx.stroke();
      ctx.setLineDash([]);

      const rows = [];
      DATA.series.forEach((s, si) => {{
        if (hiddenSeries.has(s.name)) return;
        const val = s.values[idx];
        if (val === null || val === undefined) return;
        const py = clamp(yMaxPx - (val / DATA.yMax) * plotH, yMinPx, yMaxPx);
        const rgb = hexToRgb(s.color);
        ctx.fillStyle = `rgb(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}})`;
        ctx.beginPath();
        ctx.arc(snapX, py, 4, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.2;
        ctx.stroke();
        rows.push({{ name: s.name, val: DATA.isPercent ? `${{val.toFixed(1)}}%` : val.toFixed(2), color: s.color }});
      }});

      if (rows.length) {{
        const boxW = 148;
        const boxH = 24 + rows.length * 17;
        const bx = snapX + boxW + 14 > w ? snapX - boxW - 10 : snapX + 10;
        const by = clamp(padT + 8, 6, h - boxH - 6);
        ctx.fillStyle = "rgba(34, 22, 59, 0.95)";
        ctx.strokeStyle = "rgba(196, 181, 253, 0.38)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.roundRect(bx, by, boxW, boxH, 8);
        ctx.fill();
        ctx.stroke();

        ctx.font = "600 10px 'Chakra Petch', sans-serif";
        ctx.fillStyle = "#cbbde8";
        ctx.textAlign = "left";
        ctx.fillText(DATA.labels[idx] || "", bx + 10, by + 15);

        rows.forEach((r, ri) => {{
          const ry = by + 32 + ri * 17;
          ctx.fillStyle = r.color;
          ctx.beginPath();
          ctx.arc(bx + 14, ry - 3.5, 3, 0, Math.PI * 2);
          ctx.fill();

          ctx.fillStyle = "#cbd8ea";
          ctx.textAlign = "left";
          ctx.fillText(r.name, bx + 22, ry);

          ctx.font = "700 10.5px 'Orbitron', 'Chakra Petch', sans-serif";
          ctx.fillStyle = "#eef4fc";
          ctx.textAlign = "right";
          ctx.fillText(r.val, bx + boxW - 10, ry);
          ctx.font = "600 10px 'Chakra Petch', sans-serif";
        }});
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
