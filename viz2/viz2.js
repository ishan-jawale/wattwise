// Viz 2: one enhanced home's appliance power under its whole-home total,
// room-temperature strips, and an overview strip with a brush. Data from prep_home.py.
// Plug types differ by home. Colour by appliance group, so the same kind of load has the same colour in every home.
const GROUP = {
  fridgefreezer: "cold", freezer: "cold", fridge: "cold",
  washingmachine: "laundry", washingmachinetumbledrier: "laundry", tumbledrier: "laundry",
  dishwasher: "dish", kettle: "kettle",
  microwave: "cook", toaster: "cook", grill: "cook", electricoven: "cook",
  electricheater: "heat",
  vacuumcleaner: "plug", other: "plug", appliance: "plug", dehumidifier: "plug",
};
const GROUP_COLOR = { cold: "var(--a-fridge)", heat: "var(--a-heat)", laundry: "var(--a-wash)", dish: "var(--a-dish)",
  cook: "var(--a-cook)", kettle: "var(--a-kettle)", plug: "var(--a-vac)" };
const GROUP_ORDER = ["cold", "heat", "laundry", "dish", "cook", "kettle", "plug"];
const LABEL = { fridgefreezer: "Fridge-freezer", washingmachine: "Washing machine", washingmachinetumbledrier: "Washer-dryer",
  tumbledrier: "Tumble dryer", vacuumcleaner: "Vacuum", electricheater: "Electric heater", electricoven: "Electric oven",
  other: "Other plug", appliance: "Other plug" };
const label = k => LABEL[k] || k[0].toUpperCase() + k.slice(1);

let HOME, DATA, SERIES, KEYS, homes;
function seriesFor(keys) {
  const plugs = keys.filter(k => k !== "other")
    .sort((a, b) => GROUP_ORDER.indexOf(GROUP[a]) - GROUP_ORDER.indexOf(GROUP[b]));
  return [...plugs.map(k => ({ key: k, label: label(k), color: GROUP_COLOR[GROUP[k]] || "var(--a-vac)" })),
    { key: "other", label: "Everything else", color: "var(--a-other)" }];
}
const MAX_POINTS = 1400;
const parseMin = d3.utcParse("%Y-%m-%dT%H:%M");
const parseDay = d3.utcParse("%Y-%m-%d");
const MIN = 60000, DAY = 864e5;
const fmtTip = d3.utcFormat("%a %d %b %Y, %H:%M");
const fmtRange = d3.utcFormat("%d %b %Y");
const TEMP_RANGE = [15, 25];
const tempColor = d3.scaleSequential(d3.interpolateYlOrRd).domain(TEMP_RANGE).clamp(true);

const months = new Map();          // "YYYY-MM" -> Promise<month doc>
let syncing = false;
let meta, x, x2, y, focusSvg, tempSvg, ctxSvg, brush, zoom, dims, current = null, renderToken = 0;

function loadMonth(key) {
  if (!months.has(key)) {
    months.set(key, d3.json(`${DATA}${key}.json`).then(doc => {
      doc.t0 = parseMin(doc.start).getTime();
      doc.tt0 = parseMin(doc.temp_start).getTime();
      return doc;
    }));
  }
  return months.get(key);
}

function monthKeys(d0, d1) {
  const keys = [];
  for (let m = d3.utcMonth.floor(d0); m < d1; m = d3.utcMonth.offset(m, 1)) {
    const k = d3.utcFormat("%Y-%m")(m);
    if (meta.months.includes(k)) keys.push(k);
  }
  return keys;
}

