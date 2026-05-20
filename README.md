# ProxyPool Web Manager

一个轻量的代理节点聚合与管理项目，参考 [zu1k/proxypool](https://github.com/zu1k/proxypool) 的核心思路，提供 Web 管理页面、订阅源管理、节点抓取解析、去重、可用性检测、Clash 订阅输出和节点 API。

本项目默认使用 SQLite 存储，不依赖 MySQL、Redis，适合个人服务器、NAS、Windows 本机或 Docker 环境运行。

## 功能特性

- Web 页面管理订阅源，支持批量添加订阅链接。
- 支持解析 `ss`、`ssr`、`vmess`、`trojan` 和 Clash YAML 节点。
- 自动去重并保存节点信息。
- 自动检测节点 TCP 连通性和延迟。
- 支持手动抓取、手动检测。
- 支持后台定时抓取和检测，默认 30 分钟。
- 节点连续检测失败 3 次后自动删除。
- 提供 Clash 完整订阅 `/sub/clash`。
- 提供只包含 `proxies:` 的节点 YAML API。
- 提供 JSON 节点列表 API。
- Clash 订阅内置 `PROXY`、`AUTO`、`FALLBACK` 和国家/地区分组。
- 支持按国家、协议、最大延迟筛选节点。
- 可直接打包为 Docker 镜像部署。

## 项目说明

当前节点可用性检测方式是 TCP 连接延迟检测，适合做轻量初筛。它只能说明节点地址和端口可连接，不等于完整代理出站一定可用。

如果你需要更严格的可用性检测，后续可以接入 `sing-box` 或 `xray-core`，为每个节点生成临时出站配置并请求测试 URL。

## 项目结构

```text
app/
  main.py       FastAPI 入口、Web 页面、API、后台任务
  db.py         SQLite 数据访问
  parser.py     订阅、URI、Clash YAML 解析
  checker.py    节点 TCP 延迟检测
  clash.py      Clash 配置和 proxies 列表生成
  text.py       文本清洗和控制字符过滤
data/           SQLite 数据目录
docs/           补充文档
Dockerfile      Docker 镜像构建文件
docker-compose.yml
requirements.txt
run_windows.bat Windows 一键运行脚本
```

## Windows 运行

项目根目录已经提供一键启动脚本：

```bat
run_windows.bat
```

双击运行，或在 CMD / PowerShell 中执行：

```bat
cd /d G:\python_project\proxypool
run_windows.bat
```

脚本会自动执行：

1. 检测全局 `python`。
2. 检测全局 `pip`。
3. 使用全局 Python / pip 安装 `requirements.txt`。
4. 创建 `data` 目录。
5. 设置 SQLite 数据库路径。
6. 启动服务：

```bat
python -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

启动后访问：

```text
http://127.0.0.1:8080
```

如果安装依赖失败，可以先设置代理：

```bat
set HTTP_PROXY=http://127.0.0.1:7890
set HTTPS_PROXY=http://127.0.0.1:7890
run_windows.bat
```

## Linux 运行

推荐使用 Python 虚拟环境：

```bash
cd /opt/proxypool

python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

mkdir -p data
export PROXYPOOL_DB=/opt/proxypool/data/proxypool.sqlite3

uvicorn app.main:app --host 0.0.0.0 --port 8080
```

访问：

```text
http://服务器IP:8080
```

后台运行可以使用 `nohup`：

```bash
nohup .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8080 > data/server.log 2>&1 &
```

也可以使用 `systemd`、`supervisor` 或 Docker 部署。

## Docker 构建镜像

在项目根目录执行：

```bash
docker build -t proxypool-web:latest .
```

查看镜像：

```bash
docker images | grep proxypool-web
```

## Docker 创建容器

```bash
docker run -d \
  --name proxypool-web \
  --restart unless-stopped \
  -p 8080:8080 \
  -v "$(pwd)/data:/app/data" \
  -e PROXYPOOL_DB=/app/data/proxypool.sqlite3 \
  proxypool-web:latest
```

访问：

```text
http://服务器IP:8080
```

查看日志：

```bash
docker logs -f proxypool-web
```

停止容器：

```bash
docker stop proxypool-web
```

删除容器：

```bash
docker rm proxypool-web
```

## Docker Compose

也可以直接使用 `docker-compose.yml`：

```bash
docker compose up -d --build
```

查看日志：

```bash
docker compose logs -f
```

停止：

```bash
docker compose down
```

数据默认保存在：

```text
./data/proxypool.sqlite3
```

请务必挂载 `/app/data`，否则删除容器后 SQLite 数据会丢失。

## 推送镜像

以 Docker Hub 为例：

```bash
docker tag proxypool-web:latest yourname/proxypool-web:latest
docker push yourname/proxypool-web:latest
```

服务器拉取运行：

```bash
docker pull yourname/proxypool-web:latest

docker run -d \
  --name proxypool-web \
  --restart unless-stopped \
  -p 8080:8080 \
  -v /opt/proxypool/data:/app/data \
  -e PROXYPOOL_DB=/app/data/proxypool.sqlite3 \
  yourname/proxypool-web:latest
```

## 常用地址

```text
Web 管理页:  http://127.0.0.1:8080/
Clash 订阅:  http://127.0.0.1:8080/sub/clash
节点 YAML:   http://127.0.0.1:8080/api/proxies
节点 YAML:   http://127.0.0.1:8080/sub/proxies
节点 JSON:   http://127.0.0.1:8080/api/nodes
统计信息:    http://127.0.0.1:8080/api/stats
```

## API 参数

以下参数可用于 `/sub/clash`、`/api/proxies`、`/sub/proxies` 和 `/api/nodes`。

| 参数 | 说明 | 示例 |
| --- | --- | --- |
| `country` | 国家或地区代码 | `US`、`HK`、`JP` |
| `protocol` | 节点协议 | `ss`、`ssr`、`vmess`、`trojan` |
| `max_latency` | 最大延迟，单位毫秒 | `300` |
| `usable` | 是否只返回可用节点 | `true`、`false` |
| `limit` | 返回数量限制 | `1000` |
| `sort` | 排序方式，主要用于 JSON API | `latency` |

## API 示例

获取 300ms 以内的 Clash 订阅：

```text
http://127.0.0.1:8080/sub/clash?max_latency=300
```

获取香港 500ms 以内节点：

```text
http://127.0.0.1:8080/sub/clash?country=HK&max_latency=500
```

获取 vmess 节点 YAML：

```text
http://127.0.0.1:8080/api/proxies?protocol=vmess
```

获取 JSON 节点列表：

```text
http://127.0.0.1:8080/api/nodes?usable=true&sort=latency
```

批量添加订阅源：

```http
POST /api/sources/batch
Content-Type: application/json

{
  "urls": [
    "https://example.com/sub1",
    "https://example.com/sub2"
  ]
}
```

手动抓取：

```http
POST /api/tasks/crawl
```

手动检测：

```http
POST /api/tasks/check
```

修改检测间隔：

```http
POST /api/settings
Content-Type: application/json

{
  "check_interval_minutes": 30
}
```

## Clash 订阅说明

`/sub/clash` 会输出完整 Clash 配置，策略组已整理为：

```text
PROXY
AUTO
FALLBACK
国家/地区分组
```

`PROXY` 组中第一个选项是 `AUTO`，第二个是 `FALLBACK`，后面是按国家或地区生成的分组，最后是 `DIRECT`。

`AUTO` 使用 `url-test` 自动选择低延迟节点。

`FALLBACK` 使用 `fallback` 做故障转移。

国家/地区分组也使用 `url-test`，可以在指定区域内自动选择低延迟节点。

## 后台任务

服务启动后会自动启动后台任务：

1. 按设置的间隔等待，默认 30 分钟。
2. 自动抓取所有启用的订阅源。
3. 自动检测所有节点。
4. 连续检测失败 3 次的节点会被删除。

Web 页面中也可以手动点击“抓取”和“检测”。

## 数据持久化

默认 SQLite 数据库路径：

```text
data/proxypool.sqlite3
```

Docker 容器内路径：

```text
/app/data/proxypool.sqlite3
```

迁移时只需要备份 `data` 目录即可。

## 安全建议

- 不建议直接把 Web 管理页暴露到公网。
- 如需公网访问，请使用 Nginx、Caddy、Traefik 等反向代理添加 Basic Auth 或其他认证。
- 订阅接口可能泄露可用节点信息，请谨慎分享。
- 免费公开订阅源质量不稳定，可能包含失效、重复、恶意或格式错误节点。
- 如果用于生产或长期服务，请定期备份 SQLite 数据库。

## 引用声明

本项目设计参考了以下项目的思路：

- [zu1k/proxypool](https://github.com/zu1k/proxypool)

`zu1k/proxypool` 是一个优秀的代理池项目，核心能力包括公开源抓取、协议链接提取、去重、检测和订阅输出。本项目并非其官方版本，也不是其直接分支，而是基于类似需求重新设计的轻量 Web 管理实现。

如你在本项目中继续使用、分发或二次开发，请保留对原项目思路来源的说明。

## 免责声明

本项目仅供学习、研究和个人网络测试使用。

使用者应自行确保使用行为符合所在国家或地区的法律法规、网络服务条款和相关规定。项目作者不对任何因使用本项目造成的直接或间接后果负责，包括但不限于账号风险、网络服务中断、数据泄露、法律责任或其他损失。

本项目不会主动提供、售卖或保证任何代理节点的可用性。公开订阅源中的内容来自互联网，节点质量、安全性、合法性和稳定性均无法保证。请勿将本项目用于非法用途、攻击行为、绕过授权访问、侵犯他人权益或其他违反法律法规的场景。

如果你不同意以上声明，请不要使用、部署或分发本项目。

## 更多文档

- Docker 详细说明：`docs/docker.md`
- 架构设计说明：`docs/architecture.md`

