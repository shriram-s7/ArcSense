/* ArcSense web app: deck.gl + MapLibre. Reads web/data/*.json made by the pipeline. */
(() => {
  const COL = { poor: [255, 77, 79], fair: [255, 176, 32], good: [46, 204, 154], unknown: [124, 135, 148] };
  const LABEL = { poor: "Poor", fair: "Fair", good: "Good", unknown: "Field check" };
  const S = { curves: [], roads: [], drives: [], summary: null, links: {}, scen: "0",
    filt: new Set(["poor", "fair"]), q: "", sel: null, dir: null, drive: null };
  const $ = (id) => document.getElementById(id);
  const fmt = (v, d = 0) => (v === null || v === undefined ? "–" : Number(v).toFixed(d));
  const cls = (c) => c["cls_" + S.scen] || "unknown";
  const gap = (c) => c["gap_" + S.scen];

  // top-down car, pointing north (up)
  const CAR_ICON = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="128" height="256" viewBox="0 0 128 256">
      <defs><radialGradient id="g" cx="50%" cy="0%" r="60%"><stop offset="0" stop-color="#fff6c8" stop-opacity=".9"/><stop offset="1" stop-color="#fff6c8" stop-opacity="0"/></radialGradient></defs>
      <path d="M20 4 L108 4 L84 60 L44 60 Z" fill="url(#g)"/>
      <rect x="30" y="52" width="68" height="150" rx="22" fill="#ff5a4e" stroke="#ffffff" stroke-width="5"/>
      <rect x="40" y="80" width="48" height="30" rx="8" fill="#1b2430"/>
      <rect x="40" y="150" width="48" height="26" rx="8" fill="#1b2430"/>
      <rect x="38" y="56" width="14" height="8" rx="3" fill="#fff6c8"/><rect x="76" y="56" width="14" height="8" rx="3" fill="#fff6c8"/>
      <rect x="38" y="190" width="14" height="7" rx="3" fill="#7a0d0d"/><rect x="76" y="190" width="14" height="7" rx="3" fill="#7a0d0d"/>
    </svg>`);

  // ---------------------------------------------------------------- map
  const BLANK = { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#0a0c0f" } }] };
  const map = new maplibregl.Map({ container: "map", style: BLANK, center: [78.15, 12.1], zoom: 9.3, pitch: 45,
    bearing: -12, attributionControl: { compact: true, customAttribution: "© OpenStreetMap contributors" } });
  fetch("https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json")
    .then((r) => (r.ok ? r.json() : null)).then((st) => st && map.setStyle(st)).catch(() => {});
  const overlay = new deck.MapboxOverlay({ interleaved: false, layers: [],
    getTooltip: ({ object, layer }) => {
      if (!object || !layer || !object.id || !object.road) return null;
      const c = object;
      return { html: `<b>#${c.rank} ${c.road}</b><br>R ${fmt(c.radius_m)} m · safe ${fmt(c.v_safe)} km/h<br>` +
        (gap(c) != null ? `arrives ${fmt(gap(c))} km/h too fast` : "map too coarse – field check"),
        style: { background: "#0e1116", color: "#e8edf2", border: "1px solid #232a33", borderRadius: "8px", fontSize: "12px" } };
    } });
  map.addControl(overlay);
  let zt = 0;
  map.on("zoom", () => { const n = performance.now(); if (S.curves.length && !S.drive && n - zt > 80) { zt = n; layers(); } });
  map.on("zoomend", () => S.curves.length && !S.drive && layers());
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-right");

  function layers() {
    const vis = visibleCurves();
    const L = [];
    if (S.summary && S.summary.boundary.length)
      L.push(new deck.PathLayer({ id: "boundary", data: S.summary.boundary, getPath: (d) => d,
        getColor: [255, 255, 255, 70], getWidth: 1.5, widthUnits: "pixels", getDashArray: [4, 3] }));
    L.push(new deck.PathLayer({ id: "roads", data: S.roads, getPath: (d) => d.path,
      getColor: (d) => (d.cls === "trunk" || d.cls === "motorway" ? [150, 165, 180, 150] : [110, 122, 135, 110]),
      getWidth: (d) => (d.cls === "trunk" || d.cls === "motorway" ? 2.2 : 1.4), widthUnits: "pixels", widthMinPixels: 1 }));
    L.push(new deck.PathLayer({ id: "curves", data: vis, getPath: (d) => d.path, pickable: true,
      getColor: (d) => [...COL[cls(d)], d === S.sel ? 255 : 235], getWidth: (d) => (d === S.sel ? 9 : 5),
      widthUnits: "pixels", capRounded: true, jointRounded: true, onClick: (i) => i.object && select(i.object, true),
      updateTriggers: { getColor: [S.scen, S.sel && S.sel.id], getWidth: [S.sel && S.sel.id] } }));
    const z = map.getZoom();
    const colScale = Math.min(1, Math.max(0.05, Math.pow(2, 10.5 - z)));
    if (!S.drive && z < 14)
    L.push(new deck.ColumnLayer({ id: "cols", data: vis.filter((d) => gap(d) > 10), pickable: true,
      getPosition: (d) => d.center, getElevation: (d) => Math.max(0, gap(d)) * 55, elevationScale: colScale,
      radius: 60 * Math.max(0.15, colScale), diskResolution: 14,
      extruded: true, getFillColor: (d) => [...COL[cls(d)], 200], material: { ambient: 0.6, diffuse: 0.6 },
      onClick: (i) => i.object && select(i.object, true), updateTriggers: { getElevation: S.scen, getFillColor: S.scen } }));
    if (S.drive && S.drive.pos) {
      const D = S.drive;
      L.push(new deck.IconLayer({ id: "car", data: [D], getPosition: (d) => d.pos, billboard: true,
        getIcon: () => ({ url: CAR_ICON, width: 128, height: 256, anchorY: 128 }), getSize: 84, sizeUnits: "pixels",
        getAngle: (d) => -((d.heading || 0) - (map.getBearing() || 0)), updateTriggers: { getAngle: [D.heading, D.brg] } }));
    }
    overlay.setProps({ layers: L });
  }

  // ---------------------------------------------------------------- data
  Promise.all(["summary", "curves", "roads", "drives"].map((n) => fetch(`data/${n}.json`).then((r) => r.json())))
    .then(([summary, curves, roads, drives]) => {
      Object.assign(S, { summary, curves, roads, drives });
      return fetch("links.json").then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
    })
    .then((links) => {
      S.links = links || {};
      $("loading").classList.add("hidden");
      const b = S.summary.bbox;
      map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: { top: 100, bottom: 60, left: 370, right: 40 }, pitch: 45, duration: 0 });
      renderKpis(); renderList(); renderLinks(); layers(); buildDriveSelect(); renderAbout();
    })
    .catch((e) => { $("loading").innerHTML = "Could not load data: " + e; });

  function visibleCurves() {
    const q = S.q.toLowerCase();
    return S.curves.filter((c) => S.filt.has(cls(c)) && (!q || c.road.toLowerCase().includes(q)));
  }

  function renderKpis() {
    const by = S.summary.by_class[S.scen] || {};
    const k = [["Carriageway km screened", fmt(S.summary.carriageway_km)], ["Curves measured", S.summary.curves],
      ["Poor", by.poor || 0, "poor"], ["Fair", by.fair || 0, "fair"]];
    $("kpis").innerHTML = k.map(([l, v, c]) => `<div class="kpi ${c || ""}"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("");
  }

  function renderList() {
    const vis = visibleCurves().slice().sort((a, b) => (gap(b) ?? -999) - (gap(a) ?? -999));
    $("rows").innerHTML = vis.slice(0, 400).map((c) => {
      const k = cls(c);
      const g = gap(c);
      return `<div class="row ${S.sel === c ? "sel" : ""}" data-id="${c.id}"><div class="rk">#${c.rank}</div>
        <div><div class="rd">${c.road}</div><div class="sub">${c.radius_confidence === "low" ? (c.at_junction ? "at a junction" : "radius not measurable") : `R ${fmt(c.radius_m)} m · safe ${fmt(c.v_safe)} km/h`} · ${c.terrain}</div></div>
        <span class="badge ${k}">${g != null ? "+" + fmt(Math.max(0, g)) + " km/h" : "check"}</span></div>`;
    }).join("") || `<div class="row"><div></div><div class="sub">No curves match the filters.</div></div>`;
  }
  $("rows").addEventListener("click", (e) => {
    const r = e.target.closest(".row");
    if (!r || !r.dataset.id) return;
    select(S.curves.find((c) => c.id === r.dataset.id), true);
  });

  // ---------------------------------------------------------------- detail
  function select(c, fly) {
    S.sel = c;
    S.dir = c.worst_direction || Object.keys(c.directions)[0] || null;
    renderDetail(); $("detail").scrollTop = 0; renderList(); layers();
    if (fly) map.flyTo({ center: c.center, zoom: 15.2, pitch: 55, duration: 1600 });
  }

  function renderDetail() {
    const c = S.sel;
    const el = $("detail");
    $("legend").classList.toggle("hidden", !!c || !!S.drive);
    if (!c) return el.classList.add("hidden");
    el.classList.remove("hidden");
    const k = cls(c);
    const d = S.dir ? c.directions[S.dir] : null;
    const sc = d ? d.scenarios[S.scen] : null;
    const dirs = Object.keys(c.directions);
    el.innerHTML = `<button class="x" id="closeD">×</button>
      <h2>#${c.rank} · ${c.road}</h2>
      <div class="meta">${c.divided ? "Divided carriageway" : "Two-way road"} · ${c.terrain} terrain · ${c.center[1].toFixed(5)}, ${c.center[0].toFixed(5)}</div>
      ${sc ? `<div class="verdict ${sc.cls}">
          ${c.advisory_kmh ? `<div class="sign">${c.advisory_kmh}</div>` : ""}
          <div><div class="big" style="color:rgb(${COL[sc.cls]})">${sc.gap > 0 ? "+" : ""}${fmt(sc.gap)} km/h</div>
          <div class="t">A driver ${S.scen === "0" ? "at the speed limit" : "going " + S.scen + " km/h over the limit"} arrives at ${fmt(sc.v_approach)} km/h into a curve that is safe at ${fmt(c.v_safe)} km/h. <b>${LABEL[sc.cls]}</b> (Lamm criterion).</div></div></div>`
      : `<div class="verdict"><div class="t">${c.at_junction ? "This bend is at a road junction: a turning movement, not a through-curve. <b>Assess as a junction.</b>" : "The map has too few points on this curve to measure its radius reliably. <b>Field check needed.</b>"}</div></div>`}
      ${dirs.length > 1 ? `<div class="dirtabs">${dirs.map((x) => `<button data-d="${x}" class="${x === S.dir ? "on" : ""}">${x}</button>`).join("")}</div>` : ""}
      <div class="grid">
        <div class="cell"><div class="l">Radius</div><div class="v">${c.radius_confidence === "low" ? "–" : fmt(c.radius_m)}<small> m</small><span class="conf ${c.radius_confidence}">${c.radius_confidence}</span></div></div>
        <div class="cell"><div class="l">Deflection</div><div class="v">${fmt(c.deflection_deg)}<small>°</small></div></div>
        <div class="cell"><div class="l">Safe speed</div><div class="v">${fmt(c.v_safe)}<small> km/h</small></div></div>
        <div class="cell"><div class="l">Arrival speed</div><div class="v">${sc ? fmt(sc.v_approach) : "–"}<small> km/h</small></div></div>
        <div class="cell"><div class="l">Brake from</div><div class="v">${sc ? fmt(sc.brake_m) : "–"}<small> m before</small></div></div>
        <div class="cell"><div class="l">Approach grade</div><div class="v">${d ? fmt(d.grade_pct, 1) : "–"}<small> %</small></div></div>
      </div>
      ${d ? `<h3>Speed approaching the curve (${S.dir})</h3><div class="chart">${chart(c, d)}</div>` : ""}
      <h3>Recommended low-cost fixes</h3>
      <ul class="fixes">${(sc ? fixesFor(sc.cls) : c.fixes).map((f) => `<li>${f}</li>`).join("")}</ul>
      <div class="act"><button id="woBtn" class="primary">Work order PDF</button><button id="gmBtn">Open in Google Maps</button></div>
      <div class="caveat">Radius from OpenStreetMap geometry (${c.radius_method}, ${c.map_vertices} map points). Superelevation assumed at IRC design maximum (${c.superelevation}); actual banking, surface and sight distance need a site check before treatment.</div>`;
    $("closeD").onclick = () => { S.sel = null; renderDetail(); renderList(); layers(); };
    el.querySelectorAll(".dirtabs button").forEach((b) => (b.onclick = () => { S.dir = b.dataset.d; renderDetail(); }));
    $("woBtn").onclick = () => workOrder(c);
    $("gmBtn").onclick = () => window.open(`https://www.google.com/maps/search/?api=1&query=${c.center[1]},${c.center[0]}`, "_blank");
  }

  const FIX = {
    good: ["No speed-related action needed; keep markings maintained"],
    fair: ["Curve warning sign with advisory speed plaque", "Refresh edge and centre lines; add raised pavement markers (cat's eyes)",
      "Delineator posts on the outside of the curve for night visibility"],
    poor: ["Chevron alignment signs through the curve", "Curve warning sign with advisory speed plaque on the approach",
      "Transverse bar markings / rumble strips on the approach", "Delineators and raised pavement markers for night visibility",
      "Refer for engineering review: superelevation and crash barrier"],
  };
  const fixesFor = (k) => FIX[k] || FIX.good;

  function chart(c, d) {
    const p = d.profile, W = 400, H = 190, m = { l: 34, r: 10, t: 12, b: 24 };
    const sc = d.scenarios[S.scen];
    const over = Number(S.scen);
    const s0 = p.s[0], s1 = p.s[p.s.length - 1];
    const vmax = Math.max(...p.desired) + over + 15;
    const X = (s) => m.l + ((s - s0) / (s1 - s0)) * (W - m.l - m.r);
    const Y = (v) => H - m.b - (v / vmax) * (H - m.t - m.b);
    const carried = p.carried[S.scen];
    const env = p.s.map((s) => (s < 0 ? Math.sqrt((c.v_safe / 3.6) ** 2 + 2 * 3.4 * -s) * 3.6 : c.v_safe));
    let red = "";
    const pts = [];
    p.s.forEach((s, i) => { if (s <= 0 && carried[i] > env[i]) pts.push([s, carried[i], env[i]]); });
    if (pts.length > 1)
      red = `<path d="M${pts.map(([s, v]) => `${X(s)},${Y(v)}`).join("L")}L${pts.slice().reverse().map(([s, , e]) => `${X(s)},${Y(e)}`).join("L")}Z" fill="rgba(255,77,79,.35)"/>`;
    const line = (arr, col, w, dash) => `<path d="M${p.s.map((s, i) => `${X(s)},${Y(arr[i])}`).join("L")}" fill="none" stroke="${col}" stroke-width="${w}" ${dash ? `stroke-dasharray="${dash}"` : ""}/>`;
    const ticks = [0, 20, 40, 60, 80, 100, 120].filter((v) => v < vmax).map((v) =>
      `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="#1c232b"/><text x="${m.l - 5}" y="${Y(v) + 3}" fill="#6b7682" font-size="9" text-anchor="end">${v}</text>`).join("");
    const xt = [-800, -600, -400, -200, 0].filter((s) => s >= s0).map((s) =>
      `<text x="${X(s)}" y="${H - 8}" fill="#6b7682" font-size="9" text-anchor="middle">${s === 0 ? "curve" : s + " m"}</text>`).join("");
    const envOnly = env.map((v, i) => (p.s[i] <= 0 ? v : c.v_safe));
    return `<svg viewBox="0 0 ${W} ${H}">${ticks}${xt}
      <rect x="${X(p.curve[0])}" y="${m.t}" width="${X(p.curve[1]) - X(p.curve[0])}" height="${H - m.t - m.b}" fill="rgba(255,255,255,.05)"/>
      ${red}${line(p.desired.map((v) => v + over), "#56606b", 1.2, "4 3")}${line(envOnly, "#2ecc9a", 1.6, "2 2")}
      ${line(carried, "#ffffff", 2)}
      <circle cx="${X(0)}" cy="${Y(sc.v_approach)}" r="4" fill="#ff4d4f"/>
      <text x="${X(0) + 6}" y="${Y(sc.v_approach) - 6}" fill="#ff8a8b" font-size="10">arrives ${fmt(sc.v_approach)}</text>
      <text x="${X(p.curve[1]) + 4}" y="${Y(c.v_safe) + 12}" fill="#2ecc9a" font-size="10">safe ${fmt(c.v_safe)}</text>
      </svg><div class="clegend"><span><i style="background:#fff"></i>speed carried by driver</span><span><i style="background:#2ecc9a"></i>fastest speed that can still brake to safe</span><span><i style="background:#56606b"></i>speed limit${over ? " +" + over : ""}</span><span><i style="background:rgba(255,77,79,.6)"></i>too fast to stop in time</span></div>`;
  }

  // ---------------------------------------------------------------- controls
  $("scenario").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    S.scen = b.dataset.v;
    $("scenario").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    renderKpis(); renderList(); renderDetail(); layers();
  });
  $("filters").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    const k = b.dataset.c;
    S.filt.has(k) ? S.filt.delete(k) : S.filt.add(k);
    b.classList.toggle("on");
    renderList(); layers();
  });
  $("search").addEventListener("input", (e) => { S.q = e.target.value; renderList(); layers(); });
  $("btnAbout").onclick = () => $("about").classList.remove("hidden");
  $("about").onclick = (e) => { if (e.target.id === "about") $("about").classList.add("hidden"); };

  // ---------------------------------------------------------------- exports
  $("btnCsv").onclick = () => {
    const head = ["rank", "id", "road", "lat", "lon", "radius_m", "radius_confidence", "deflection_deg", "terrain", "v_safe_kmh",
      "advisory_kmh", "worst_direction", "gap_at_limit", "class_at_limit", "gap_plus10", "class_plus10", "gap_plus20", "class_plus20"];
    const rows = S.curves.map((c) => [c.rank, c.id, `"${c.road}"`, c.center[1], c.center[0], c.radius_m, c.radius_confidence,
      c.deflection_deg, c.terrain, c.v_safe ?? "", c.advisory_kmh ?? "", c.worst_direction ?? "", c.gap_0 ?? "", c.cls_0,
      c.gap_10 ?? "", c.cls_10, c.gap_20 ?? "", c.cls_20].join(","));
    download(new Blob([head.join(",") + "\n" + rows.join("\n")], { type: "text/csv" }), `ArcSense_${S.summary.district}_curves.csv`);
  };
  function download(blob, name) {
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click();
    toast(`Downloaded ${name}`);
  }
  function toast(msg) {
    let el = document.querySelector(".toast");
    if (!el) { el = document.createElement("div"); el.className = "toast"; document.body.appendChild(el); }
    el.textContent = "✓ " + msg; el.classList.add("show");
    clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("show"), 3200);
  }

  function pdfHeader(doc, title) {
    doc.setFillColor(14, 17, 22); doc.rect(0, 0, 210, 24, "F");
    doc.setTextColor(255, 90, 78); doc.setFontSize(16); doc.setFont("helvetica", "bold"); doc.text("ArcSense", 12, 15);
    doc.setTextColor(230, 235, 240); doc.setFontSize(10); doc.setFont("helvetica", "normal"); doc.text(title, 45, 15);
    doc.setTextColor(30, 30, 30);
  }
  function workOrder(c) {
    const { jsPDF } = window.jspdf; const doc = new jsPDF();
    pdfHeader(doc, `Curve work order · ${S.summary.district} district`);
    const d = c.directions[c.worst_direction] || null; const sc = d ? d.scenarios["0"] : null;
    let y = 36;
    doc.setFontSize(14); doc.setFont("helvetica", "bold"); doc.text(`#${c.rank}  ${c.road}`, 12, y); y += 8;
    doc.setFontSize(10); doc.setFont("helvetica", "normal");
    const rows = [["Location (lat, lon)", `${c.center[1].toFixed(5)}, ${c.center[0].toFixed(5)}`],
      ["Road type", c.divided ? "Divided carriageway" : "Two-way road"],
      ["Curve radius", `${fmt(c.radius_m)} m (confidence: ${c.radius_confidence})`], ["Deflection angle", `${fmt(c.deflection_deg)} deg`],
      ["Terrain", `${c.terrain} (slope ${fmt(c.terrain_slope_pct)}%)`], ["Safe (design) speed", `${fmt(c.v_safe)} km/h`],
      ["Worst direction", c.worst_direction || "-"], ["Arrival speed at limit", sc ? `${fmt(sc.v_approach)} km/h` : "-"],
      ["Speed gap / grade", sc ? `${fmt(sc.gap)} km/h  ->  ${LABEL[sc.cls]} (Lamm criterion)` : "Field check"],
      ["Braking must begin", sc ? `${fmt(sc.brake_m)} m before the curve` : "-"],
      ["Recommended advisory speed", c.advisory_kmh ? `${c.advisory_kmh} km/h` : "none"]];
    rows.forEach(([k, v]) => { doc.setTextColor(110); doc.text(k, 12, y); doc.setTextColor(20); doc.text(String(v), 75, y); y += 7; });
    y += 4; doc.setFont("helvetica", "bold"); doc.text("Recommended treatments", 12, y); y += 7; doc.setFont("helvetica", "normal");
    (sc ? fixesFor(sc.cls) : c.fixes).forEach((f) => { doc.text("- " + f, 14, y); y += 6.5; });
    y += 6; doc.setFontSize(8.5); doc.setTextColor(110);
    const note = doc.splitTextToSize("Screening result from open map data (OpenStreetMap) and IRC curve design formula V = sqrt(127 R (e+f)). " +
      "Superelevation assumed at design maximum. Verify radius, banking, sight distance and crash history on site before treatment. " +
      `Generated ${new Date().toISOString().slice(0, 10)} by ArcSense.`, 186);
    doc.text(note, 12, y); y += note.length * 4 + 4;
    doc.text("Site visit:  ____ / ____ / ______     Inspected by: ______________________     Action taken: ______________________", 12, y);
    doc.save(`ArcSense_work_order_${c.id}.pdf`); toast(`Work order saved: ArcSense_work_order_${c.id}.pdf`);
  }
  $("btnReport").onclick = () => {
    const { jsPDF } = window.jspdf; const doc = new jsPDF();
    pdfHeader(doc, `District curve screening report · ${S.summary.district}`);
    const sm = S.summary; const by = sm.by_class["0"] || {};
    doc.setFontSize(10);
    let y = 34;
    [`Carriageway km screened: ${sm.carriageway_km}    Curves measured: ${sm.curves}`,
      `At the speed limit: ${by.poor || 0} poor, ${by.fair || 0} fair, ${by.good || 0} good, ${by.unknown || 0} need field check`,
      `Map data: OpenStreetMap (${sm.osm_data_timestamp || "n/a"}). Generated ${sm.generated}.`].forEach((t) => { doc.text(t, 12, y); y += 6; });
    y += 4; doc.setFont("helvetica", "bold");
    const cols = [12, 24, 92, 112, 132, 152, 172];
    ["#", "Road", "R (m)", "Safe", "Arrive", "Gap", "Advisory"].forEach((h, i) => doc.text(h, cols[i], y));
    doc.setFont("helvetica", "normal"); y += 6;
    S.curves.filter((c) => c.cls_0 === "poor" || c.cls_0 === "fair").slice(0, 34).forEach((c) => {
      const d = c.directions[c.worst_direction]; const sc = d.scenarios["0"];
      [String(c.rank), c.road.slice(0, 34), fmt(c.radius_m), fmt(c.v_safe), fmt(sc.v_approach), "+" + fmt(sc.gap), c.advisory_kmh ? c.advisory_kmh + "" : "-"]
        .forEach((v, i) => doc.text(v, cols[i], y));
      y += 6.2;
    });
    doc.setFontSize(8); doc.setTextColor(110);
    doc.text("Speeds in km/h. Gap = arrival speed at the legal limit minus curve design speed. Screening only; verify on site.", 12, 287);
    doc.save(`ArcSense_${sm.district}_report.pdf`); toast(`Report saved: ArcSense_${sm.district}_report.pdf`);
  };

  // ---------------------------------------------------------------- links + about
  function renderLinks() {
    const L0 = S.links;
    if (L0.github) { $("lnkGit").href = L0.github; $("lnkGit").classList.remove("hidden"); }
    const yt = L0.video_youtube || L0.video_drive;
    if (yt) { $("lnkYt").href = yt; $("lnkYt").classList.remove("hidden"); }
    $("links").innerHTML = `<span>Data: © OpenStreetMap contributors · Terrain: AWS Terrain Tiles</span>`;
  }
  function renderAbout() {
    const a = S.summary.assumptions, sm = S.summary, v = sm.validation || {};
    const L = S.links;
    const btns = [L.live && `<a class="lbtn live" href="${L.live}" target="_blank" rel="noopener">Live demo</a>`,
      L.github && `<a class="lbtn gh" href="${L.github}" target="_blank" rel="noopener">${$("lnkGit").innerHTML}</a>`,
      (L.video_youtube || L.video_drive) && `<a class="lbtn yt" href="${L.video_youtube || L.video_drive}" target="_blank" rel="noopener">${$("lnkYt").innerHTML}</a>`]
      .filter(Boolean).join("");
    $("aboutCard").innerHTML = `<h2>How ArcSense works</h2><div class="about-links">${btns}</div>
      <p>ArcSense screens every highway curve in a district from a desk, using open map data only. It flags curves where a driver
      travelling at the speed limit arrives faster than the curve can safely be taken, and says what to fix first. It is a
      triage tool: it tells road-safety audit teams which curves to inspect on site first.</p>
      <ol class="steps">
        <li><b>Road shapes</b>: national highways, state highways and major district roads from OpenStreetMap; terrain from SRTM-derived elevation tiles.</li>
        <li><b>Curve detection</b>: heading is smoothed along each road; curved stretches over ${"6"}° are kept. Radius comes from a tangent–arc–tangent fit to the map points, with a confidence flag.</li>
        <li><b>Safe speed</b>: ${a.design_speed}. Hill terrain: ${a.hill_terrain}.</li>
        <li><b>Arrival speed</b>: a speed-profile simulation of a driver at the legal limit (${a.driver_speed}), accelerating at ${a.acceleration} out of each curve.</li>
        <li><b>Risk grade</b>: ${a.grading}. Braking distance: ${a.braking}.</li>
        <li><b>Fixes</b>: advisory speed for the sign (safe speed rounded down to 5 km/h) and low-cost treatments by grade.</li>
      </ol>
      <h3>Accuracy and limits</h3>
      <table>${(v.rows || []).map((r) => `<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`).join("")}
      <tr><td>Not modelled</td><td>Actual superelevation (design value assumed), traffic volume, rain, road surface, night sight distance, vehicle type (car limits used).</td></tr>
      <tr><td>Map quality</td><td>Curves with too few map points are marked <b>field check</b> and get no advisory speed. Radius confidence today: ${sm.by_confidence.high} high, ${sm.by_confidence.medium} medium, ${sm.by_confidence.low} low.</td></tr>
      <tr><td>Speed limit</td><td>Uses the 2018 national car limits as the driver speed; Tamil Nadu limits may differ (the notification was quashed by the Madras High Court for the state). Scenarios add +10 / +20 km/h.</td></tr></table>
      <h3>Who uses it</h3>
      <p>State Highways and NHAI road-safety cells and road-safety auditors: run per district, export the ranked list and work orders,
      then verify the top curves on site. It runs on a laptop from open data, so any district can be screened.</p>
      <p style="color:#8a96a3;font-size:12px">District: ${sm.district} · OSM data: ${sm.osm_data_timestamp || "n/a"} · Generated ${sm.generated}.
      Map data © OpenStreetMap contributors (ODbL).</p>`;
  }

  // ---------------------------------------------------------------- drive-through
  function buildDriveSelect() {
    $("driveSel").innerHTML = S.drives.map((d, i) => `<option value="${i}">${d.road} · ${d.direction} · ${d.length_km} km · ${d.poor} risky curves</option>`).join("");
    if (!S.drives.length) $("btnDrive").disabled = true;
  }
  const byId = () => (S._byId ||= Object.fromEntries(S.curves.map((c) => [c.id, c])));
  function startDrive(i) {
    const dv = S.drives[i]; if (!dv) return;
    stopDrive(true);
    const first = Math.max(0, (dv.events.find((e) => ["poor", "fair"].includes((byId()[e.id] || {}).cls_0)) || { at: 0 }).at - 60);
    S.drive = { dv, t: first, rate: Number($("driveRate").querySelector(".on").dataset.v), trail: [], pos: null, last: performance.now() };
    $("hud").classList.remove("hidden"); $("list").classList.add("hidden"); $("detail").classList.add("hidden"); $("legend").classList.add("hidden");
    $("hudRoad").textContent = `${dv.road} · ${dv.direction}`;
    requestAnimationFrame(stepDrive);
  }
  function stopDrive(keepHud) {
    if (S.drive) S.drive.stop = true;
    S.drive = null;
    if (!keepHud) { $("hud").classList.add("hidden"); $("list").classList.remove("hidden"); renderDetail(); layers(); }
  }
  function stepDrive(now) {
    const D = S.drive; if (!D || D.stop) return;
    const pts = D.dv.points, n = pts.length;
    const dt = Math.min(0.1, (now - D.last) / 1000); D.last = now;
    const i = Math.floor(D.t); if (i >= n - 2) { stopDrive(); return; }
    const f = D.t - i, a = pts[i], b = pts[i + 1];
    const v = a[2] + (b[2] - a[2]) * f; // km/h
    D.t += ((v / 3.6) * dt * D.rate) / 20; // samples are 20 m apart
    const pos = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
    D.pos = pos; D.trail.push(pos); if (D.trail.length > 400) D.trail.shift();
    const ahead = pts[Math.min(n - 1, i + 8)];
    const brg = (Math.atan2((ahead[0] - pos[0]) * Math.cos((pos[1] * Math.PI) / 180), ahead[1] - pos[1]) * 180) / Math.PI;
    D.brg = D.brg === undefined ? brg : D.brg + ((((brg - D.brg + 540) % 360) - 180) * 0.08);
    const nb = pts[Math.min(n - 1, i + 2)];
    D.heading = (Math.atan2((nb[0] - pos[0]) * Math.cos((pos[1] * Math.PI) / 180), nb[1] - pos[1]) * 180) / Math.PI;
    map.jumpTo({ center: pos, bearing: D.brg, pitch: 68, zoom: 16.3 });
    // HUD
    $("hudSpeed").textContent = Math.round(v);
    const ev = D.dv.events.find((e) => e.end >= i);
    const c = ev && byId()[ev.id];
    const inCurve = ev && i >= ev.at && i <= ev.end;
    if (c) {
      const dist = Math.max(0, (ev.at - i) * 20);
      const k = c.cls_0;
      $("hudNext").innerHTML = inCurve ? `In curve #${c.rank}: safe ${fmt(c.v_safe)} km/h · R ${fmt(c.radius_m)} m`
        : `Next curve in ${dist} m · safe ${fmt(c.v_safe)} km/h · <span style="color:rgb(${COL[k]})">${LABEL[k]}</span>`;
      const al = $("hudAlert");
      const warnZone = !inCurve && (k === "poor" || k === "fair") && dist < 400;
      if (warnZone || (inCurve && (k === "poor" || k === "fair"))) {
        const sc = (c.directions[D.dv.direction] || c.directions[c.worst_direction]).scenarios["0"];
        al.className = "alert " + (k === "fair" ? "fair" : "");
        al.textContent = inCurve ? `Curve #${c.rank}: arriving at ${fmt(sc.v_approach)}, safe ${fmt(c.v_safe)} km/h`
          : `⚠ ${LABEL[k]} curve ahead: brake from ${fmt(sc.brake_m)} m · advisory ${c.advisory_kmh ?? "–"} km/h`;
      } else al.className = "alert hidden";
    } else $("hudNext").textContent = "";
    gauge(v, c ? c.v_safe : null);
    layers();
    requestAnimationFrame(stepDrive);
  }
  function gauge(v, safe) {
    const R = 80, cx = 100, cy = 100, max = 140;
    const ang = (x) => Math.PI * (1 - Math.min(x, max) / max);
    const pt = (x, r = R) => [cx + r * Math.cos(ang(x)), cy - r * Math.sin(ang(x))];
    const arc = (a, b, col, w) => { const [x1, y1] = pt(a), [x2, y2] = pt(b);
      return `<path d="M${x1},${y1} A${R},${R} 0 0 1 ${x2},${y2}" stroke="${col}" stroke-width="${w}" fill="none" stroke-linecap="round"/>`; };
    let s = arc(0, max, "#1d242d", 12) + arc(0.01, v, v > (safe || 999) + 20 ? "#ff4d4f" : v > (safe || 999) + 10 ? "#ffb020" : "#e8edf2", 12);
    if (safe) { const [x1, y1] = pt(safe, R - 12), [x2, y2] = pt(safe, R + 12);
      s += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#2ecc9a" stroke-width="3"/>`; }
    $("gauge").innerHTML = s;
  }
  $("btnDrive").onclick = () => startDrive(Number($("driveSel").value || 0));
  $("driveSel").onchange = () => startDrive(Number($("driveSel").value));
  $("btnStop").onclick = () => stopDrive();
  $("driveRate").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    $("driveRate").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    if (S.drive) S.drive.rate = Number(b.dataset.v);
  });
  window.addEventListener("keydown", (e) => { if (e.key === "Escape") { stopDrive(); $("about").classList.add("hidden"); } });
  // ---------------------------------------------------------------- guide bot (scripted walkthrough)
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const scen = (v) => $("scenario").querySelector(`[data-v="${v}"]`).click();
  const STEPS = [
    { t: null, x: "Hi, I'm <em>Arc</em>. I'll walk you through testing ArcSense in about two minutes. Click <em>Next</em> or press →." },
    { t: "#kpis", x: "ArcSense screened every highway in Dharmapuri district from open map data. These counts come straight from the analysis." },
    { t: "#rows .row", do: async () => { stopDrive(); scen("0"); const r = document.querySelector("#rows .row[data-id]"); r && r.click(); await sleep(1700); },
      x: "I've opened the <em>#1 risk curve</em>. The list is ranked by how much faster a driver arrives than the curve can safely take." },
    { t: "#detail .verdict", x: "The verdict: <em>arrival speed vs safe speed</em>. The red sign is the advisory speed to install before this curve." },
    { t: "#detail .grid", x: "Radius measured from the map (with a confidence tag), safe speed from the IRC formula, and how far before the curve braking must start." },
    { t: "#detail .chart", x: "White line: speed the driver carries. Green: the fastest speed that can still brake down to safe. <em>Red area</em>: already too fast to stop in time." },
    { t: "#woBtn", x: "One click turns this curve into a <em>PDF work order</em> for the road department. Try it after the tour." },
    { t: "#scenario", do: async () => { scen("20"); await sleep(400); },
      x: "I switched drivers to <em>20 km/h over the limit</em>. Look at the Poor count at the top: more curves become dangerous." },
    { t: "#filters", do: async () => { scen("0"); await sleep(300); },
      x: "Back at the legal limit. Turn on <em>Field check</em> to see curves the map is too coarse to measure; ArcSense doesn't guess those." },
    { t: "#hud", at: "tl", do: async () => { S.sel = null; renderDetail(); startDrive(0); await sleep(1500); },
      x: "<em>Drive-through</em>: the car replays the simulated drive at the legal limit on a real highway. The gauge is its speed; the green tick is the next curve's safe speed." },
    { t: "#hudNext", at: "tl", x: "It warns <em>400 m before</em> a risky curve and shows where braking must begin. Change the replay speed or the road on the right." },
    { t: "#btnAbout", do: async () => { stopDrive(); await sleep(300); },
      x: "<em>Method</em> lists every formula and its source, plus accuracy and the limits of the tool." },
    { t: ".list-foot", x: "Export the full ranked list as <em>CSV</em> or a <em>district PDF report</em>." },
    { t: "#lnkGit", x: "The source code is on <em>GitHub</em>, and the <em>demo video</em> is right next to it. That's every feature tested. Thanks!" },
  ];
  const G = { i: -1, on: false };
  async function goStep(i) {
    if (i < 0 || i >= STEPS.length) return endGuide();
    G.i = i;
    const st = STEPS[i];
    $("botNext").textContent = i === STEPS.length - 1 ? "Finish" : "Next";
    $("botBack").disabled = i === 0;
    $("botText").innerHTML = "…";
    $("botStep").textContent = `${i + 1}/${STEPS.length}`;
    if (st.do) await st.do();
    if (G.i !== i) return;
    $("botText").innerHTML = st.x;
    placeBot(st.t ? document.querySelector(st.t) : null, st.at);
  }
  function placeBot(el, at) {
    const bot = $("bot"), spot = $("spot"), W = innerWidth, H = innerHeight, bw = 340, bh = bot.offsetHeight || 150;
    if (!el || !el.getClientRects().length) {
      spot.classList.add("hidden");
      bot.style.left = `${(W - bw) / 2}px`; bot.style.top = `${H / 2 - bh / 2}px`;
      return;
    }
    const r = el.getBoundingClientRect(), p = 6;
    spot.classList.remove("hidden");
    Object.assign(spot.style, { left: `${r.left - p}px`, top: `${r.top - p}px`, width: `${r.width + 2 * p}px`, height: `${r.height + 2 * p}px` });
    let x, y;
    if (at === "tl") { x = 24; y = 96; }
    else if (r.right + 16 + bw < W) { x = r.right + 16; y = r.top; }
    else if (r.left - 16 - bw > 0) { x = r.left - 16 - bw; y = r.top; }
    else { x = Math.min(Math.max(8, r.left), W - bw - 8); y = r.bottom + 14 + bh < H ? r.bottom + 14 : r.top - bh - 14; }
    bot.style.left = `${x}px`; bot.style.top = `${Math.min(Math.max(8, y), H - bh - 8)}px`;
  }
  function startGuide() {
    G.on = true; $("bot").classList.remove("hidden"); $("about").classList.add("hidden");
    const n = document.querySelector(".nudge"); n && n.remove();
    goStep(0);
  }
  function endGuide() { G.on = false; G.i = -1; $("bot").classList.add("hidden"); $("spot").classList.add("hidden"); }
  $("btnGuide").onclick = startGuide;
  $("botNext").onclick = () => goStep(G.i + 1);
  $("botBack").onclick = () => goStep(G.i - 1);
  $("botExit").onclick = endGuide;
  window.addEventListener("keydown", (e) => {
    if (!G.on) return;
    if (e.key === "ArrowRight") goStep(G.i + 1);
    if (e.key === "ArrowLeft") goStep(G.i - 1);
    if (e.key === "Escape") endGuide();
  });
  window.addEventListener("resize", () => G.on && placeBot(STEPS[G.i].t ? document.querySelector(STEPS[G.i].t) : null, STEPS[G.i].at));
  setTimeout(() => {
    if (G.on) return;
    const n = document.createElement("div"); n.className = "nudge"; n.textContent = "New here? Let Arc guide you →";
    n.onclick = startGuide; document.body.appendChild(n); setTimeout(() => n.remove(), 12000);
  }, 1800);
})();
