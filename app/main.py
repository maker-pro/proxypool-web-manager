import asyncio
import re
from typing import Any

import httpx
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import db
from .checker import check_tcp_latency
from .clash import build_clash_config, build_proxy_list
from .parser import parse_subscription


app = FastAPI(title="ProxyPool Web Manager")
task_lock = asyncio.Lock()


class SourceIn(BaseModel):
    url: str = Field(min_length=8)


class SourceBatchIn(BaseModel):
    urls: list[str] = Field(min_length=1)


class SettingsIn(BaseModel):
    check_interval_minutes: int = Field(ge=1, le=1440)


@app.on_event("startup")
async def startup() -> None:
    db.init_db()
    seed_default_sources()
    asyncio.create_task(scheduler())


def seed_default_sources() -> None:
    defaults = [
        "https://raw.githubusercontent.com/free18/v2ray/refs/heads/main/v.txt",
        "https://proxy.v2gh.com/https://raw.githubusercontent.com/Pawdroid/Free-servers/main/sub",
        "https://raw.githubusercontent.com/snakem982/proxypool/main/source/clash-meta.yaml",
        "https://raw.githubusercontent.com/snakem982/proxypool/main/source/clash-meta-2.yaml",
        "https://raw.githubusercontent.com/snakem982/proxypool/main/source/v2ray-2.txt",
    ]
    for url in defaults:
        db.add_source(url)


def normalize_source_urls(values: list[str]) -> list[str]:
    urls = []
    seen = set()
    for value in values:
        for item in re.split(r"[\s,，]+", value.strip()):
            if not item or not item.startswith(("http://", "https://")):
                continue
            if item in seen:
                continue
            seen.add(item)
            urls.append(item)
    return urls


async def scheduler() -> None:
    while True:
        minutes = int(db.get_setting("check_interval_minutes", "30"))
        await asyncio.sleep(minutes * 60)
        await crawl_all()
        await check_all()


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return HTML


@app.get("/api/sources")
async def sources() -> list[dict[str, Any]]:
    return db.list_sources()


@app.post("/api/sources")
async def add_source(payload: SourceIn) -> dict[str, str]:
    db.add_source(payload.url)
    return {"status": "ok"}


@app.post("/api/sources/batch")
async def add_sources_batch(payload: SourceBatchIn) -> dict[str, Any]:
    urls = normalize_source_urls(payload.urls)
    for url in urls:
        db.add_source(url)
    return {"status": "ok", "added": len(urls), "urls": urls}


@app.delete("/api/sources/{source_id}")
async def remove_source(source_id: int) -> dict[str, str]:
    db.delete_source(source_id)
    return {"status": "ok"}


@app.get("/api/nodes")
async def nodes(
    country: str | None = None,
    protocol: str | None = None,
    max_latency: int | None = Query(default=None, ge=1),
    usable: bool | None = True,
    sort: str = "latency",
    limit: int = Query(default=500, ge=1, le=5000),
) -> list[dict[str, Any]]:
    return db.list_nodes(
        {
            "country": country,
            "protocol": protocol,
            "max_latency": max_latency,
            "usable": usable,
            "sort": sort,
            "limit": limit,
        }
    )


@app.get("/api/stats")
async def stats() -> dict[str, Any]:
    data = db.stats()
    data["check_interval_minutes"] = int(db.get_setting("check_interval_minutes", "30"))
    return data


@app.post("/api/settings")
async def settings(payload: SettingsIn) -> dict[str, str]:
    db.set_setting("check_interval_minutes", str(payload.check_interval_minutes))
    return {"status": "ok"}


@app.post("/api/tasks/crawl")
async def crawl_task() -> dict[str, Any]:
    return await crawl_all()


@app.post("/api/tasks/check")
async def check_task() -> dict[str, Any]:
    return await check_all()


@app.get("/sub/clash", response_class=PlainTextResponse)
async def clash_sub(
    country: str | None = None,
    protocol: str | None = None,
    max_latency: int | None = Query(default=None, ge=1),
) -> str:
    nodes = db.list_nodes(
        {
            "country": country,
            "protocol": protocol,
            "max_latency": max_latency,
            "usable": True,
            "sort": "latency",
            "limit": 1000,
        }
    )
    return build_clash_config(nodes)


