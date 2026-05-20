# Docker 打包与部署

## 构建镜像

在项目根目录执行：

```bash
docker build -t proxypool-web:latest .
```

## 运行容器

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
http://127.0.0.1:8080
```

## 使用 Docker Compose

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

## 推送到镜像仓库

以 Docker Hub 为例：

```bash
docker tag proxypool-web:latest yourname/proxypool-web:latest
docker push yourname/proxypool-web:latest
```

服务器上拉取运行：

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

## 数据持久化

SQLite 数据库默认路径：

```text
/app/data/proxypool.sqlite3
```

务必挂载 `/app/data`，否则删除容器后数据会丢失。

## 注意事项

- `.dockerignore` 已排除本地 SQLite、日志、缓存文件，避免把运行数据打进镜像。
- 如果部署到公网，建议在 Nginx、Caddy、Traefik 等反向代理上加访问认证。
- 免费订阅源质量不稳定，首次启动后建议手动点击“抓取”和“检测”。

