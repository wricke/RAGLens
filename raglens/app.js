const $ = (id) => document.getElementById(id);
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const shapes = {
  upload: "M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",
  download: "M12 3v13m-5-5 5 5 5-5M4 15v5h16v-5",
  file: "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  target:
    "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  bars: "M5 20V10M12 20V4M19 20V7",
  rank: "M4 6h10M4 12h7M4 18h4M17 10v10m-3-3 3 3 3-3",
  link: "M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2",
  next: "M9 6l6 6-6 6",
};
const icon = (k) =>
  `<svg viewBox="0 0 24 24" width="16" height="16" stroke="currentColor" fill="none" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="${shapes[k]}"/></svg>`;
document
  .querySelectorAll("[data-icon]")
  .forEach((el) => (el.innerHTML = icon(el.dataset.icon)));
const names = {
  retrieval: "初检未召回",
  rerank: "重排移除",
  context: "上下文缺失",
  cutoff: "Top-K 截断",
  citation: "引用越界",
  loss: "排名跌出 Top-K",
  duplicate: "重复候选",
  present: "证据齐全",
  regressed: "覆盖退步",
  improved: "覆盖改善",
};
const advice = {
  retrieval:
    "初检候选中没有该片段。检查切分后的 ID、索引版本、过滤条件和初检深度。",
  rerank:
    "初检命中，但重排输出中找不到该片段。检查重排服务的输入上限和返回条数。",
  context:
    "最终排序中仍有该片段，实际上下文未包含它。核对拼接顺序、去重规则和 token 预算。",
  cutoff: "没有提供实际上下文。根据当前 K 推算，该片段排在截断位置之后。",
  present: "已命中目标片段。",
};
const pct = (x) => +(x * 100).toFixed(1) + "%";
const badge = (k, t = names[k]) => `<span class="tag ${k}">${esc(t)}</span>`;
const labels = (c) => [
  ...new Set([
    ...c.evidence.filter((e) => e.stage !== "present").map((e) => e.stage),
    ...(c.unknown_citations.length ? ["citation"] : []),
    ...(c.rank_losses.length ? ["loss"] : []),
    ...(c.duplicates ? ["duplicate"] : []),
    ...(c.coverage === 1 ? ["present"] : []),
    ...(c.change && c.change !== "same" ? [c.change] : []),
  ]),
];
let report = JSON.parse($("report").textContent),
  source = null,
  filename = interactive ? "内置示例" : "离线报告";