@app.get("/api/proxies", response_class=PlainTextResponse)
@app.get("/sub/proxies", response_class=PlainTextResponse)
async def proxy_list_sub(
    country: str | None = None,
    protocol: str | None = None,
    max_latency: int | None = Query(default=None, ge=1),
    usable: bool = True,
    limit: int = Query(default=1000, ge=1, le=5000),
) -> str:
    nodes = db.list_nodes(
        {
            "country": country,
            "protocol": protocol,
            "max_latency": max_latency,
            "usable": usable,
            "sort": "latency",
            "limit": limit,
        }
    )
    return build_proxy_list(nodes)


async def crawl_all() -> dict[str, Any]:
    async with task_lock:
        total = 0
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            for source in db.list_sources():
                if not source["enabled"]:
                    continue
                try:
                    resp = await client.get(source["url"])
                    resp.raise_for_status()
                    parsed = parse_subscription(resp.text)
                    for node in parsed:
                        db.upsert_node(node, source["url"])
                    db.update_source_result(source["url"], None)
                    total += len(parsed)
                except Exception as exc:
                    db.update_source_result(source["url"], str(exc)[:300])
        return {"status": "ok", "parsed": total}


async def check_all() -> dict[str, Any]:
    async with task_lock:
        nodes = db.list_nodes({"usable": None, "limit": 5000})
        sem = asyncio.Semaphore(100)

        async def run_one(node: dict[str, Any]) -> None:
            async with sem:
                usable, latency = await check_tcp_latency(node["server"], int(node["port"]))
                db.set_check_result(node["id"], usable, latency)

        await asyncio.gather(*(run_one(node) for node in nodes))
        deleted = db.purge_dead_nodes()
        return {"status": "ok", "checked": len(nodes), "deleted": deleted}