// Mean of each series per bin over [d0, d1). Bins keep the number of points near MAX_POINTS.
async function binned(d0, d1) {
  const docs = await Promise.all(monthKeys(d0, d1).map(loadMonth));
  const total = Math.round((d1 - d0) / MIN);
  const step = Math.max(1, Math.ceil(total / MAX_POINTS));
  const rows = [];
  for (let b = 0; b < Math.ceil(total / step); b++) {
    const t = d0.getTime() + b * step * MIN;
    const row = { t: new Date(t), minutes: step, mains: null };
    let n = 0, mains = 0; const sums = Object.fromEntries(KEYS.map(k => [k, 0]));
    for (let i = 0; i < step; i++) {
      const tm = t + i * MIN;
      const doc = docs.find(d => tm >= d.t0 && tm < d.t0 + d.n * MIN);
      if (!doc) continue;
      const j = (tm - doc.t0) / MIN;
      const m = doc.mains[j];
      if (m == null) continue;
      n++; mains += m;
      for (const k of KEYS) sums[k] += doc.series[k] ? (doc.series[k][j] || 0) : 0;
    }
    if (n) { row.mains = mains / n / 1000; for (const k of KEYS) row[k] = sums[k] / n / 1000; }
    else for (const k of KEYS) row[k] = 0;
    row.coverage = n / step;
    rows.push(row);
  }
  const tstep = Math.max(10, Math.ceil(total / 500 / 10) * 10);
  const temps = [];
  for (let t = d0.getTime(); t < d1.getTime(); t += tstep * MIN) {
    const cell = { t: new Date(t), minutes: tstep };
    for (const room of meta.rooms) {
      let s = 0, c = 0;
      for (let u = t; u < t + tstep * MIN; u += 10 * MIN) {
        const doc = docs.find(d => u >= d.tt0 && u < d.tt0 + d.temps[room].length * 10 * MIN);
        const v = doc && doc.temps[room][(u - doc.tt0) / (10 * MIN)];
        if (v != null) { s += v; c++; }
      }
      cell[room] = c ? s / c / 10 : null;
    }
    temps.push(cell);
  }
  return { rows, temps, step };
}

function setup() {
  const width = document.getElementById("focus").clientWidth;
  const m = { l: 44, r: 10 };
  dims = { width, m, w: width - m.l - m.r, hf: 280, rowH: 15, hc: 70, strip: 9 };
  d3.selectAll("#focus, #temps, #context").selectAll("*").remove();

  const days = meta.days.map(d => ({ ...d, t: parseDay(d.date) }));
  const full = [days[0].t, d3.utcDay.offset(days[days.length - 1].t, 1)];
  x2 = d3.scaleUtc().domain(full).range([0, dims.w]);
  x = x2.copy();
  y = d3.scaleLinear().range([dims.hf, 0]);

  // focus chart
  focusSvg = d3.select("#focus").append("svg").attr("viewBox", `0 0 ${width} ${dims.hf + 26}`);
  const fg = focusSvg.append("g").attr("transform", `translate(${m.l},4)`);
  focusSvg.append("defs").append("clipPath").attr("id", "clip").append("rect").attr("width", dims.w).attr("height", dims.hf);
  fg.append("g").attr("class", "grid yg");
  fg.append("g").attr("class", "bands").attr("clip-path", "url(#clip)");
  fg.append("g").attr("class", "areas").attr("clip-path", "url(#clip)");
  fg.append("path").attr("class", "mains").attr("clip-path", "url(#clip)").attr("fill", "none")
    .style("stroke", "var(--fg)").attr("stroke-width", 1.2);
  fg.append("g").attr("class", "axis xa").attr("transform", `translate(0,${dims.hf})`);
  fg.append("g").attr("class", "axis ya");
  fg.append("line").attr("class", "rule").attr("y1", 0).attr("y2", dims.hf).style("stroke", "var(--fg)")
    .attr("stroke-dasharray", "3 3").attr("visibility", "hidden");
  const hit = fg.append("rect").attr("class", "hit").attr("width", dims.w).attr("height", dims.hf)
    .style("fill", "transparent").style("cursor", "grab");

  // temperature strips
  const ht = meta.rooms.length * dims.rowH;
  tempSvg = d3.select("#temps").append("svg").attr("viewBox", `0 0 ${width} ${ht + 4}`);
  const tg = tempSvg.append("g").attr("transform", `translate(${m.l},2)`);
  meta.rooms.forEach((r, i) => tg.append("text").attr("x", -6).attr("y", i * dims.rowH + dims.rowH / 2 + 3)
    .attr("text-anchor", "end").text(r.replace("livingroom", "living rm").replace("bathroom", "bath")));
  tg.append("g").attr("class", "cells");
  const key = d3.select("#tempkey").html("");
  key.append("span").text(`${TEMP_RANGE[0]} °C`);
  key.append("span").attr("class", "ramp").style("background",
    `linear-gradient(90deg, ${d3.range(0, 1.01, 0.25).map(t => tempColor(TEMP_RANGE[0] + t * (TEMP_RANGE[1] - TEMP_RANGE[0]))).join(",")})`);
  key.append("span").text(`${TEMP_RANGE[1]} °C`);
  tg.append("line").attr("class", "rule").attr("y1", 0).attr("y2", ht).style("stroke", "var(--fg)")
    .attr("stroke-dasharray", "3 3").attr("visibility", "hidden");

  // context: daily kWh stacked, routine strip, brush
  const hc = dims.hc, strip = dims.strip;
  ctxSvg = d3.select("#context").append("svg").attr("viewBox", `0 0 ${width} ${hc + strip + 26}`);
  const cg = ctxSvg.append("g").attr("transform", `translate(${m.l},2)`);
  const yc = d3.scaleLinear().domain([0, d3.quantile(days.map(d => d.kwh.mains || 0), 0.99)]).range([hc, 0]).clamp(true);
  const stacked = d3.stack().keys(KEYS).value((d, k) => d.kwh[k] || 0)(days);
  const bw = Math.max(1, dims.w / days.length - 0.3);
  cg.append("g").selectAll("g").data(stacked).join("g").style("fill", (s, i) => SERIES[i].color)
    .selectAll("rect").data(s => s).join("rect")
    .attr("x", d => x2(d.data.t)).attr("width", bw)
    .attr("y", d => yc(d[1])).attr("height", d => Math.max(0, yc(d[0]) - yc(d[1])));
  cg.append("g").selectAll("rect").data(days).join("rect")
    .attr("x", d => x2(d.t)).attr("width", bw).attr("y", hc + 2).attr("height", strip)
    .style("fill", d => d.routine == null ? "var(--grid)" : `var(--c${d.routine})`)
    .append("title").text(d => `${d.date}: ${d.routine == null ? "no routine label (day filtered out)" : meta.routines[d.routine]}`);
  cg.append("g").attr("class", "axis").attr("transform", `translate(0,${hc + strip + 4})`)
    .call(d3.axisBottom(x2).ticks(Math.max(4, dims.w / 90)).tickSizeOuter(0));
  cg.append("g").attr("class", "axis").call(d3.axisLeft(yc).ticks(3).tickFormat(d => `${d}`)).call(g => g.select(".domain").remove());

  brush = d3.brushX().extent([[0, 0], [dims.w, hc + strip + 2]]).on("brush end", brushed);
  cg.append("g").attr("class", "brush").call(brush);

  zoom = d3.zoom().scaleExtent([1, (full[1] - full[0]) / (3 * 3600e3)])
    .translateExtent([[0, 0], [dims.w, dims.hf]]).extent([[0, 0], [dims.w, dims.hf]]).on("zoom", zoomed);
  hit.call(zoom).on("mousemove", hover).on("mouseleave", unhover);
  tempSvg.on("mousemove", hover).on("mouseleave", unhover);
}

