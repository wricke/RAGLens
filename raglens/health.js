const $ = (id) => document.getElementById(id);
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const rules = {
  execution_error: [
    "执行异常",
    "检查调用方捕获的异常类型和日志。异常中断的调用不算空召回。",
  ],
  empty_retrieval: [
    "空召回",
    "初检结果为空。核对索引是否更新、过滤条件和相似度阈值。",
  ],
  empty_rerank: [
    "重排清空",
    "初检有结果，重排返回空列表。检查重排异常和分数门槛。",
  ],
  empty_context: [
    "空上下文",
    "已明确记录为空。请确认这条请求是否预期走无检索回答分支。",
  ],
  duplicate_retrieved: [
    "初检重复",
    "相同片段 ID 占用了多个候选位置，检查多路融合后的去重规则。",
  ],
  duplicate_reranked: [
    "重排重复",
    "同一片段在重排列表出现多次，请核对重排索引映射。",
  ],
  duplicate_context: [
    "上下文重复",
    "同一片段被拼入多次，请检查合并与去重逻辑。",
  ],
  identical_text: [
    "不同 ID 同文",
    "不同 ID 的片段在合并空白字符后文本完全相同，检查索引重复入库。",
  ],
  unknown_citation: [
    "引用越界",
    "引用 ID 不在已记录的上下文中。核对引用映射，单凭 ID 无法判断答案真伪。",
  ],
  first_skipped: [
    "首位片段未采用",
    "最终排名第一的候选未被选入非空上下文。检查去重、权限过滤和长度预算。",
  ],
  topk_replaced: [
    "Top-K 全部替换",
    "初检和重排前 K 名没有共同片段。可能是正常重排，应结合标注或人工评阅判断。",
  ],
};
const stages = {
  retrieved: "初检",
  reranked: "重排",
  context: "上下文",
  citations: "引用",
};
let saved = JSON.parse($("data").textContent),
  report = saved,
  label = interactive ? "合成样例" : "离线报告",
  live = false,
  revision = "",
  generation = 0,
  busy = false;
const original = (c) => {
  const { issues, ...row } = c;
  return row;
};
const tag = (text, kind = "") =>
  `<span class="tag ${kind}">${esc(text)}</span>`;
const info = (code) => report.custom_rules?.[code] ?? rules[code] ?? [code, ""];
const issue = (i) => tag(info(i.code)[0], i.kind === "signal" ? "cutoff" : "");
const ms = (c) =>
  c.latency_ms == null ? "—" : +c.latency_ms.toFixed(2) + " ms";