HTML = """
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ProxyPool Manager</title>
  <style>
    :root { color-scheme: light; font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
    body { margin: 0; background: #f6f7f9; color: #18202a; }
    header { background: #101820; color: white; padding: 20px 28px; display: flex; justify-content: space-between; align-items: center; gap: 16px; }
    h1 { margin: 0; font-size: 22px; letter-spacing: 0; }
    main { max-width: 1180px; margin: 0 auto; padding: 24px; }
    section { margin-bottom: 24px; }
    .stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
    .stat, .panel { background: white; border: 1px solid #dde2e8; border-radius: 8px; padding: 16px; }
    .stat strong { display: block; font-size: 28px; margin-top: 6px; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    input, select, textarea { border: 1px solid #cbd3dc; border-radius: 6px; padding: 9px 10px; font-size: 14px; background: white; }
    textarea { width: 100%; min-height: 88px; box-sizing: border-box; resize: vertical; line-height: 1.45; }
    .source-actions { margin-top: 10px; }
    button, a.button { border: 0; border-radius: 6px; padding: 10px 13px; background: #1264a3; color: white; cursor: pointer; text-decoration: none; font-size: 14px; }
    button:disabled { cursor: wait; opacity: .72; }
    button.secondary { background: #3b4a5a; }
    button.danger { background: #b42318; }
    table { width: 100%; border-collapse: collapse; background: white; border: 1px solid #dde2e8; border-radius: 8px; overflow: hidden; }
    th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid #edf0f3; font-size: 14px; }
    th { background: #eef2f5; color: #384657; position: sticky; top: 0; z-index: 1; }
    tr:last-child td { border-bottom: 0; }
    .table-scroll { border: 1px solid #dde2e8; border-radius: 8px; background: white; overflow: auto; }
    .nodes-scroll { max-height: min(64vh, 720px); }
    .table-scroll table { border: 0; border-radius: 0; }
    footer { color: #667085; font-size: 13px; padding: 8px 0 24px; }
    footer a { color: #1264a3; }
    .busy { display: none; align-items: center; gap: 8px; color: #dbeafe; font-size: 14px; }
    .busy.active { display: inline-flex; }
    .spinner { width: 15px; height: 15px; border: 2px solid rgba(255,255,255,.35); border-top-color: white; border-radius: 50%; animation: spin .8s linear infinite; }
    @keyframes spin { to { transform: rotate(360deg); } }
    .muted { color: #667085; }
    .ok { color: #087443; font-weight: 650; }
    .bad { color: #b42318; font-weight: 650; }
    .docs { line-height: 1.65; }
    .docs h2 { margin-top: 0; }
    .docs h3 { margin: 18px 0 8px; font-size: 17px; }
    .docs p { margin: 6px 0; }
    .docs code { background: #eef2f5; border: 1px solid #dde2e8; border-radius: 5px; padding: 2px 5px; }
    .docs pre { background: #101820; color: #e8eef6; border-radius: 8px; overflow-x: auto; padding: 12px; margin: 8px 0 12px; }
    .docs pre code { background: transparent; border: 0; color: inherit; padding: 0; }
    .docs ul { margin-top: 6px; padding-left: 22px; }
    .drawer-backdrop { position: fixed; inset: 0; background: rgba(16, 24, 32, .38); opacity: 0; pointer-events: none; transition: opacity .18s ease; z-index: 20; }
    .drawer-backdrop.active { opacity: 1; pointer-events: auto; }
    .docs-drawer { position: fixed; top: 0; right: 0; width: min(760px, 92vw); height: 100vh; box-sizing: border-box; overflow-y: auto; background: white; border-left: 1px solid #dde2e8; box-shadow: -18px 0 42px rgba(16, 24, 32, .22); padding: 22px; transform: translateX(100%); transition: transform .2s ease; z-index: 21; margin: 0; border-radius: 0; }
    .docs-drawer.active { transform: translateX(0); }
    .docs-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
    .docs-header h2 { margin: 0; }
    @media (max-width: 760px) {
      header { align-items: flex-start; flex-direction: column; }
      main { padding: 14px; }
      .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .nodes-scroll { max-height: 58vh; }
      table { display: block; overflow-x: auto; }
    }
  </style>
</head>
<body>
  <header>
    <h1>ProxyPool Manager</h1>
    <div class="toolbar">
      <a class="button" href="/sub/clash">Clash 订阅</a>
      <a class="button" href="/api/proxies">Proxy API</a>
      <button class="secondary" onclick="openDocs()">说明文档</button>
      <button id="crawlBtn" class="secondary" onclick="crawl()">抓取</button>
      <button id="checkBtn" class="secondary" onclick="check()">检测</button>
      <span id="busy" class="busy"><span class="spinner"></span><span id="busyText">处理中</span></span>
    </div>
  </header>
  <main>
    <section class="stats">
      <div class="stat">总节点<strong id="total">0</strong></div>
      <div class="stat">可用节点<strong id="usable">0</strong></div>
      <div class="stat">平均延迟<strong id="avg">0ms</strong></div>
      <div class="stat">检测间隔<strong id="interval">30m</strong></div>
    </section>

    <section class="panel">
      <div>
        <textarea id="sourceUrls" placeholder="输入订阅链接、公开网页或 Telegram Web 频道地址；支持一行一个，也支持空格或逗号分隔"></textarea>
      </div>
      <div class="toolbar source-actions">
        <button onclick="addSources()">批量添加订阅源</button>
        <input id="intervalInput" type="number" min="1" max="1440" value="30" style="width:90px">
        <button class="secondary" onclick="saveInterval()">保存间隔</button>
      </div>
    </section>

    <section>
      <h2>订阅源</h2>
      <table>
        <thead><tr><th>ID</th><th>地址</th><th>上次抓取</th><th>错误</th><th></th></tr></thead>
        <tbody id="sources"></tbody>
      </table>
    </section>

    <section>
      <div class="toolbar" style="margin-bottom:10px">
        <h2 style="margin-right:auto">节点列表</h2>
        <select id="protocol" onchange="loadNodes()">
          <option value="">全部协议</option><option>ss</option><option>ssr</option><option>vmess</option><option>trojan</option>
        </select>
        <input id="country" placeholder="国家，如 US/HK/JP" oninput="loadNodes()" style="width:150px">
        <input id="latency" type="number" placeholder="最大延迟" oninput="loadNodes()" style="width:130px">
      </div>
      <div class="table-scroll nodes-scroll">
        <table>
          <thead><tr><th>名称</th><th>协议</th><th>国家</th><th>地址</th><th>延迟</th><th>状态</th></tr></thead>
          <tbody id="nodes"></tbody>
        </table>
      </div>
    </section>
    <div id="docsBackdrop" class="drawer-backdrop" onclick="closeDocs()"></div>
    <section id="docs" class="docs-drawer docs">
      <div class="docs-header">
        <h2>使用说明 / API 文档</h2>
        <button class="secondary" onclick="closeDocs()">关闭</button>
      </div>
      <p>本项目用于聚合公开订阅源中的代理节点，解析、去重、检测可用性后，输出节点列表和 Clash 可直接使用的订阅配置。存储使用 SQLite，不依赖 MySQL、Redis，适合后续 Docker 部署到 Linux 服务器。</p>

      <h3>常用地址</h3>
      <pre><code>Web 管理页:  http://127.0.0.1:8080/
Clash 订阅:  http://127.0.0.1:8080/sub/clash
节点 YAML:   http://127.0.0.1:8080/api/proxies
节点 JSON:   http://127.0.0.1:8080/api/nodes
统计信息:    http://127.0.0.1:8080/api/stats</code></pre>

      <h3>筛选参数</h3>
      <p>以下参数可用于 <code>/sub/clash</code>、<code>/api/proxies</code>、<code>/sub/proxies</code> 和 <code>/api/nodes</code>。</p>
      <ul>
        <li><code>country</code>: 国家或地区代码，例如 <code>US</code>、<code>HK</code>、<code>JP</code>。</li>
        <li><code>protocol</code>: 协议类型，例如 <code>ss</code>、<code>ssr</code>、<code>vmess</code>、<code>trojan</code>。</li>
        <li><code>max_latency</code>: 最大延迟，单位毫秒，例如 <code>300</code> 表示只要 300ms 以内的节点。</li>
        <li><code>usable</code>: 是否只返回可用节点，默认 <code>true</code>。主要用于 <code>/api/nodes</code> 和 <code>/api/proxies</code>。</li>
        <li><code>limit</code>: 返回数量限制，默认 500 或 1000，最大 5000。</li>
      </ul>

      <h3>请求示例</h3>
      <pre><code>只要 300ms 以内的 Clash 订阅:
http://127.0.0.1:8080/sub/clash?max_latency=300

只要香港 500ms 以内节点:
http://127.0.0.1:8080/sub/clash?country=HK&max_latency=500

只要 vmess 节点:
http://127.0.0.1:8080/api/proxies?protocol=vmess

JSON 节点列表，按延迟排序:
http://127.0.0.1:8080/api/nodes?sort=latency&usable=true</code></pre>

      <h3>订阅输出说明</h3>
      <p><code>/sub/clash</code> 输出完整 Clash 配置，策略组已按常用方式整理：<code>PROXY</code> 在最上方，里面第一个选项是 <code>AUTO</code>，第二个是 <code>FALLBACK</code>，后面是按国家/地区生成的分组和 <code>DIRECT</code>。</p>
      <p><code>/api/proxies</code> 和 <code>/sub/proxies</code> 只输出 <code>proxies:</code> 节点列表，适合给订阅转换器或其他工具消费。</p>

      <h3>后台任务</h3>
      <ul>
        <li>服务启动后会自动运行定时任务，默认每 30 分钟抓取并检测一次。</li>
        <li>可以在页面上修改检测间隔，设置会保存到 SQLite。</li>
        <li>点击“抓取”会立即拉取所有启用订阅源。</li>
        <li>点击“检测”会立即检测节点 TCP 连通性和延迟。</li>
        <li>节点连续检测失败 3 次后会被删除，避免临时网络波动导致误删。</li>
      </ul>

      <h3>注意事项</h3>
      <ul>
        <li>当前检测方式是 TCP 连接延迟，属于轻量可用性初筛，不等同于真实代理出站测试。</li>
        <li>免费公开订阅源质量不稳定，可能包含过期、重复、格式错误或 Clash 不兼容节点。</li>
        <li>Clash 输出会自动过滤明显异常的 SS 加密方式和包含控制字符的节点，避免导入失败。</li>
        <li>国家识别优先依赖节点名称中的国家/地区信息，后续可以接入 GeoIP 做更准确识别。</li>
        <li>如果部署到公网，建议在反向代理层添加访问密码，避免管理页面和订阅接口被公开滥用。</li>
      </ul>
    </section>
    <footer>
      Inspired by <a href="https://github.com/zu1k/proxypool">zu1k/proxypool</a>.
    </footer>
  </main>
  <script>
    const fmtTime = ts => ts ? new Date(ts * 1000).toLocaleString() : '-';
    async function api(url, opts) {
      const res = await fetch(url, opts);
      if (!res.ok) throw new Error(await res.text());
      return res.json();
    }
    async function refresh() { await Promise.all([loadStats(), loadSources(), loadNodes()]); }
    async function loadStats() {
      const s = await api('/api/stats');
      total.textContent = s.total;
      usable.textContent = s.usable;
      avg.textContent = `${s.avg_latency}ms`;
      interval.textContent = `${s.check_interval_minutes}m`;
      intervalInput.value = s.check_interval_minutes;
    }
    async function loadSources() {
      const list = await api('/api/sources');
      sources.innerHTML = list.map(s => `<tr>
        <td>${s.id}</td><td>${s.url}</td><td>${fmtTime(s.last_crawled_at)}</td>
        <td class="muted">${s.last_error || ''}</td>
        <td><button class="danger" onclick="removeSource(${s.id})">删除</button></td>
      </tr>`).join('');
    }
    async function loadNodes() {
      const params = new URLSearchParams({sort: 'latency', limit: '500'});
      if (protocol.value) params.set('protocol', protocol.value);
      if (country.value) params.set('country', country.value.toUpperCase());
      if (latency.value) params.set('max_latency', latency.value);
      const list = await api(`/api/nodes?${params}`);
      nodes.innerHTML = list.map(n => `<tr>
        <td>${n.name || '-'}</td><td>${n.protocol}</td><td>${n.country || '-'}</td>
        <td>${n.server}:${n.port}</td><td>${n.latency_ms ? n.latency_ms + 'ms' : '-'}</td>
        <td class="${n.usable ? 'ok' : 'bad'}">${n.usable ? '可用' : '不可用'}</td>
      </tr>`).join('');
    }
    function parseSourceUrls(text) {
      return [...new Set(text.split(/[\s,，]+/).map(v => v.trim()).filter(v => /^https?:\/\//.test(v)))];
    }
    async function addSources() {
      const urls = parseSourceUrls(sourceUrls.value);
      if (!urls.length) return alert('请输入有效的 http 或 https 链接');
      const result = await api('/api/sources/batch', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({urls})});
      sourceUrls.value = '';
      await refresh();
      alert(`已添加 ${result.added} 个订阅源`);
    }
    async function removeSource(id) {
      await api(`/api/sources/${id}`, {method:'DELETE'});
      await refresh();
    }
    async function saveInterval() {
      await api('/api/settings', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({check_interval_minutes: Number(intervalInput.value)})});
      await loadStats();
    }
    function setBusy(active, text) {
      busy.classList.toggle('active', active);
      busyText.textContent = text || '处理中';
      crawlBtn.disabled = active;
      checkBtn.disabled = active;
    }
    function openDocs() {
      docs.classList.add('active');
      docsBackdrop.classList.add('active');
    }
    function closeDocs() {
      docs.classList.remove('active');
      docsBackdrop.classList.remove('active');
    }
    async function runTask(url, text) {
      setBusy(true, text);
      try {
        await api(url, {method:'POST'});
        await refresh();
      } catch (err) {
        alert(err.message || String(err));
      } finally {
        setBusy(false);
      }
    }
    async function crawl() { await runTask('/api/tasks/crawl', '正在抓取订阅'); }
    async function check() { await runTask('/api/tasks/check', '正在检测节点'); }
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape') closeDocs();
    });
    refresh();
    setInterval(refresh, 15000);
  </script>
</body>
</html>
"""