function brushed(event) {
  if (syncing) return;
  const s = event.selection;
  if (!s) return;
  const d = s.map(x2.invert);
  syncing = true;
  focusSvg.select(".hit").call(zoom.transform, d3.zoomIdentity.scale(dims.w / (s[1] - s[0])).translate(-s[0], 0));
  syncing = false;
  x = x2.copy().domain(d);
  show(d[0], d[1]);
}

function zoomed(event) {
  if (syncing) return;
  const t = event.transform;
  x = t.rescaleX(x2);
  syncing = true;
  ctxSvg.select(".brush").call(brush.move, x.range().map(t.invertX, t));
  syncing = false;
  show(...x.domain());
}

let pending = null;
function show(d0, d1) {
  x.domain([d0, d1]);
  document.getElementById("range").textContent =
    `${fmtRange(d0)} – ${fmtRange(new Date(d1 - 1))} · ${d3.format(".1f")((d1 - d0) / DAY)} days`;
  clearTimeout(pending);
  pending = setTimeout(() => draw(d0, d1), 60);
}

async function draw(d0, d1) {
  const token = ++renderToken;
  document.getElementById("status").textContent = "loading…";
  const data = await binned(d0, d1);
  if (token !== renderToken) return;
  current = data;
  const { rows, temps } = data;
  const fg = focusSvg.select("g");
  y.domain([0, Math.max(0.5, d3.max(rows, r => r.mains || 0) * 1.05)]).nice();

  // evening peak bands, one per day in view
  const bandDays = d3.utcDay.range(d3.utcDay.floor(d0), d1);
  fg.select(".bands").selectAll("rect").data(bandDays).join("rect")
    .attr("x", d => x(new Date(+d + 17 * 3600e3))).attr("width", d => x(new Date(+d + 20 * 3600e3)) - x(new Date(+d + 17 * 3600e3)))
    .attr("y", 0).attr("height", dims.hf).style("fill", "var(--band)");

  const stack = d3.stack().keys(KEYS)(rows);
  const area = d3.area().x(d => x(d.data.t)).y0(d => y(d[0])).y1(d => y(d[1]))
    .defined(d => d.data.mains != null).curve(d3.curveStepAfter);
  fg.select(".areas").selectAll("path").data(stack).join("path")
    .attr("d", area).style("fill", (s, i) => SERIES[i].color);
  fg.select(".mains").attr("d", d3.line().x(d => x(d.t)).y(d => y(d.mains))
    .defined(d => d.mains != null).curve(d3.curveStepAfter)(rows));

  fg.select(".xa").call(d3.axisBottom(x).ticks(Math.max(4, dims.w / 110)).tickSizeOuter(0));
  fg.select(".ya").call(d3.axisLeft(y).ticks(5)).call(g => g.select(".domain").remove());
  fg.select(".yg").call(d3.axisLeft(y).ticks(5).tickSize(-dims.w).tickFormat(""));

  const tg = tempSvg.select(".cells");
  const cells = temps.flatMap(c => meta.rooms.map((r, i) => ({ t: c.t, minutes: c.minutes, i, v: c[r], room: r })));
  tg.selectAll("rect").data(cells).join("rect")
    .attr("x", d => x(d.t)).attr("width", d => Math.max(0.5, x(new Date(+d.t + d.minutes * MIN)) - x(d.t) + 0.3))
    .attr("y", d => d.i * dims.rowH).attr("height", dims.rowH - 2)
    .style("fill", d => d.v == null ? "var(--grid)" : tempColor(d.v));

  legend(rows, d0, d1);
  document.getElementById("status").textContent =
    `${rows.length} points, ${data.step}-minute bins · ${d3.format(".0%")(d3.mean(rows, r => r.coverage))} of minutes have a whole-home reading`;
}

