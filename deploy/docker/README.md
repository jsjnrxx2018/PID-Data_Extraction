# Docker 离线部署包

这个部署包包含 React 前端、FastAPI 后端、MinIO、三套 Docker 镜像，以及打包时导出的 `pid-projects` 数据。目标电脑不需要 Conda、Python 或 Node.js，也不需要大模型 API Key。

## 环境要求

- Windows 10/11：Docker Desktop，并启用 Linux containers
- Linux：Docker Engine 24+ 和 Docker Compose v2
- x86_64/AMD64 处理器
- 建议至少 8 GB 内存和 8 GB 可用磁盘

## 首次启动

1. 解压整个目录，不要只复制其中的脚本。
2. 复制 `docker.env.example` 为 `docker.env`。
3. 修改 `MINIO_ROOT_PASSWORD`。
4. Windows 双击 `start.bat`；Linux 执行 `./start.sh`。

启动脚本会在本机没有应用镜像时自动导入 `images/rag-cli-images.tar.gz`。首次导入通常需要几分钟。

默认地址：

- 应用：http://localhost:5173
- MinIO API：http://localhost:9000
- MinIO 管理界面：http://localhost:9001

端口被占用时，修改 `docker.env` 中的 `APP_PORT`、`MINIO_API_PORT` 和 `MINIO_CONSOLE_PORT`。

## 启停与日志

Windows：

```bat
start.bat
stop.bat
docker compose --env-file docker.env -f compose.yaml logs -f
```

双击 `start.bat` 后窗口会保持打开并显示进度。若启动失败，窗口会停留在错误信息处；常见原因是 Docker Desktop 尚未显示 Engine running、部署包没有完整解压，或 `docker.env` 中的端口已被占用。也可以在该目录打开 PowerShell 执行 `start.bat`，方便复制错误信息。

Linux：

```bash
./start.sh
./stop.sh
docker compose --env-file docker.env -f compose.yaml logs -f
```

`stop` 只停止容器，数据会保留。不要执行 `docker compose down -v`，该命令会删除 MinIO 和应用数据卷。

## 数据导入和持久化

`minio-seed/` 的目录结构就是 bucket 中的对象结构。首次启动会创建 `MINIO_BUCKET`，再导入该目录的文件；目标位置存在同路径、同大小对象时会跳过。导入完成后，数据保存在 Docker volume `rag-cli_minio_data` 中。

此交付包包含打包时的现有 MinIO 数据快照。以后新增到源服务器的数据不会自动同步。

备份数据卷：

```bash
docker run --rm -v rag-cli_minio_data:/data -v "$PWD":/backup alpine \
  tar czf /backup/minio-data-backup.tar.gz -C /data .
```

## 运行依赖

Excel 解析使用项目内的本地规则和 MinIO 存储，不依赖大模型、PyTorch、Hugging Face 模型或外部 API Key。目标服务器只需要 Docker Engine 和 Docker Compose。

## 更新

更新包时，先运行停止脚本，再用新包导入镜像并启动。只要 Compose 项目名仍为 `rag-cli`，原有数据卷会继续使用。升级前建议备份 MinIO 数据卷。
