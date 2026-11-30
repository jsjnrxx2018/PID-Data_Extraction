# Docker 部署

本目录提供前端、后端、MinIO 和本地小模型的 Docker Compose 配置。仓库中的 Compose 文件用于从源码构建；离线镜像包和目标服务器配置包是单独生成的发布文件。镜像包只含镜像，不含 MinIO 业务数据。

## 从源码启动

需要 Docker Engine、Docker Compose v2 和 x86_64 主机。首次部署先复制环境模板并修改 MinIO 管理密码：

```bash
cp deploy/docker/docker.env.example deploy/docker/docker.env
# 编辑 deploy/docker/docker.env，设置 MINIO_ROOT_PASSWORD
```

有 NVIDIA GPU 且要启用小模型兜底时，目标机还需要 NVIDIA 驱动和 NVIDIA Container Toolkit，并确保 Docker 可访问 GPU。模型权重已打入模型镜像。运行：

```bash
./deploy/docker/start.sh
```

启动脚本在存在 `compose.model.yaml` 时会一并启动模型服务。前端默认端口为 5173，MinIO API 和控制台默认端口为 9000、9001。服务日志可用下列命令查看：

```bash
docker compose --env-file deploy/docker/docker.env \
  -f deploy/docker/compose.yaml \
  -f deploy/docker/compose.model.yaml logs -f
```

模型容器只在宿主机的 127.0.0.1:18088 监听；后端通过 Compose 网络中的 `model:18088` 访问。`MODEL_GPU_DEVICE` 选择 GPU。无需模型时，仅启动 `compose.yaml`，并确保后端 `MODEL_FALLBACK_ENABLED=false`。

## 部署到另一台 Ubuntu 服务器

离线发布文件位于源服务器项目的 `release/` 目录：

- `rag-cli-images-20261128.tar.gz`：约 3.9 GB，含后端、前端、小模型和 MinIO 四个镜像。
- `rag-cli-ubuntu-deploy-20261130.tar.gz`：Compose 文件、环境模板和启动/停止脚本，端口默认是前端 9002、MinIO API 19000、控制台 19001。

将两个文件放在目标服务器同一个 release 目录，解压配置包并运行其中的 `deploy.sh`。首次运行生成 `docker.env` 后，设置强密码和适合目标机的 `MODEL_GPU_DEVICE`，再运行脚本。Ubuntu 目标机需预先安装 Docker Compose v2、NVIDIA 驱动及 NVIDIA Container Toolkit。校验 NVIDIA 运行时后再启动服务。

MinIO 首次启动会创建空 bucket。镜像和配置包不含源服务器的 MinIO 业务数据；如需保留已有文件，需单独备份、复制并导入。Compose 数据卷会持久保存目标机上传和生成的内容；不要运行 `docker compose down -v`，该命令会删除数据卷。