function message(text) {
  $("notice").textContent = text;
  $("notice").hidden = !text;
}
function render() {
  const n = report?.cases.length || 0;
  $("title").textContent = live ? "实时追踪" : "无标注诊断";
  $("desc").textContent = live
    ? "本机接收中 · 每 2 秒刷新 · 最近 " + n + " 条 · K=3"
    : label + " · " + n + " 条查询 · K=" + report.k + " · 无需相关性标注";
  $("content").hidden = !n;
  $("empty").hidden = !!n;
  $("save").hidden = !interactive || !n;
  $("jsonl").hidden = !n;
  $("send").hidden = !live;
  $("import").hidden = live || !interactive;
  $("home").classList.toggle("on", !live);
  $("live").classList.toggle("on", live);
  if (!n) return;
  const s = report.summary;
  const card = (name, value, detail) =>
    `<article class="card"><div class="label">${name}</div><strong>${value}</strong><small>${detail}</small></article>`;
  $("cards").innerHTML =
    card("待排查查询", s.flagged + " / " + n, "包含规则命中或待复核信号") +
    card(
      "空召回",
      s.counts.empty_retrieval || 0,
      "执行异常 " + (s.counts.execution_error || 0) + " 条，单独统计",
    ) +
    card(
      "引用越界",
      s.observed.citations ? s.counts.unknown_citation || 0 : "—",
      "已采集引用 " + s.observed.citations + " 条",
    ) +
    card(
      "P95 耗时",
      s.p95_ms == null ? "—" : +s.p95_ms.toFixed(1) + " ms",
      "已记录耗时 " + s.observed.latency_ms + " 条",
    );
  const counts = Object.entries(s.counts).sort((a, b) => b[1] - a[1]);
  const signals = new Set(
    report.cases.flatMap((c) =>
      c.issues.filter((i) => i.kind === "signal").map((i) => i.code),
    ),
  );
  $("bars").innerHTML =
    counts
      .map(
        ([k, count]) =>
          `<button data-rule="${esc(k)}"><span>${esc(info(k)[0])}</span><div class="track"><div style="width:${(100 * count) / n}%;background:${signals.has(k) ? "#d9a248" : "#db7558"}"></div></div><b>${count}</b></button>`,
      )
      .join("") || '<p class="empty">本批记录未触发已配置规则</p>';
  $("instrument").innerHTML = Object.entries(stages)
    .map(([key, name]) => {
      const filled = report.cases.filter((c) => c[key]?.length).length;
      const empty = report.cases.filter(
        (c) => c[key]?.length === 0 && !(key === "retrieved" && c.error),
      ).length;
      return `<div class="instrument"><span>${name}</span><div class="track"><div style="width:${(100 * filled) / n}%"></div><div style="width:${(100 * empty) / n}%"></div></div><small>${filled} / ${empty} / ${n - filled - empty}</small></div>`;
    })
    .join("");
  const prev = $("filter").value;
  $("filter").innerHTML =
    '<option value="">全部轨迹</option><option value="fact">规则命中</option><option value="signal">待复核信号</option><option value="none">未触发规则</option>' +
    counts
      .map(([k, v]) => `<option value="${esc(k)}">${esc(info(k)[0])} (${v})</option>`)
      .join("");
  $("filter").value = prev;
  if ($("filter").selectedIndex < 0) $("filter").value = "";
  $("foot").textContent =
    "红色表示可核对的现象，黄色表示待复核信号。未采集用 — 表示，空列表用 0 表示。无标注时不计算召回率，也不判断回答是否正确。";
  list();
}
function list() {
  if (!report) return;
  const q = $("search").value.toLowerCase().trim(),
    f = $("filter").value;
  let count = 0;
  $("rows").innerHTML =
    report.cases
      .map((c, i) => {
        if (
          ![c.id, c.query, c.source || ""].join(" ").toLowerCase().includes(q)
        )
          return "";
        if (
          f &&
          !(f === "none" && !c.issues.length) &&
          !c.issues.some((item) => [item.kind, item.code].includes(f))
        )
          return "";
        count++;
        const size = (key) =>
          key === "retrieved" && c.error && !c.retrieved.length
            ? "—"
            : (c[key]?.length ?? "—");
        return `<tr tabindex="0" data-index="${i}"><td>${esc(c.query)}<small>${esc(c.source || "custom")} · ${esc(c.id)}</small></td><td>${["retrieved", "reranked", "context"].map(size).join("　→　")}</td><td>${ms(c)}</td><td>${c.issues.map(issue).join("") || tag("未触发规则", "present")}</td><td>›</td></tr>`;
      })
      .join("") || '<tr><td class="empty" colspan="5">没有匹配的轨迹</td></tr>';
  $("count").textContent = count + " / " + report.cases.length;
}
function detail(c) {
  const chips = (a) => a.map((v) => `<code>${esc(v)}</code>`).join("");
  $("path").innerHTML =
    `<small>${esc(c.source || "custom")} · ${esc(c.id)} · ${ms(c)}</small><h2>${esc(c.query)}</h2>
 ${c.error ? '<p class="down">' + esc(c.error) + "</p>" : ""}
 ${c.issues.map((i) => `<article>${issue(i)} <small>${i.kind === "signal" ? "待复核信号" : "规则命中"}</small><p>${esc(info(i.code)[1])}</p>${chips(i.ids)}</article>`).join("") || "<p>已采集字段未触发规则。检索质量仍需结合标注判断。</p>"}
 <h3>采集路径</h3>${Object.entries(stages)
   .map(
     ([k, t]) =>
       `<article><b>${t}</b>　${!c[k] ? "未采集" : c[k].length ? chips(c[k]) : c.error && k === "retrieved" ? "执行异常" : "空列表"}</article>`,
   )
   .join("")}
 ${c.snippets ? "<details><summary>片段原文</summary><pre>" + esc(JSON.stringify(c.snippets, null, 2)) + "</pre></details>" : ""}`;
  $("drawer").showModal();
  $("drawer").scrollTop = 0;
}
$("search").oninput = list;
$("filter").onchange = list;
$("rows").onclick = (e) => {
  const row = e.target.closest("tr[data-index]");
  if (row) detail(report.cases[row.dataset.index]);
};
$("rows").onkeydown = (e) => {
  if (e.key === "Enter") e.target.click();
};
$("bars").onclick = (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  $("filter").value = b.dataset.rule;
  $("search").value = "";
  list();
  $("rows").closest("article").scrollIntoView({ behavior: "smooth" });
};
document
  .querySelectorAll("[data-close]")
  .forEach((el) => (el.onclick = () => el.closest("dialog").close()));
