# 数据提取助手

上传 Excel → 按本地规则提取 JSON → 汇总 Equipment List

面向非技术人员的完整说明见：[技术说明文档](./docs/技术说明文档.md)。

代码职责、开发依赖和回归检查见：[代码结构与维护](./docs/代码结构与维护.md)。

需要在其他电脑直接部署时，使用 [Docker 部署说明](./deploy/docker/README.md)。规则提取可使用 Docker Compose；若启用本地小模型兜底，还需要 NVIDIA GPU、驱动和 NVIDIA Container Toolkit。

## 小模型兜底部署

**安装项目依赖时不会自动下载模型权重。** `pip install -r requirements.txt` 只安装 Python 依赖。启动脚本从本机 `models/` 目录读取并校验权重，缺少权重时会报错。启用兜底前，请先按下列步骤复制或手动下载模型。

规则解析可以独立运行。只使用规则提取时，在 `.env` 中设置 `MODEL_FALLBACK_ENABLED=false`。

启用兜底后，后端先执行 Excel 解析规则，再让本地模型为缺失的设备清单字段定位原表单元格。通过校验的值会随 JSON 和设备清单 Excel 导出。

1. 源码包包含启动脚本和模型元数据。将服务器上的 `/data/WFD/PID/rag+cli/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf`（约 2.33 GiB）复制到新电脑的 `models/` 目录。也可以从 Hugging Face 仓库 `unsloth/Qwen3-4B-Instruct-2507-GGUF` 下载同一版本，固定提交号和 SHA-256 见 [模型元数据](./models/model_metadata.json)。
2. 在有 NVIDIA GPU 的 Linux 主机准备与启动脚本匹配的 `llama.cpp` b12359 和 CUDA 12.8 运行库。将 `llama-server` 放在 `runtime/llama-cpp/llama-b12359/`，将 CUDA 运行库放在 `runtime/llama-cpp/cudart-llama-b12359-bin-ubuntu-cuda-12.8-x64/`。在项目根目录执行 `python scripts/start_model_fallback.py --gpu 0`，按实际显卡编号调整 `--gpu`。脚本会校验权重并等待模型服务就绪。
3. 在 `.env` 中设置 `MODEL_FALLBACK_ENABLED=true` 和 `MODEL_FALLBACK_URL=http://127.0.0.1:18088`，再启动或重启同一主机上的后端。可访问 `http://127.0.0.1:18088/health` 检查模型服务。

### Docker 中启用小模型兜底

Docker 部署可通过 `deploy/docker/compose.model.yaml` 一并启动 `rag-cli-model` 容器。模型和权重已打入模型镜像，后端在 Compose 网络内访问 `http://model:18088`；宿主机的 `18088` 仅绑定到本机。目标机需先安装 NVIDIA 驱动和 NVIDIA Container Toolkit，并确认 Docker 能访问 GPU。`deploy/docker/docker.env` 中的 `MODEL_GPU_DEVICE` 用于选择 GPU，`MODEL_FALLBACK_ENABLED` 控制后端是否调用模型。

从源码目录启动 GPU 版本：

```bash
docker compose --env-file deploy/docker/docker.env \
  -f deploy/docker/compose.yaml \
  -f deploy/docker/compose.model.yaml up -d --build
```

不使用小模型时，只启动 `compose.yaml`，并将 `MODEL_FALLBACK_ENABLED=false`。本地 Python 部署仍可按前面的步骤单独运行 `scripts/start_model_fallback.py`。

## 前端界面

PID 数据处理工作台提供单文件提取、设备清单汇总、项目文件处理和 ZIP 批量提取四个入口。

下图展示项目文件处理页面，可浏览项目文件、选择扫描目录、查看逐文件处理结果，并下载项目 JSON 和设备清单。

![PID 数据处理工作台 — 项目文件处理界面](docs/images/project-processing.png)

## 首次安装与配置

先安装 Python 3.11、Node.js 20 和 npm。以下命令在项目根目录执行。

Ubuntu 需要安装 Excel 封面转换、PDF 分页和字体依赖：

```bash
sudo apt-get update
sudo apt-get install -y libreoffice-calc poppler-utils fonts-noto-cjk fonts-liberation
```

Windows、macOS 或新电脑部署可使用前文的 Docker 部署说明。

### 1. 安装依赖

在选定的 Python 环境中执行以下命令。安装依赖不会下载模型权重。

```bash
python -m pip install -r requirements.txt
(cd frontend && npm ci)
```

### 2. 配置 `.env`

交付包已带 `.env`。从源码仓库安装且没有 `.env` 时，在项目根目录执行 `cp .env.example .env`。随后编辑项目根目录的 `.env`，直接修改已有配置项，避免同名配置重复。

- **使用本地项目目录**时，设置 `STORAGE_BACKEND=local` 和 `PROJECT_STORAGE_ROOT=project_data`。
- **使用 MinIO 项目仓库**时，设置 `STORAGE_BACKEND=minio`、`MINIO_BUCKET=pid-projects`，并填写目标 MinIO 的 `MINIO_ENDPOINT`、`MINIO_ACCESS_KEY` 和 `MINIO_SECRET_KEY`。`MINIO_ENDPOINT` 填对象存储 API 的 `主机:端口`，例如 `127.0.0.1:9000`。HTTP 使用 `MINIO_SECURE=false`，HTTPS 使用 `MINIO_SECURE=true`。换电脑时先确认原交付包中的 MinIO 地址在新环境仍可访问。

