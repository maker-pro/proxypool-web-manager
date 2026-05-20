# 项目设计

## 目标

做一个可复制到 Linux 服务器、后续可 Docker 化部署的代理节点聚合管理服务。它吸收 `zu1k/proxypool` 的核心流程：采集公开源、解析多协议节点、去重、检测可用性、输出订阅。

## 技术选型

- 后端：FastAPI
- 存储：SQLite
- 抓取：HTTPX
- 节点解析：内置 URI/Clash YAML 解析器
- Web 页面：单页原生 HTML/CSS/JS
- 部署：Docker / Docker Compose

选择 SQLite 是为了避免 MySQL、Redis 等额外服务，适合个人服务器和 NAS 这类“一份 compose 直接跑”的场景。

## 核心模块

### 订阅源管理

用户在 Web 页面添加订阅链接或公开网页链接。系统保存到 `sources` 表，并记录：

- 是否启用
- 上次抓取时间
- 上次错误信息

默认内置了你给出的 5 个免费订阅源。

### 抓取与解析

抓取任务会遍历启用的订阅源：

1. 下载源内容。
2. 如果整体是 Base64 订阅，先解码。
3. 从文本中提取 `ss://`、`ssr://`、`vmess://`、`trojan://`。
4. 如果内容是 Clash YAML，则读取 `proxies` 列表。
5. 生成节点指纹并写入 SQLite。

后续可以扩展的来源：

- Telegram Web 页面：`https://t.me/s/channel_name`
- GitHub raw 文件
- 普通网页上的公开节点文本
- 其他订阅聚合地址

### 去重策略

当前使用：

```text
sha256(protocol + server + port + raw-prefix)
```

这样同一服务器但不同密码、UUID、传输配置的节点不会被误合并。后续如果要更强去重，可以对协议字段做结构化归一化。

### 可用性检测

当前检测器使用 TCP connect 延迟：

- 成功连接：标记可用并记录 `latency_ms`
- 连接失败：标记不可用并增加 `fail_count`
- 连续失败达到阈值：删除节点

这是轻量初筛，不需要额外二进制程序。生产增强建议：

- 接入 `sing-box` 或 `xray-core`
- 为每个节点临时生成出站配置
- 请求 `http://www.gstatic.com/generate_204`
- 记录真实代理出站延迟

### 订阅输出

提供两个主要出口：

- `GET /api/nodes`：JSON 节点列表，给其他程序消费
- `GET /sub/clash`：Clash YAML 订阅链接

支持筛选：

- `country`
- `protocol`
- `max_latency`
- `usable`
- `sort=latency`

示例：

```text
/sub/clash?country=HK&max_latency=500
/api/nodes?protocol=vmess&usable=true&sort=latency
```

## 数据库表

### sources

保存订阅源地址、启用状态、抓取时间和错误。

### nodes

保存节点协议、名称、服务器、端口、国家、原始配置、延迟、可用状态和来源。

### settings

保存系统设置，目前包括：

- `check_interval_minutes`：后台检测间隔，默认 30。

## 后台任务

服务启动后开启后台循环：

```text
sleep(check_interval_minutes)
抓取所有源
检测所有节点
删除连续失败节点
```

Web 页面也可以手动触发抓取和检测。

## Docker 化设计

容器内：

- 应用目录：`/app`
- 数据目录：`/app/data`
- SQLite：`/app/data/proxypool.sqlite3`

宿主机挂载：

```yaml
volumes:
  - ./data:/app/data
```

因此迁移到其他 Linux 系统时，只需要复制项目目录和 `data` 目录。

## 后续增强路线

1. 增加真实代理检测器：sing-box/xray。
2. 增加 GeoIP 国家识别，而不是只靠节点名猜测。
3. 支持订阅源分类、启用/禁用、失败重试策略。
4. 增加访问密码或反向代理 Basic Auth。
5. 增加原始 Base64 订阅输出：`/sub/base64`。
6. 增加 Clash Meta 特有字段的完整保留。