const delta = (v, b) => {
  const n = +((v - b) * 100).toFixed(1);
  return n
    ? `<span class="${n > 0 ? "up" : "down"}">${n > 0 ? "↑" : "↓"} ${Math.abs(n)} 个百分点</span>`
    : "与基线持平";
};
function show() {
  const { k, summary: s, baseline: b, cases } = report;
  $("desc").textContent = [
    filename,
    s.queries + " 条查询",
    "Top-K = " + k,
    s.observed + " 条提供上下文",
    b ? "基线对比已开启" : "单版本",
  ].join("   ·   ");
  $("tune").hidden = !interactive;
  $("tune").innerHTML = [...new Set([1, 2, 3, 5, 10, 20, k])]
    .sort((x, y) => x - y)
    .map((v) => `<option value="${v}">K=${v}</option>`)
    .join("");
  $("tune").value = k;
  $("atK").textContent = "初检 → 排序 @" + k;
  const card = (t, v, d, i) =>
    `<article class="card"><div class="label">${t}<i>${icon(i)}</i></div><strong>${v}</strong><small>${d}</small></article>`;
  $("cards").innerHTML =
    card(
      "证据覆盖率",
      pct(s.coverage),
      b ? delta(s.coverage, b.coverage) : s.complete + " 条查询证据齐全",
      "target",
    ) +
    card(
      "最终 Recall@" + k,
      pct(s.rank_recall),
      "初检 " +
        pct(s.raw_recall) +
        "　" +
        (s.rank_recall === s.raw_recall
          ? "持平"
          : delta(s.rank_recall, s.raw_recall)),
      "bars",
    ) +
    card("平均倒数排名", s.rr.toFixed(3), "MRR · 最终排序全列表", "rank") +
    card(
      "引用越界",
      s.citation_samples ? s.bad_citations + " 条" : "—",
      s.citation_samples
        ? "共检查 " + s.citation_samples + " 条带引用记录"
        : "未提供引用字段",
      "link",
    );
  const missing = Object.entries(s.stages).filter(([key]) => key !== "present");
  const total = missing.reduce((n, [key, v]) => n + v, 0);
  $("missing").textContent =
    "缺失 " + total + " / " + (total + s.stages.present) + " 个标注片段";
  $("bars").innerHTML = missing
    .map(
      ([key, v], i) =>
        `<button data-filter="${key}" title="筛选${names[key]}"><span>${names[key]}</span><div class="track"><div style="width:${pct(v / (total || 1))};background:${["#df735d", "#9084d8", "#e3ac4d", "#7198ba"][i]}"></div></div><b>${v}</b></button>`,
    )
    .join("");
  plot(s.curve);
  const filters = {
    all: "全部查询",
    ...(b ? { regressed: "覆盖退步", improved: "覆盖改善" } : {}),
    ...names,
  };
  if (!b) {
    delete filters.regressed;
    delete filters.improved;
  }
  $("filter").innerHTML = Object.entries(filters)
    .map(
      ([f, t]) =>
        `<option value="${f}">${t} (${f === "all" ? cases.length : cases.filter((c) => labels(c).includes(f)).length})</option>`,
    )
    .join("");
  $("foot").textContent =
    (s.observed < s.queries
      ? "其中 " +
        (s.queries - s.observed) +
        " 条未提供上下文，已按 Top-K 模拟。"
      : "所有查询均提供了上下文记录。") +
    " 报告包含查询原文与片段信息，分享前请脱敏。";
  $("search").value = "";
  list();
}
function plot(data) {
  const x = (i) => 53 + (411 * i) / (data.length - 1),
    y = (v) => 145 - 125 * v;
  const grid = [0, 0.25, 0.5, 0.75, 1]
    .map(
      (v) =>
        `<text x="40" y="${y(v) + 4}" text-anchor="end">${pct(v)}</text><path d="M51 ${y(v)}H469" stroke="#e3eae7" stroke-dasharray="4 3"/>`,
    )
    .join("");
  const ticks = data
    .map(
      (d, i) =>
        `<text text-anchor="middle" x="${x(i)}" y="168">K=${d.k}</text>`,
    )
    .join("");
  const line = (key, color, dash) =>
    `<polyline fill="none" points="${data.map((d, i) => x(i) + "," + y(d[key])).join(" ")}" stroke="${color}" stroke-width="2.6" stroke-dasharray="${dash}"/>` +
    data
      .map(
        (d, i) =>
          `<circle cx="${x(i)}" cy="${y(d[key])}" r="4" fill="white" stroke="${color}" stroke-width="2.3"><title>K=${d.k} 初检 ${pct(d.raw)} · 最终排序 ${pct(d.ranked)}</title></circle>`,
      )
      .join("");
  $("plot").innerHTML =
    `<svg role="img" aria-label="各截断位置的召回率" viewBox="0 0 500 180">${grid + ticks + line("raw", "#96a9b9", "5 4") + line("ranked", "#00825f", "none")}</svg>`;
}
function list() {
  const q = $("search").value.trim().toLowerCase(),
    f = $("filter").value;
  let count = 0;
  $("rows").innerHTML =
    report.cases
      .map((c, i) => {
        if (
          !(c.query + " " + c.id + " " + c.relevant.join(" "))
            .toLowerCase()
            .includes(q) ||
          (f !== "all" && !labels(c).includes(f))
        )
          return "";
        count++;
        return `<tr tabindex="0" data-id="${i}"><td>${esc(c.query)}<small>${esc(c.id)} · ${c.observed ? "已记录" : "模拟"}</small></td><td><div class="progress"><div class="track"><div style="width:${pct(c.coverage)}"></div></div>${c.evidence.filter((e) => e.stage === "present").length} / ${c.evidence.length}</div></td><td>${pct(c.raw_recall)} → ${pct(c.rank_recall)}</td><td>${labels(
          c,
        )
          .map((t) => badge(t))
          .join("")}</td><td>${icon("next")}</td></tr>`;
      })
      .join("") || '<tr><td colspan="5" class="empty">没有匹配的查询</td></tr>';
  $("count").textContent = count + " / " + report.cases.length;
}
function detail(i) {
  const c = report.cases[i];
  const flow = (t, v) => `<span>${t}<b>${v ? "#" + v : "—"}</b></span>`;
  const chips = (ids) =>
    ids.length
      ? ids
          .map(
            (id) =>
              `<code class="${c.relevant.includes(id) ? "hit" : ""}">${esc(id)}</code>`,
          )
          .join("")
      : "<p>空列表</p>";
  const cards = c.evidence
    .map((e) => {
      let b = c.before?.evidence.find((v) => v.id === e.id);
      let snippet =
        c.snippets && Object.hasOwn(c.snippets, e.id) ? c.snippets[e.id] : "";
      return `<article><div class="item"><b>${esc(e.id)}</b>${badge(e.stage, e.stage === "present" ? "命中" : names[e.stage])}</div><div class="flow">${flow("初检", e.raw)}→${flow(c.reranked ? "重排" : "沿用初检", e.rank)}→${flow(c.observed ? "实际上下文" : "模拟上下文", e.final)}</div>
 ${b ? `<p>基线排名　${[b.raw, b.rank, b.final].map((n) => (n ? "#" + n : "—")).join(" → ")}</p>` : ""}
 <p>${advice[e.stage]}</p>${c.rank_losses.includes(e.id) ? '<p class="down">该片段从前 ' + report.k + " 名跌出，建议核对重排分数和输入。</p>" : ""}
 ${snippet ? "<details><summary>标注片段原文</summary><p>" + esc(snippet) + "</p></details>" : ""}</article>`;
    })
    .join("");
  $("path").innerHTML = `<small>${esc(c.id)}</small><h2>${esc(c.query)}</h2>
 <p>证据覆盖率　${c.before ? pct(c.before.coverage) + " → " : ""}${pct(c.coverage)}　${c.before ? delta(c.coverage, c.before.coverage) : ""}</p>
 ${c.unknown_citations.length ? '<h3 class="down">引用越界</h3><p>以下 ID 未出现在上下文中，请核对引用映射。</p>' + chips(c.unknown_citations) : ""}
 ${c.duplicates ? '<p class="down">初检有 ' + c.duplicates + " 个重复位置，可能挤占候选名额。</p>" : ""}
 <h3>标注证据路径</h3>${cards}<h3>完整列表</h3><p>初检</p>${chips(c.retrieved)}
 ${c.reranked ? "<p>重排</p>" + chips(c.reranked) : ""}<p>${c.observed ? "实际上下文" : "模拟上下文"}</p>${chips(c.context ?? (c.reranked ?? c.retrieved).slice(0, report.k))}
 ${c.citations ? "<p>回答引用</p>" + chips(c.citations) : ""}`;
  $("drawer").showModal();
  $("drawer").scrollTop = 0;
}
$("rows").onclick = (e) => {
  const tr = e.target.closest("[data-id]");
  if (tr) detail(+tr.dataset.id);
};
$("rows").onkeydown = (e) => {
  if (e.key === "Enter") e.target.click();
};
$("search").oninput = list;
$("filter").onchange = list;
$("bars").onclick = (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  $("search").value = "";
  $("filter").value = b.dataset.filter;
  list();
  $("rows").closest("article").scrollIntoView({ behavior: "smooth" });
};
function view(all) {
  $("summary").hidden = !all;
  $("overview").classList.toggle("on", all);
  $("traces").classList.toggle("on", !all);
  window.scrollTo(0, 0);
}
$("overview").onclick = () => view(true);
$("traces").onclick = () => view(false);
$("help").onclick = () => $("guide").showModal();
document
  .querySelectorAll("[data-close]")
  .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