### 3. 选择是否启用模型兜底

**只用规则提取**时，在 `.env` 中设置 `MODEL_FALLBACK_ENABLED=false`，然后直接启动应用。

**要启用模型兜底**时，先将 `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` 放入项目的 `models/` 目录。新电脑可以连接原服务器时，在项目根目录执行以下命令，也可按 [小模型兜底部署](#小模型兜底部署) 手动下载同一版本。

```bash
mkdir -p models
scp 'ubuntu@10.28.31.56:/data/WFD/PID/rag+cli/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf' models/
```

准备 [小模型兜底部署](#小模型兜底部署) 中列出的 llama.cpp 和 CUDA 运行库后，按以下示例启动同机模型服务。`--gpu 0` 按实际显卡编号调整。

```bash
python scripts/start_model_fallback.py --gpu 0
curl --fail http://127.0.0.1:18088/health
```

模型服务健康检查通过后，在 `.env` 中填写以下配置。

```dotenv
MODEL_FALLBACK_ENABLED=true
MODEL_FALLBACK_URL=http://127.0.0.1:18088
MODEL_FALLBACK_MODEL=qwen3-4b-instruct-2507-q4km-a06e946
```

以上地址适用于应用后端和模型服务同机运行。模型部署在另一台主机时，将 `MODEL_FALLBACK_URL` 改为应用后端可以访问的模型服务地址，并使用该服务注册的模型名。

### 4. 启动应用

在终端 1 的项目根目录启动后端。

```bash
python -m uvicorn src.server:app --host 127.0.0.1 --port 8765
```

另开终端 2，从项目根目录启动前端：

```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

打开 **http://localhost:5173**。前台运行的服务可在各自终端按 Ctrl+C 停止。

## 服务器部署

项目目录为 /data/WFD/PID/rag+cli，浏览器访问 **http://10.28.31.56:5173/**。

后端监听 8765，前端监听 5173，前端通过 Vite 将 /api 请求代理到后端。以下后台运行方式适用于这台 Ubuntu 服务器。

### 首次安装

以下命令需要系统已经安装 Conda、Node.js 20 和 npm。Conda 路径按服务器实际安装位置调整。

```bash
cd '/data/WFD/PID/rag+cli'

sudo apt-get update
sudo apt-get install -y libreoffice-calc poppler-utils fonts-noto-cjk fonts-liberation

[ -f .env ] || cp .env.example .env

# 项目 Python 环境已经存在时，直接安装或更新依赖。
if [ ! -x "$PWD/.conda/bin/python" ]; then
  /home/ubuntu/miniconda3/bin/conda create -y -p "$PWD/.conda" python=3.11 pip
fi
.conda/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci && npm run build)
```

启动前，按 [配置 `.env`](#2-配置-env) 设置项目文件存储，并按 [选择是否启用模型兜底](#3-选择是否启用模型兜底) 配置模型。在这台服务器上，可用 `.conda/bin/python` 执行模型启动命令。

### 启动服务

先确认端口是否已有服务：

```bash
ss -ltnp '( sport = :8765 or sport = :5173 )'
```

如有监听进程，先核对其所属项目。重新启动本项目时，先执行下方“停止服务”，再启动。下面的命令分别检查端口占用，端口已占用时跳过启动，并保留原 PID 文件。

直接运行 Python 和 Vite，记录的 $! 对应实际服务进程。日志采用追加方式保存。

```bash
cd '/data/WFD/PID/rag+cli'
mkdir -p logs .deploy uploads outputs

if ss -H -ltn 'sport = :8765' | grep -q .; then
  echo '8765 端口已占用，请先核对或停止对应服务。'
else
  nohup "$PWD/.conda/bin/python" -m uvicorn src.server:app \
    --host 0.0.0.0 --port 8765 \
    >> logs/backend.log 2>&1 < /dev/null &
  echo $! > .deploy/backend.pid
fi

if ss -H -ltn 'sport = :5173' | grep -q .; then
  echo '5173 端口已占用，请先核对或停止对应服务。'
else
  (
    cd frontend || exit 1
    nohup node "$PWD/node_modules/.bin/vite" \
      --host 0.0.0.0 --port 5173 --strictPort \
      >> ../logs/frontend.log 2>&1 < /dev/null &
    echo $! > ../.deploy/frontend.pid
  )
fi
```

后台命令提交后，还需执行下方检查，确认启动成功。

### 验证服务

```bash
curl -fsS http://127.0.0.1:8765/api/health
curl -fsS -o /dev/null -w '前端 HTTP 状态码：%{http_code}\n' http://127.0.0.1:5173/
ss -ltnp '( sport = :8765 or sport = :5173 )'
```

健康检查应返回成功响应，前端 HTTP 状态码应为 200。浏览器访问 **http://10.28.31.56:5173/**。

### 查看日志

```bash
cd '/data/WFD/PID/rag+cli'
tail -n 50 logs/backend.log
tail -n 50 logs/frontend.log

# 同时跟踪两个服务日志，按 Ctrl+C 结束查看。
tail -f logs/backend.log logs/frontend.log
```

### 停止服务

先查看实际进程，再按完整项目路径关闭。路径中的 + 已按正则表达式要求转义。PID 文件用于查看启动记录；停止命令直接匹配实际服务进程，可处理旧 PID 文件与实际进程不一致的情况。

```bash
pgrep -af '^/data/WFD/PID/rag\+cli/\.conda/bin/python -m uvicorn src\.server:app( |$)'
pgrep -af '^node /data/WFD/PID/rag\+cli/frontend/node_modules/(\.bin/vite|vite/bin/vite\.js)( |$)'

# 发送正常退出信号。
pkill -TERM -f '^/data/WFD/PID/rag\+cli/\.conda/bin/python -m uvicorn src\.server:app( |$)'
pkill -TERM -f '^node /data/WFD/PID/rag\+cli/frontend/node_modules/(\.bin/vite|vite/bin/vite\.js)( |$)'

# 检查端口。只显示表头时，表示两个端口均已停止监听。
ss -ltnp '( sport = :8765 or sport = :5173 )'
```

正常退出可能需要几秒。若仍有监听进程，重新查看实际进程和日志。没有匹配进程时，pgrep 或 pkill 返回状态码 1，表示对应服务已停止。

### 当前导航与接口

左侧导航包含单文件提取、Equipment List 汇总、项目级处理和批量导出 JSON。

知识库和历史记录入口已移除。旧版知识库、会话问答及会话下载接口均已删除，不再出现在接口文档中；调用旧路径返回 `404`。

### 测试

```bash
cd '/data/WFD/PID/rag+cli'
.conda/bin/python -m pip install -r requirements-dev.txt
.conda/bin/python -m pytest tests/test_extraction_matches_source.py -q
```

该测试会批量检查 `test_data_cleared/` 下 Excel 源文件与系统提取 JSON 的关键数据是否一致，包括文件信息、位号/PID 配对和旧坐标提取记录。

### Equipment List 自动汇总

将 `test_data_cleared/` 下的 Excel 批量提取为 Equipment List：

```bash
cd '/data/WFD/PID/rag+cli'
.conda/bin/python src/equipment_list_writer.py \
  --source-dir test_data_cleared \
  --template templates/Equipment_List.xls \
  --output outputs/Equipment_List_filled.xlsx
```

说明：

- 空白模板位于 `templates/Equipment_List.xls`，仅保留第 1~3 行表头和格式，从第 4 行开始写入数据。
- 字段映射规则位于 `rules/equipment-list-mapping.json`，每列支持：
  - `sources`：候选 JSON 路径数组，按顺序取第一个有效值。
  - `default`：所有 sources 都取不到值时的默认值，留空字符串表示空白。
  - `required`：仅用于生成报告标记缺失，不会阻止 xlsx 生成。
- 品牌库位于 `rules/公司品牌.json`，补充别名位于 `rules/品牌.txt`。系统会把供应商/厂家/Manufacturer 等字段标准化，标准名优先取 `简称`，其次取 `英文名`，最后取 `中文名`。
- 输出文件位于 `outputs/Equipment_List_filled.xlsx`。
- 同时生成报告 `outputs/Equipment_List_filled.report.json`，包含处理文件数、写入行数、每个源文件写入行数、无位号/PID文件、解析失败文件、每列填充率、每行来源文件、每个字段使用的 JSON 路径。
- 没有值的字段保持空白；脚本不会覆盖模板文件。
- Equipment List 的写入准入条件是同一明细同时存在有效的 `位号` 和 `PID号`；空白、`N/A`、`NA`、`-` 等无效标记不会写入汇总表，并会记录到报告的 `files_without_tag_or_pid`。
- 文件名包含 `--删除` 的 Excel 在解析前直接排除，不进入汇总；报告的 `excluded_files` 记录文件名、路径和排除原因。写入后的序号按最终合格行从 1 连续编号。

Web 页面中选择“Equipment List 汇总”后可一次上传多个 Excel。后端接口：

```bash
curl -F "files=@test_data_cleared/PP24-0372-T-000262_Pressure Control Valve.xls" \
     -F "files=@test_data_cleared/PP24-0372-T-000259_Ball Valve List.xls" \
     http://127.0.0.1:8765/api/equipment-list/export
```

返回示例：

```json
{
  "file_id": "7efb0d9cad10",
  "filename": "Equipment_List_filled.xlsx",
  "download_url": "/api/equipment-list/download/7efb0d9cad10",
  "uploaded_files": 2,
  "source_files": 2,
  "written_rows": 120,
  "report": {
    "summary": {
      "processed_files": 2,
      "source_files": 2,
      "written_rows": 120,
      "files_without_tag_or_pid": 0,
      "failed_files": 0
    }
  }
}
```

### 批量导出 JSON

将多个 Excel 放进一个 zip 后上传，系统会递归查找 `.xls/.xlsx/.xlsm`，每个 Excel 生成一个 `*_extracted.json`，并附带 `batch_report.json`：

```bash
cd '/data/WFD/PID/rag+cli'
curl -F "file=@excel_files.zip" \
  http://127.0.0.1:8765/api/batch-json/export
```

返回示例：

```json
{
  "file_id": "7170d81fa6d4",
  "filename": "batch_json_export.zip",
  "download_url": "/api/batch-json/download/7170d81fa6d4",
  "report": {
    "summary": {
      "total_files": 10,
      "success_count": 10,
      "failed_count": 0
    }
  }
}
```

下载结果：

```bash
curl -L -o batch_json_export.zip \
  http://127.0.0.1:8765/api/batch-json/download/7170d81fa6d4
```

说明：

- 输出 zip 位于 `outputs/batch_json_export_<file_id>.zip`。
- zip 内保留源文件相对目录，JSON 文件名为 `原文件名_extracted.json`。
- `batch_report.json` 记录总文件数、成功数、失败数、每个 JSON 文件路径和错误信息。
- 上传 zip 会做路径安全检查，拒绝 `../evil.xls` 这类 zip slip 路径。

### 设备 JSON 汇总接口

如果外部系统希望直接上传一个或多个 Excel，并拿到一个汇总 JSON 文件，可以调用：

```bash
curl -F "files=@test_data_cleared/PP24-0372-T-000262_Pressure Control Valve.xls" \
     -F "files=@test_data_cleared/PP24-0372-T-000259_Ball Valve List.xls" \
     http://127.0.0.1:8765/api/equipment-json/export
```

返回示例：

```json
{
  "file_id": "8a1c2d3e4f50",
  "filename": "equipment_json_8a1c2d3e4f50.json",
  "download_url": "/api/equipment-json/download/8a1c2d3e4f50",
  "uploaded_files": 2,
  "success_files": 2,
  "failed_files": 0
}
```

下载结果：

```bash
curl -L -o equipment_json_8a1c2d3e4f50.json \
  http://127.0.0.1:8765/api/equipment-json/download/8a1c2d3e4f50
```

说明：

- 输出 JSON 位于 `outputs/equipment_json_<file_id>.json`。
- JSON 中会按文件汇总每个 Excel 的解析结果，并记录成功/失败信息。
- `Content-Type` 使用 `application/json`，内容为 UTF-8 编码。

### 单文件 JSON 接口

单文件页面不再要求输入“提取数据”，也不会为了提取结果调用大模型。上传一个 Excel 后，后端直接调用现有 `extract_excel()` 本地规则解析，并生成与项目级处理一致的 JSON 外层结构：

```bash
curl -F "file=@test_data_cleared/PP24-0372-T-000262_Pressure Control Valve.xls" \
     http://127.0.0.1:8765/api/single-json/export
```

接口只接受一个 `.xls`、`.xlsx` 或 `.xlsm` 文件。输出 JSON 位于 `outputs/equipment_json_<file_id>.json`，返回的 `download_url` 可直接下载。旧版 `/api/upload`、`/api/chat` 和 `/api/download/{sid}` 已删除。

```json
{
  "file_id": "20261004_120000_ab12cd34",
  "filename": "equipment_json_20261004_120000_ab12cd34.json",
  "download_url": "/api/equipment-json/download/20261004_120000_ab12cd34",
  "source_filename": "PP24-0372-T-000262_Pressure Control Valve.xls"
}
```

### 项目级 JSON 接口

如果要给其它系统长期调用，推荐使用项目级接口。调用方只需要传 `project_id`，系统会把原始 Excel、清洗后文件、单文件 JSON、项目汇总 JSON 按项目隔离保存。

单文件提取 JSON、多个 Excel 的 Equipment JSON 汇总现在统一使用项目级 JSON 外层结构：

```json
{
  "project_id": null,
  "file_id": "...",
  "created_at": "...",
  "storage_backend": "local",
  "storage_prefix": "",
  "summary": {},
  "files": [],
  "equipment": [],
  "deduplication": {},
  "raw_extracted": [],
  "equipment_list": null
}
```

上传接口没有项目编号时，`project_id` 为 `null`；项目级接口则填写实际项目编号。缺失字段统一序列化为 JSON `null`，不会因为字段不存在而省略键。`equipment` 中的 `equipment_list_fields` 和 `equipment_list_field_sources` 与 Equipment List 汇总使用同一套映射规则。

项目级上传并生成 JSON：

```bash
curl -F "files=@test_data_cleared/PP24-0372-T-000262_Pressure Control Valve.xls" \
     -F "files=@test_data_cleared/PP24-0372-T-000259_Ball Valve List.xls" \
     http://127.0.0.1:8765/api/projects/test_data_cleared/json/export
```

返回示例：

```json
{
  "project_id": "test_data_cleared",
  "file_id": "9ad834f2c061",
  "filename": "equipment_json_9ad834f2c061.json",
  "download_url": "/api/projects/test_data_cleared/json/download/9ad834f2c061",
  "latest_url": "/api/projects/test_data_cleared/equipment/latest",
  "equipment_list_latest_url": "/api/projects/test_data_cleared/equipment-list/latest",
  "uploaded_files": 2,
  "success_files": 2,
  "failed_files": 0,
  "missing_pid_files": 0,
  "equipment_count": 18,
  "storage_backend": "local",
  "storage_prefix": "test_data_cleared"
}
```

下载某次生成的项目 JSON：

```bash
curl -L -o equipment_json_9ad834f2c061.json \
  http://127.0.0.1:8765/api/projects/test_data_cleared/json/download/9ad834f2c061
```

直接获取项目最新设备报文：

```bash
curl http://127.0.0.1:8765/api/projects/test_data_cleared/equipment/latest
```

直接下载 MinIO 中项目最新 Equipment List 汇总 Excel，不需要传 `file_id`：

```bash
curl -L -o Equipment_List_latest.xlsx \
  http://127.0.0.1:8765/api/projects/test_data_cleared/equipment-list/latest
```

项目级 JSON 主体包含：

- `summary`：总文件数、解析成功数、失败数、缺少 PID 文件数、设备明细数。
- `files`：每个源文件的处理状态，状态包括 `success`、`missing_pid`、`failed`。
- `equipment`：可进入主流程的设备明细，只包含已解析到 `PID号` 的记录。
- `raw_extracted`：已通过位号/PID筛选的每个 Excel 的规范化逐文件结果；失败和缺少 PID 的文件在 `files` 中记录状态和原因。

默认使用本地项目仓库：

```text
project_data/
  test_data_cleared/
    raw/
    cleaned/
    json/
    outputs/
```

接入 MinIO 时，在 `.env` 中配置：

```bash
STORAGE_BACKEND=minio
MINIO_ENDPOINT=127.0.0.1:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
MINIO_BUCKET=pid-projects
MINIO_SECURE=false
```

MinIO 项目目录示例：

```text
test_data_cleared/cleaned/
test_data_cleared/json/
test_data_cleared/outputs/
```

说明：

- 清洗完成标准是能解析出 `PID号`。
- 缺少 `PID号` 的文件会进入 `files[].status = "missing_pid"`，不会写入 `equipment` 主列表，也不会进入 `cleaned/`。
- 解析失败文件会进入 `files[].status = "failed"`，并记录 `error`。
- `cleaned/` 只保存通过 PID 筛选的 Excel 文件。
- `json/` 只保存通过筛选文件的单文件 JSON、项目汇总 JSON和处理状态。
- `outputs/` 只保存由合格 JSON 数据生成的 `Equipment_List_filled_<file_id>.xlsx`，不保存 JSON 报告。
- MinIO 项目扫描会跳过 `List/` 目录及其子目录，因为其中是汇总表，不作为设备明细源文件处理；目录名大小写不敏感。

设备名称提取规则：系统优先查找 Excel 中的 `Document Name` 标签，读取其同一行右侧或同一列下方的第一个有效单元格，并写入 JSON 的 `公共参数.设备名称`/`公共参数.文档名称`。Equipment List 的“EQUIPMENT NAME / 设备名称”列优先使用该值；如果没有 `Document Name`，再依次使用明细设备名称、名称/类型字段、其他公共名称和源文件名作为兜底。

### 生成文件命名规则

每次导出都会生成一个新的 `file_id`，格式为：

```text
YYYYMMDD_HHMMSS_XXXXXXXX
```

其中前两段是服务器本地时间，最后 8 位是随机十六进制后缀。例如：

```text
20260909_185630_a1b2c3d4
```

项目级 MinIO 文件示例：

```text
test_data_cleared/
├── cleaned/20260909_185630_a1b2c3d4/原始文件名.xls
├── json/20260909_185630_a1b2c3d4/原始文件名_extracted.json
├── json/equipment_json_20260909_185630_a1b2c3d4.json
└── outputs/Equipment_List_filled_20260909_185630_a1b2c3d4.xlsx
```

`file_id` 的时间部分用于追溯生成时间，随机后缀用于保证同一秒内的多个任务仍然唯一。系统仍兼容历史 12 位随机 ID 的下载地址。

## 项目结构

```
├── src/
│   ├── server.py                    ← API、处理流程与存储协调
│   ├── config.py                    ← 项目根目录与环境配置
│   ├── api_models.py                ← API 响应模型
│   ├── json_documents.py            ← 提取结果整理与统一 JSON 组装
│   ├── file_utils.py                ← 路径校验、文件筛选与 ZIP 解压
│   ├── project_files.py             ← 项目文件仓库 API 与路径隔离
│   ├── source_deduplication.py      ← 项目文件内容哈希去重
│   ├── valve_parser.py              ← 阀门 JSON / 位号明细识别
│   ├── equipment_list_writer.py     ← 设备清单映射与 Excel 输出
│   ├── equipment_list_cover.py      ← 封面与打印版式
│   └── extract_colored_excel.py     ← 旧坐标规则兼容提取
├── frontend/src/
│   ├── App.tsx                      ← 页面状态与请求调度
│   ├── api/                         ← 接口类型与 HTTP 客户端
│   ├── components/                  ← 导航、面板、文件区等共享组件
│   │   └── project/                 ← 项目文件仓库、目录树与目录选择器
│   ├── workspaces/                  ← 四个业务页面
│   ├── project-files.css            ← 文件仓库与窄屏样式
│   ├── main.tsx                     ← 入口
│   └── index.css                    ← 样式
├── rules/                           ← 字段映射、提取规则、品牌及封面资源
├── templates/                       ← Excel 模板
├── tests/                           ← API、解析与并发回归测试
├── requirements.txt                 ← 运行依赖
├── requirements-dev.txt             ← 测试依赖（包含运行依赖）
└── .env.example
```

## 怎么用

| 你说             | 系统做                                 |
| ---------------- | -------------------------------------- |
| 点 📎 上传 Excel | 文件传到后台                           |
| 选择一个 Excel   | 本地规则提取统一结构 JSON              |
| 选择多个 Excel   | 生成 Equipment List 和汇总 JSON        |
| 选择项目并扫描   | 按项目生成 cleaned、json、outputs 结果 |
| 选择 ZIP         | 递归提取其中的 Excel 并导出 JSON ZIP   |

## 提取结果与 JSON 下载

单文件提取、Equipment List JSON 汇总和项目级处理均使用同一套本地 Excel 解析规则与项目级 JSON 结构。单文件页面只需“上传 Excel → 生成 JSON → 下载 JSON”，不需要输入问题，也不调用大模型 API。

公开 JSON 的固定顶层字段为：`project_id`、`file_id`、`created_at`、`storage_backend`、`storage_prefix`、`summary`、`files`、`equipment`、`deduplication`、`raw_extracted` 和 `equipment_list`。

`equipment_list_fields` 和 `equipment_list_field_sources` 使用 `rules/equipment-list-mapping.json` 的同一套列映射；没有找到的字段仍保留键并写为 JSON `null`。解析器内部的 `文件信息`、`公共参数`、`关联明细`、`兼容坐标提取`、`record_count`、`records` 只作为内部中间结果，不再直接写入公开 JSON 根结构。

## 原理

### 项目文件去重（2026-09-16）

- 项目上传和 MinIO 项目扫描在调用 `extract_excel()` 前按文件内容 SHA-256 去重，仅在当前项目、本次候选文件集合内生效。文件名不同但内容相同只解析一次；同名同大小但内容不同仍分别处理。不使用文件名+大小作为删除依据，也不删除任何原始对象。
- 同一哈希组只保留一个来源：先按项目配置的权威目录优先级选择，再优先保留供应商分类等非 `00 收集的Excel` 目录，最后按路径层级和名称稳定选择，不依赖扫描顺序或修改时间。仅在收集目录存在的独有文件仍保留；两个分类目录中不同内容的文件不会因目录优先级被丢弃。指定 `source_prefix` 时仅在指定范围内选择，不会越界扫描。
- 可在 `.env` 中设置项目相对目录前缀（JSON，按顺序优先）：`PROJECT_AUTHORITATIVE_DIRS={"冗余过滤Data sheet":["02 Filter-Cobetter","05 Steam Trap-TLV"]}`。默认无需配置，已优先分类目录。配置更改后重启后端。
- 返回报告和项目 JSON 的 `summary` 增加 `unique_files`、`duplicate_count`、`hash_failed_count`。`total_files` 仍表示原始候选数；`total_files = success_count + missing_pid_count + failed_count + duplicate_count`。哈希读取失败计入失败，不使用弱条件兜底去重。
- `files[]` 中重复项为 `status=duplicate`，含 `duplicate_of`、`sha256`、`size_bytes`；`deduplication` 记录算法、目录优先级和重复清单。重复项不进入 `cleaned/`、逐文件 JSON、设备明细或 Equipment List，页面显示“重复跳过”和保留路径。
- 逐文件 JSON 现在按 `json/{file_id}/{源文件相对目录}/{原文件名}_extracted.json` 归档，避免不同内容的同名文件相互覆盖。上传同名文件的后续副本使用 `__uploads__/{序号}/` 子目录；旧批次路径不迁移，旧结果不自动覆盖，重新运行后生成去重后的新批次。现有普通 Equipment List、普通批量 JSON 入口不在本次项目级去重范围内。
- 测试：`python -m pytest tests/test_source_deduplication.py tests/test_project_json_api.py -q`。

### 明细表头识别规则（2026-09-10）

- 2026-09-16 字段校验：单位证据优先级为数值自带单位、同字段同设备行的独立单位格、该字段完整表头中的单位（含合并表头）。公共参数支持标签内单位以及数值前后紧邻的独立单位格。纯数字也会结合这些单位判断，而不是只看数值大小；若单位证据表明压力、温度成对颠倒则交换并保留单位，无单位证据时不猜测。单边或混合单位冲突字段置空待人工确认。不会借用其他字段或其他设备行的单位。
- JSON 的 `公共参数.字段依据`、`关联明细[].字段依据` 记录参与校验的表头、原值位置和单位来源；`公共参数.字段校验` 保留原值、处理后值、原因及校验证据，Equipment List report 的 `rows[].validation_issues` 同步保留记录。原 Excel 不修改，明细冲突不会被公共值静默覆盖。测试：`python -m pytest tests/test_design_unit_context.py tests/test_extraction_validation.py -q`。
- 设备明细表头不能作为公共设备名称；`Document Name` 仍只读下方有效值。有效公共名称优先，缺失时使用明细名称；没有明细名称时尝试数据表标题、规范文件名。文件编号拒绝 `Approved by` 等标签，优先已有有效编号，否则从 `PP26-0086-T-000004_...` 形式的文件名提取编号。上传的随机前缀不会进入文件名兜底。旧文件不会自动更新，需重新解析导出；显式压力单位仍保留原单位，不自动换算为 MPa。
- 单行过滤器清单：`Phase. 媒介` → F 列；`MOC 材质` → E 列；介质粘度/介质密度 → G/H 列，不能因为含有“介质”二字而覆盖 F 列。`CONNECTION STYLE`、`CONNECTION SIZE` → J/L 列；滤壳尺寸、滤孔尺寸不是连接尺寸。操作压力/温度 → M/N 列。`Name 名称` 保留在 JSON，并在公共设备名称/文档名称缺失时填 C 列，保留原 Document Name 优先规则。
- `append_sources` 是可配置的附加来源列表：在 `sources` 选取的主值后逐项追加 `字段名: 值`，忽略空值、保留 0。T 列追加滤壳/滤芯物料编码，U 列在原备注后追加抛光、滤芯数量、滤壳尺寸、滤孔尺寸；没有专用输出列的属性仍保留在 JSON。report 的 `field_sources` 以分号记录所有使用的 JSON 路径。没有独立连接标准时 K 列留空，不擅自拆分 `ASME BPE-TC`。
- Sheet 优先级：`清单`、`List中英文`，其次其他清单/List 类 Sheet；没有可解析明细时回退到其他 Sheet。不会仅凭 Sheet 名判断文件合格。
- 从同一表头行识别设备位号与 PID 列，表头不必位于第 1 行。当前明细需要同一行同时有非空、非 N/A 的位号与 PID；这不等同于验证 PID 编号的业务真实性。
- 支持单行表头、Equipment List 分组表头，以及 Parameter List 参数表的多级父级/子级/Value-Unit 结构。表头起始行不固定：例如第 4、5 行出现父级和子级标题时，系统先定位同一行的位号/PID号，再根据实际合并范围和连续的表头标签向下识别至数据行；不以“最多三层”或固定行号作为判断条件。读取 `.xls/.xlsx/.xlsm` 时使用实际合并范围，不把普通空白列视为合并列。
- 连接组的 STYLE/形式、STANDARD/标准、SIZE/尺寸映射到输出 J/K/L；参数表安装位置组内明确标记的 Size、Standard、Material 分别映射到尺寸、标准、材质。
- 参数表的 `Location(Equipment or Pipe)` → `Size/尺寸`、`Standard/标准`、`Material/材质` 分别写入 JSON 的 `关联明细[].字段.尺寸`、`关联明细[].字段.标准`、`关联明细[].字段.材质`，再填入汇总表 L、K、E 列。材质不是连接形式，不能按源表三个相邻列直接套入目标 J/K/L；未找到连接形式时 J 列留空。
- Operation/OP./操作条件/操作工况或 Upstream/入口父级下的 Pressure、Temp 映射到 M/N；Design/DES./设计条件下的 Pressure、Temp 映射到 O/P。Downstream/出口、Backpressure/背压、压差等字段会保留在逐文件 JSON 中，但不会误填为入口操作压力/温度。输入表缺少设计条件时不顺移后续列；O/P 仅允许已有公共设计参数兜底，否则留空。
- 供货信息下厂家与型号映射到 Q/R，MODEL COND./模型状态不作为型号。Viscosity Consistency/Behavior Index（K/n）不作为粘度。
- Value 与 Unit 按相同父级字段配对。存在独立单位列时以 `数值 单位` 保留，例如 `3 bar(g)`；当前不做单位换算，不能将该值当作 3 MPa。只有单位、没有数值时不会用单位填充目标字段。
- 缺失字段留空；保留现有公共参数兜底规则，不从相邻设备行借值。数据表/图纸文件号表头中的换行会归一化，优先使用设备明细中的文件号。
- 项目级流程通过 PID 明细筛选后才保存 cleaned 和逐文件 JSON，汇总使用同一份解析数据与映射。普通 Equipment List 入口仍保留历史 DATASHEET 兜底，未在此次改动中统一成项目级筛选；两者不能宣称资格判断完全相同。
- 回归测试：`python -m pytest tests/test_header_variants.py tests/test_multiline_detail_headers.py tests/test_document_name_extraction.py -q`。参数表的合并范围用生成的测试工作簿验证；用户粘贴的 Markdown 不保留合并范围，仍需对应原文件验收。
- **Excel 提取**：按标签识别通用阀门字段；`Tag No./位号` 与 `PID No./PID号` 在同表同行直接配对，完全使用本地规则。
- **结果汇总**：单文件、批量 JSON、Equipment List 和项目级处理复用同一套字段映射与校验逻辑。

## 项目文件管理（2026-09-22）

“项目级处理”页面新增“项目文件仓库”，直接使用后端已有的 `STORAGE_BACKEND`、`MINIO_BUCKET` 和 MinIO 连接配置，不向浏览器暴露 MinIO 密钥。无需再去 MinIO 控制台完成日常文件操作。

打开“项目级处理”时，项目文件仓库默认显示 `pid-projects` 根目录的全部项目；点击项目后进入该项目根目录。这样可以先选择项目，再选择扫描目录。

### 页面布局与操作顺序

项目级页面按实际操作顺序组织为“扫描配置 → 项目文件仓库 → 生成结果”：

1. 在顶部“扫描配置”填写项目编号。`MinIO 路径`可留空，留空时扫描项目根目录。
2. 在“项目文件仓库”浏览项目或目录；点击“以此目录扫描”后，页面会把当前项目内相对路径填入扫描配置，并在“当前扫描范围”中显示最终范围。
3. 点击“生成项目 JSON”。生成期间文件管理操作会暂时禁用，避免扫描时同时修改源文件。
4. 生成成功后才显示结果区，包括处理文件数、重复跳过数、成功 JSON 数、缺位号/PID 数、写入行数、输出文件和逐文件结果。详细报告默认折叠，可按需展开。
5. “重置路径”只清除扫描路径和当前生成结果，保留项目编号，便于回到同一项目根目录继续操作。

页面不再单独保留空的结果表，也不使用额外的左侧步骤栏；步骤状态、输入、当前范围和主按钮集中在同一配置卡片中。桌面端内容限制最大宽度并固定页面标题；宽度低于 900px 时全局左侧导航切换为顶部横向导航，低于 640px 时使用紧凑字段与文件仓库布局。窄屏文件表隐藏大小和修改时间列，下载、重命名、替换、删除操作仍保留。

- 项目根目录上方是 MinIO 的 `pid-projects` 仓库根目录：在项目根目录点击“返回 pid-projects”，可看到 `工艺`、`test_data_cleared` 等全部项目；点击“进入项目”即可切换项目。
- 输入项目编号后自动列出项目根目录，点击文件夹进入；支持面包屑、上一级、刷新、当前目录名称搜索和分页。
- 上传多个文件至当前目录，每次最多 50 个、单文件最多 100 MB。支持原始 Excel、PDF 等文件；只有原有清洗规则认可的 Excel 才会参与扫描。
- 同名上传不覆盖，返回逐文件成功/失败结果；选择“替换”并确认后才覆盖原文件，扩展名必须一致。
- 支持下载、文件重命名、新建文件夹、单文件删除。删除前显示项目及完整相对路径并二次确认；不提供整项目或目录递归删除。
- “以此目录扫描”填入项目内相对路径，然后仍使用原有“生成项目 JSON”按钮。根目录对应空 `source_prefix`，不要重复添加项目编号。
- 删除/替换原始文件不会联动删除、重建或修改历史 `cleaned/`、`json/`、`outputs/` 结果，需重新生成新批次。文件夹管理不改变原有 PID 筛选、List 目录排除、哈希去重和字段映射规则。

接口前缀：`/api/projects/{project_id}/files`，所有 `path`、`prefix` 都相对于当前项目，不能指定其他 bucket 或使用 `..`、绝对路径、符号链接越界。

| 方法及路径                    | 参数                                                                | 用途                                                                                   |
| ----------------------------- | ------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| `GET /files`                | `prefix`、`search`、`cursor`、`limit`（默认 100，最大 200） | 列表，返回 `items`、`next_cursor`、`storage_backend`                             |
| `POST /files`               | 查询 `prefix`；multipart `files`                                | 批量上传，返回 `uploaded`、`failed`、`results`；部分失败也返回 200，必须检查结果 |
| `POST /files/folders`       | JSON `{"path":"Data Sheet/阀门"}`                                 | 创建文件夹                                                                             |
| `GET /files/download`       | `path`                                                            | 流式附件下载；不存在返回 404                                                           |
| `PUT /files`                | 查询 `path`、`etag`；multipart `file`                         | 替换原文件                                                                             |
| `PATCH /files`              | JSON `path`、`new_name`、`etag`                               | 同目录重命名，不能改变扩展名或覆盖已存在文件                                           |
| `DELETE /files`             | `path`、`etag`                                                  | 删除单文件                                                                             |
| `GET /api/storage/projects` | 无                                                                  | 列出 `pid-projects` 根目录下的项目目录                                               |

`etag` 从文件列表取得。替换、重命名、删除时版本不一致返回 409，刷新后重新确认。所有操作仅在当前项目名前缀内执行。本地存储模式同样支持这些文件管理接口；自动扫描仍依赖 MinIO。

```bash
# 查询项目文件（中文项目名由调用端进行 URL 编码）
curl 'http://127.0.0.1:8765/api/projects/test_data_cleared/files'
# 上传到指定目录，文件名冲突时不会自动覆盖
curl -X POST 'http://127.0.0.1:8765/api/projects/test_data_cleared/files?prefix=Data%20Sheet' \
  -F 'files=@valve.xls'
# 自动化测试
.conda/bin/python -m pytest tests/test_project_files_api.py tests/test_project_json_api.py -q
cd frontend
npm run build
```

安全边界：当前系统尚无用户登录和项目权限模型，`project_id` 是存储边界，不是访问授权。此功能仅适合可信内网；对外开放前应在网关加登录认证、权限控制及请求体大小限制。ETag 校验和进程内写锁减少覆盖冲突，但不是跨进程/MinIO 控制台并发事务锁；管理同一文件时应避免其他客户端同时写入。重要文件建议开启 MinIO 版本管理或备份，本次未变更 bucket 版本策略。

## 分享给他人

发送整个项目目录即可。`.env` 仅保存部署和 MinIO 配置，仍建议按接收方环境单独配置。`uploads/`、`frontend/node_modules/` 都会在运行时自动生成。

本项目已固定使用国内镜像：Python 通过清华 PyPI，npm 通过 npmmirror。macOS 用户可双击 `启动.command`；首次启动会自动安装依赖并打开网页。

# Excel 关键词搜索

项目根目录提供独立的 `excel_search.py`，用于递归搜索本地项目目录中的 `.xls`、`.xlsx`、`.xlsm` 文件。关键词文件每行填写一个编号或关键词：

```bash
.conda/bin/python excel_search.py \
  "/data/WFD/PID/rag+cli/data/冗余过滤Data sheet" \
  "/data/WFD/PID/rag+cli/keywords.txt"
```

输出包含命中的 Excel 文件、Sheet 名称、单元格位置、单元格内容，以及未找到的关键词汇总。该脚本只扫描服务器本地目录，不直接扫描 MinIO 对象；MinIO 文件需先下载到本地目录。