function legend(rows, d0, d1) {
  const kwh = Object.fromEntries(KEYS.map(k => [k, d3.sum(rows, r => r[k] * r.minutes / 60)]));
  const mains = d3.sum(rows, r => (r.mains || 0) * r.minutes / 60);
  const peak = rows.filter(r => { const h = r.t.getUTCHours(); return h >= 17 && h < 20; });
  const peakK = d3.sum(peak, r => (r.mains || 0) * r.minutes / 60);
  const el = d3.select("#legend").html("");
  el.append("div").attr("class", "row").style("font-size", "11px").style("color", "var(--muted)")
    .html("<span></span><span></span><span>kWh</span><span>share</span>");
  for (const s of [...SERIES].reverse()) {
    const r = el.append("div").attr("class", "row");
    r.append("span").attr("class", "sw").style("background", s.color);
    r.append("span").text(s.label);
    r.append("span").text(d3.format(".2f")(kwh[s.key]));
    r.append("span").text(mains ? d3.format(".0%")(kwh[s.key] / mains) : "–");
  }
  const t = el.append("div").attr("class", "row total");
  t.append("span"); t.append("span").text("Whole home");
  t.append("span").text(d3.format(".2f")(mains)); t.append("span").text("");
  const p = el.append("div").attr("class", "row");
  p.append("span"); p.append("span").text("of which 17:00–20:00");
  p.append("span").text(d3.format(".2f")(peakK)); p.append("span").text(mains ? d3.format(".0%")(peakK / mains) : "");
}

function hover(event) {
  if (!current) return;
  const [mx] = d3.pointer(event, focusSvg.select(".hit").node());
  if (mx < 0 || mx > dims.w) return unhover();
  const t = x.invert(mx);
  const i = Math.max(0, d3.bisector(r => r.t).right(current.rows, t) - 1);
  const r = current.rows[i];
  const c = current.temps[Math.max(0, d3.bisector(d => d.t).right(current.temps, t) - 1)];
  d3.selectAll(".rule").attr("x1", mx).attr("x2", mx).attr("visibility", "visible");
  const w = v => v == null ? "–" : `${d3.format(",.0f")(v * 1000)} W`;
  const lines = [`<div><b>${fmtTip(r.t)}</b></div>`, `<div><span>Whole home</span><b>${w(r.mains)}</b></div>`]
    .concat([...SERIES].reverse().map(s => `<div><span>${s.label}</span><span>${r.mains == null ? "–" : w(r[s.key])}</span></div>`));
  if (c) lines.push(`<div style="margin-top:4px"><span>Living room</span><span>${c.livingroom == null ? "–" : d3.format(".1f")(c.livingroom) + " °C"}</span></div>`);
  if (current.step > 1) lines.push(`<div style="color:var(--faint)"><span>mean of ${current.step} min</span></div>`);
  const tip = document.getElementById("tip");
  tip.innerHTML = lines.join("");
  tip.hidden = false;
  const left = event.clientX + 16 + tip.offsetWidth > window.innerWidth ? event.clientX - tip.offsetWidth - 16 : event.clientX + 16;
  tip.style.left = `${left}px`;
  tip.style.top = `${Math.min(event.clientY + 12, window.innerHeight - tip.offsetHeight - 8)}px`;
}