function download(data, name, mime) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([data], { type: mime }));
  a.download = "raglens." + name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
$("download").onclick = () =>
  download(JSON.stringify(report, null, 2), "json", "application/json");
$("import").hidden = $("save").hidden = !interactive;
async function post(url, body) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw Error(await r.text());
  return r;
}
async function inputs() {
  return (
    source ?? {
      current: await (await fetch("/demo.jsonl")).text(),
      baseline: await (await fetch("/baseline.jsonl")).text(),
      k: report.k,
    }
  );
}
if (interactive) {
  $("back").hidden = false;
  $("tune").onchange = async () => {
    const k = Number($("tune").value);
    $("tune").disabled = true;
    try {
      const data = { ...(await inputs()), k };
      report = await (await post("/analyze", data)).json();
      source = data;
      show();
    } catch (ex) {
      $("tune").value = report.k;
      alert(ex.message);
    } finally {
      $("tune").disabled = false;
    }
  };
  $("import").onclick = () => {
    $("error").textContent = "";
    $("loader").showModal();
  };
  $("save").onclick = async () => {
    try {
      const data = await inputs();
      download(await (await post("/export", data)).text(), "html", "text/html");
    } catch (e) {
      alert(e.message);
    }
  };
  $("loadForm").onsubmit = async (e) => {
    e.preventDefault();
    $("error").textContent = "";
    $("submit").disabled = true;
    try {
      const file = $("file").files[0],
        base = $("base").files[0];
      const data = {
        current: await file.text(),
        baseline: base ? await base.text() : undefined,
        k: Number($("k").value),
      };
      report = await (await post("/analyze", data)).json();
      source = data;
      filename = file.name;
      show();
      view(true);
      $("loader").close();
    } catch (ex) {
      $("error").textContent = ex.message;
    } finally {
      $("submit").disabled = false;
    }
  };
}
show();