function download(data, ext) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([data], {
      type: ext === "html" ? "text/html" : "application/x-ndjson",
    }),
  );
  a.download = "raglens-traces." + ext;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
$("jsonl").onclick = () =>
  download(
    report.cases.map((c) => JSON.stringify(original(c))).join("\n") + "\n",
    "jsonl",
  );
async function post(path, body) {
  const response = await fetch("/api/v1/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const t = await response.text();
    let why = t;
    try {
      why = JSON.parse(t).error;
    } catch {}
    throw Error(why);
  }
  return response;
}
async function poll() {
  if (!live || busy) return;
  const id = generation;
  busy = true;
  try {
    const response = await fetch("/api/v1/traces?after=" + revision, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw Error("服务不可用");
    const snap = await response.json();
    if (!live || id !== generation) return;
    message("");
    if (revision !== snap.revision) {
      revision = snap.revision;
      report = snap.report || null;
      render();
    }
  } catch (e) {
    if (live && id === generation)
      message("实时连接中断，正在重试。当前显示上次收到的记录。");
  } finally {
    busy = false;
  }
}
function switchView(next) {
  generation++;
  live = next;
  revision = "";
  report = live ? null : saved;
  $("filter").value = "";
  $("search").value = "";
  message("");
  render();
  if (live) poll();
}
$("nav").hidden = !interactive;
if (interactive) {
  const setup =
    'import raglens\nclient = raglens.init("' + location.origin + '")\n';
  $("quick").textContent = $("python").textContent =
    setup +
    '\n@raglens.observe()\ndef search(query):\n    return ["doc-1", "doc-1", "doc-2"]\n\nsearch("如何设置检索阈值？")';
  $("lc").textContent =
    setup +
    'retriever.invoke(query, config={"callbacks": [client.langchain()]})';
  $("li").textContent =
    setup +
    "retriever.callback_manager.add_handler(client.llamaindex())\nretriever.retrieve(query)";
  $("http").textContent =
    "POST " +
    location.origin +
    '/api/v1/traces\nContent-Type: application/json\n\n{"query":"如何重建索引？","retrieved":["a","b"],"context":["a"],"citations":["b"],"source":"java"}';
  $("connect").onclick = $("how").onclick = () => $("guide").showModal();
  $("live").onclick = () => {
    location.hash = "live";
  };
  $("home").onclick = () => {
    location.hash = "diagnose";
  };
  window.onhashchange = () => switchView(location.hash === "#live");
  $("labeled").onclick = () => location.assign("/labeled");
  $("send").onclick = async () => {
    try {
      await post("traces", {
        query: "[测试] 向量检索如何去重？",
        source: "workbench",
        retrieved: ["a", "a", "b"],
        context: ["a"],
        citations: ["b"],
      });
      await poll();
    } catch (ex) {
      message(ex.message);
    }
  };
  $("import").onclick = () => {
    $("error").textContent = "";
    $("loader").showModal();
  };
  $("load").onsubmit = async (e) => {
    e.preventDefault();
    $("submit").disabled = true;
    try {
      const file = $("file").files[0];
      saved = await (
        await post("diagnose", { jsonl: await file.text(), k: +$("k").value })
      ).json();
      label = file.name;
      $("loader").close();
      switchView(false);
    } catch (ex) {
      $("error").textContent = ex.message;
    } finally {
      $("submit").disabled = false;
    }
  };
  $("save").onclick = async () => {
    try {
      download(
        await (
          await post("export", {
            rows: report.cases.map(original),
            k: report.k,
          })
        ).text(),
        "html",
      );
    } catch (e) {
      message(e.message);
    }
  };
  setInterval(poll, 2000);
}
switchView(interactive && location.hash === "#live");