function unhover() {
  d3.selectAll(".rule").attr("visibility", "hidden");
  document.getElementById("tip").hidden = true;
}

function select(d0, d1) {
  ctxSvg.select(".brush").call(brush.move, [x2(d0), x2(d1)]);
}

async function loadHome(h) {
  HOME = h;
  DATA = `data/home${h}/`;
  months.clear();
  current = null;
  meta = await d3.json(`${DATA}overview.json`);
  SERIES = seriesFor(meta.series);
  KEYS = SERIES.map(d => d.key);
  const info = homes.find(d => d.home === h);
  document.getElementById("title").textContent = `Home ${h}: what runs under the meter`;
  const labelled = meta.days.filter(d => d.routine != null).length;
  document.getElementById("facts").textContent =
    `${meta.hometype}, ${meta.residents} resident${meta.residents === 1 ? "" : "s"}, ${meta.location} · ` +
    `${meta.days.length} days of plug data, ${labelled} with a routine label` +
    (info ? `, ${d3.format(".0%")(info.evening_share)} of them evening-peak days` : "") +
    ` · plugs: ${SERIES.filter(d => d.key !== "other").map(d => d.label.toLowerCase()).join(", ")} · ${meta.rooms.length} room thermometers`;
  d3.select("#routines").html("").selectAll("div").data(Object.entries(meta.routines)).join("div")
    .html(([c, n]) => `<span class="sw" style="background:var(--c${c})"></span>${n}`);
  d3.select("#routines").append("div").html(`<span class="sw" style="background:var(--grid)"></span>no label (day filtered out)`);
  setup();
  // open on the last evening-peak day with plug data, with the day before and after
  const evening = Object.entries(meta.routines).filter(([, n]) => n.includes("evening peak")).map(([c]) => +c);
  const peakDays = meta.days.filter(d => evening.includes(d.routine) && d.coverage > 0.9);
  const end = peakDays.length ? parseDay(peakDays[peakDays.length - 1].date) : parseDay(meta.days[meta.days.length - 2].date);
  select(d3.utcDay.offset(end, -1), d3.utcDay.offset(end, 2));
}

d3.json("data/homes.json").then(list => {
  homes = list;
  const pick = document.getElementById("home");
  d3.select(pick).selectAll("option").data(homes).join("option")
    .attr("value", d => d.home)
    .text(d => `Home ${d.home} · ${d3.format(".0%")(d.evening_share)} evening-peak days · ${d.hometype}, ${d.residents} res.`);
  const fromHash = +(location.hash.match(/^#home(\d+)$/) || [])[1];
  const first = homes.some(d => d.home === fromHash) ? fromHash : (homes.find(d => d.home === 61) || homes[0]).home;
  pick.value = first;
  pick.addEventListener("change", () => { location.hash = `home${pick.value}`; loadHome(+pick.value); });
  window.addEventListener("hashchange", () => {
    const h = +(location.hash.match(/^#home(\d+)$/) || [])[1];
    if (h && h !== HOME && homes.some(d => d.home === h)) { pick.value = h; loadHome(h); }
  });
  d3.selectAll(".controls button").on("click", function () {
    const days = +this.dataset.days;
    const [a, b] = x.domain();
    const mid = d3.utcDay.floor(new Date((+a + +b) / 2));
    const s = days === 1 ? mid : d3.utcDay.offset(mid, -Math.floor(days / 2));
    select(s, d3.utcDay.offset(s, days));
  });
  let rt;
  window.addEventListener("resize", () => {
    clearTimeout(rt);
    rt = setTimeout(() => { const d = x.domain(); setup(); select(...d); }, 200);
  });
  loadHome(first);
});
