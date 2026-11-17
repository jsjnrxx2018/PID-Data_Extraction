# PID 数据处理工作台接口文档

| 项目 | 内容 |
|---|---|
| 文档版本 | 1.0 |
| 核对日期 | 2026-11-14 |
| 服务声明版本 | 0.1.0 |
| OpenAPI 版本 | 3.1.0 |
| 后端地址 | http://10.28.31.56:8765 |
| 在线调试 | http://10.28.31.56:8765/docs |
| 覆盖范围 | 28 个操作，含解析、导出、文件仓库和健康检查 |

## 1. 文档依据

按 OpenAPI 的路径、方法、参数、请求体、响应及复用模型组织文档，HTTP 方法和状态码语义参照 RFC 9110。本文记录当前实现，未改动服务行为。[OpenAPI 3.1.0](https://spec.openapis.org/oas/v3.1.0)、[RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html)

已核对在线 OpenAPI 与服务器源码，并只读请求健康检查、项目列表。上传、导出、替换和删除示例为说明用途，未通过这些示例修改线上数据。部分动态响应没有完整 OpenAPI 模型，本文根据源码补充。

## 2. 公共约定

- JSON 使用 UTF-8，JSON 请求体为 application/json，上传为 multipart/form-data。
- 上传多文件时重复提交 files；文件夹路径逐个提交 paths，与文件顺序对应。客户端自动设置 boundary。
- 当前应用未配置 HTTP Token、API Key 或登录鉴权。MinIO 凭据由服务端配置，调用者无需传入。
- URL 中中文路径段和查询值需编码。响应中的下载地址为相对 URL，与后端地址拼接。
- 文件仓库路径使用相对路径和 / 分隔，禁止前导 /、反斜杠、冒号、空路径段、.、.. 和尾部 /。根目录查询的 prefix 可为空。
- 文件仓库项目名最多 80 字符且不得含 /。etag 作为查询或 JSON 参数原样回传，当前实现未使用 If-Match 请求头。
- 生成接口同步返回。按文件规模配置超时；未提供统一超时及幂等键，重试可能产生新的导出结果。
- 新建、生成和删除成功均返回 HTTP 200。批量业务仍需检查 failed、results、report，200 可能包含逐项失败。
- 文件下载响应含 Content-Disposition。普通项目文件返回 application/octet-stream；JSON 为 application/json；Excel 为 application/vnd.openxmlformats-officedocument.spreadsheetml.sheet；ZIP 为 application/zip。
- 最新项目 JSON 直接返回正文，含 Cache-Control: no-cache。固定结果应使用 file_id 对应的下载地址。

### 2.1 限制

| 场景 | 限制 |
|---|---|
| 解析 Excel 上传 | .xls、.xlsx、.xlsm，单个不超过 50 MiB |
| ZIP 上传 | .zip，压缩包不超过 200 MiB |
| 文件仓库上传 | 每批 1～50 个，单个不超过 100 MiB |
| 文件替换 | 单个不超过 100 MiB，扩展名一致 |
| 列表分页 | limit 默认 100，范围 1～200 |

MiB 为 1024×1024 字节。仓库上传大小与后续解析大小限制分别适用。ZIP 解压进行路径安全检查，未见统一解压后总容量限制声明。

### 2.2 错误响应

| 状态码 | 当前实现的含义 |
|---|---|
| 200 | 请求完成，批量业务需检查逐项结果 |
| 400 | 路径、格式、大小或业务校验失败；部分导出异常也返回 400 |
| 404 | 文件、目录或结果不存在 |
| 409 | 同名资源冲突或 etag 已过期 |
| 413 | 文件仓库单文件超限，批量上传可能出现在 results 中 |
| 422 | FastAPI / Pydantic 参数校验失败 |
| 503 | 文件仓库不可用 |
| 500 | 未捕获异常，响应体不保证遵循业务错误格式 |

业务错误通常为 {"detail":"文件不存在"}。detail 也可为对象，例如全部 ZIP 解析失败时含 message 和 report。422 的 detail 为数组，各项可含 loc、msg、type、input、ctx。错误消息含中英文，客户端应按结构和状态码处理。

## 3. 接口总览

| 编号 | 方法 | 路径 | 用途 |
|---|---|---|---|
| API-01 | GET | /api/health | 健康检查 |
| API-02 | POST | /api/batch-json/export | ZIP 批量生成逐文件 JSON |
| API-03 | GET | /api/batch-json/download/{file_id} | 下载 JSON 压缩包 |
| API-04 | POST | /api/equipment-json/export | 多文件汇总 JSON |
| API-05 | GET | /api/equipment-json/download/{file_id} | 下载设备 JSON |
| API-06 | POST | /api/batch-json/export-summary | ZIP 生成单个汇总 JSON |
| API-07 | GET | /api/batch-json/summary/download/{file_id} | 下载 ZIP 汇总 JSON |
| API-08 | POST | /api/single-json/export | 单文件提取 |
| API-09 | POST | /api/projects/{project_id}/json/export | 上传文件并处理项目 |
| API-10 | POST | /api/projects/{project_id}/json/export-from-storage | 扫描项目文件仓库并处理 |
| API-11 | GET | /api/projects/{project_id}/equipment-list/download/{file_id} | 下载项目设备清单 |
| API-12 | GET | /api/projects/{project_id}/equipment-list/latest | 下载最新项目设备清单 |
| API-13 | GET | /api/projects/{project_id}/json/download/{file_id} | 下载项目 JSON |
| API-14 | GET | /api/projects/{project_id}/equipment/latest | 读取最新项目 JSON |
| API-15 | POST | /api/equipment-list/export | 生成汇总 Excel 和 JSON |
| API-16 | GET | /api/equipment-list/download/{file_id} | 下载汇总 Excel |
| API-17 | POST | /api/storage/folders/upload | 向根目录上传文件夹 |
| API-18 | GET | /api/storage/projects | 获取项目列表 |
| API-19 | POST | /api/storage/projects | 新建项目 |
| API-20 | DELETE | /api/storage/projects/{project_id} | 删除项目 |
| API-21 | GET | /api/projects/{project_id}/files | 列出或搜索文件 |
| API-22 | POST | /api/projects/{project_id}/files | 上传项目文件 |
| API-23 | PUT | /api/projects/{project_id}/files | 替换文件 |
| API-24 | PATCH | /api/projects/{project_id}/files | 重命名文件 |
| API-25 | DELETE | /api/projects/{project_id}/files | 删除文件 |
| API-26 | POST | /api/projects/{project_id}/files/folders | 新建子目录 |
| API-27 | DELETE | /api/projects/{project_id}/files/folders | 删除子目录 |
| API-28 | GET | /api/projects/{project_id}/files/download | 下载项目文件 |

## 4. 接口详细说明

### API-01 健康检查

GET /api/health

operationId 为 health_check_api_health_get。


请求体为空。

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "status": "ok"
}
```

**错误响应** 参见通用错误约定。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/health"
```

### API-02 ZIP 批量生成逐文件 JSON

POST /api/batch-json/export

operationId 为 export_batch_json_api_batch_json_export_post。
ZIP 最多 200 MiB，输出逐文件 JSON ZIP。全部解析失败返回 400，detail 可含报告。

**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file | string / null | 否 | — | 单个上传文件 |

**成功响应** HTTP 200，application/json，模型 BatchJsonExportResp，完整字段见第 5 节。

**错误响应** 400 请上传 ZIP 文件；400 仅支持 .zip 文件；400 文件超过200MB；400 业务校验或处理失败。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/batch-json/export" -F "file=@example.zip"
```

### API-03 下载 JSON 压缩包

GET /api/batch-json/download/{file_id}

operationId 为 download_batch_json_api_batch_json_download__file_id__get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file_id | string | 是 | — | 生成接口返回的结果标识 |

请求体为空。

**成功响应** HTTP 200，正文为文件内容，类型和文件名约定见第 2 节。

**错误响应** 404 文件不存在。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/batch-json/download/20261114_080000_demo" --output result.zip
```

### API-04 多文件汇总 JSON

POST /api/equipment-json/export

operationId 为 export_equipment_json_api_equipment_json_export_post。


**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| files | array<string> / null | 否 | — | 多个文件，重复提交 files 表单项 |

**成功响应** HTTP 200，application/json，模型 EquipmentJsonExportResp，完整字段见第 5 节。

**错误响应** 400 请上传至少一个 Excel 文件；400 没有成功解析任何 Excel 文件；400 文件名为空；400 业务校验或处理失败；400 文件超过50MB。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/equipment-json/export" -F "files=@example.xls"
```

### API-05 下载设备 JSON

GET /api/equipment-json/download/{file_id}

operationId 为 download_equipment_json_api_equipment_json_download__file_id__get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file_id | string | 是 | — | 生成接口返回的结果标识 |

请求体为空。

**成功响应** HTTP 200，正文为文件内容，类型和文件名约定见第 2 节。

**错误响应** 404 文件不存在。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/equipment-json/download/20261114_080000_demo" --output result.json
```

### API-06 ZIP 生成单个汇总 JSON

POST /api/batch-json/export-summary

operationId 为 export_batch_json_summary_api_batch_json_export_summary_post。
ZIP 最多 200 MiB，输出单个汇总 JSON。全部解析失败返回 400，detail 可含报告。

**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file | string / null | 否 | — | 单个上传文件 |

**成功响应** HTTP 200，application/json，模型 BatchJsonExportResp，完整字段见第 5 节。

**错误响应** 400 Upload a ZIP file；400 Only .zip files are supported；400 ZIP file exceeds 200 MB；400 业务校验或处理失败。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/batch-json/export-summary" -F "file=@example.zip"
```

### API-07 下载 ZIP 汇总 JSON

GET /api/batch-json/summary/download/{file_id}

operationId 为 download_batch_json_summary_api_batch_json_summary_download__file_id__get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file_id | string | 是 | — | 生成接口返回的结果标识 |

请求体为空。

**成功响应** HTTP 200，正文为文件内容，类型和文件名约定见第 2 节。

**错误响应** 404 File not found。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/batch-json/summary/download/20261114_080000_demo" --output result.json
```

### API-08 单文件提取

POST /api/single-json/export

operationId 为 export_single_json_api_single_json_export_post。


**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file | string | 是 | — | 单个上传文件 |

**成功响应** HTTP 200，application/json，模型 SingleJsonExportResp，完整字段见第 5 节。

**错误响应** 400 文件名为空；400 仅支持 .xls、.xlsx、.xlsm 文件；400 文件超过50MB；400 文件名不安全；400 业务校验或处理失败。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/single-json/export" -F "file=@example.xls"
```

### API-09 上传文件并处理项目

POST /api/projects/{project_id}/json/export

operationId 为 export_project_json_api_projects__project_id__json_export_post。
上传 Excel 后清洗并汇总；可用时生成设备清单，设备清单链接可能为 null。

**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| files | array<string> / null | 否 | — | 多个文件，重复提交 files 表单项 |

**成功响应** HTTP 200，application/json，模型 ProjectJsonExportResp，完整字段见第 5 节。

**错误响应** 400 请上传至少一个 Excel 文件；400 业务校验或处理失败；400 文件名为空；400 文件超过50MB。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/projects/demo/json/export" -F "files=@example.xls"
```

### API-10 扫描项目文件仓库并处理

POST /api/projects/{project_id}/json/export-from-storage

operationId 为 export_project_json_from_storage_api_projects__project_id__json_export_from_storage_post。
扫描文件仓库，source_prefix 为查询参数，无需上传文件。未提供或传空时从项目根目录递归扫描。当前仅支持 MinIO 存储模式，local 模式调用会返回 400。返回统计及下载链接。

**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**查询参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| source_prefix | string / null | 否 | — | 项目内扫描目录；建议显式指定 |

请求体为空。

**成功响应** HTTP 200，application/json，模型 ProjectJsonExportResp，完整字段见第 5 节。

**错误响应** 400 业务校验或处理失败。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/projects/demo/json/export-from-storage?source_prefix=source"
```

### API-11 下载项目设备清单

GET /api/projects/{project_id}/equipment-list/download/{file_id}

operationId 为 download_project_equipment_list_api_projects__project_id__equipment_list_download__file_id__get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |
| file_id | string | 是 | — | 生成接口返回的结果标识 |

请求体为空。

**成功响应** HTTP 200，正文为文件内容，类型和文件名约定见第 2 节。

**错误响应** 404 文件不存在；404 业务校验或处理失败。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/projects/demo/equipment-list/download/20261114_080000_demo" --output result.xlsx
```

### API-12 下载最新项目设备清单

GET /api/projects/{project_id}/equipment-list/latest

operationId 为 download_latest_project_equipment_list_api_projects__project_id__equipment_list_latest_get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

请求体为空。

**成功响应** HTTP 200，正文为文件内容，类型和文件名约定见第 2 节。

**错误响应** 404 项目暂无可用 Equipment List 汇总。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/projects/demo/equipment-list/latest" --output result.xlsx
```

### API-13 下载项目 JSON

GET /api/projects/{project_id}/json/download/{file_id}

operationId 为 download_project_json_api_projects__project_id__json_download__file_id__get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |
| file_id | string | 是 | — | 生成接口返回的结果标识 |

请求体为空。

**成功响应** HTTP 200，正文为文件内容，类型和文件名约定见第 2 节。

**错误响应** 404 文件不存在；404 业务校验或处理失败。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/projects/demo/json/download/20261114_080000_demo" --output result.json
```

### API-14 读取最新项目 JSON

GET /api/projects/{project_id}/equipment/latest

operationId 为 latest_project_equipment_api_projects__project_id__equipment_latest_get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

请求体为空。

**成功响应** HTTP 200，统一 JSON 文档正文，结构见第 6 节。

**错误响应** 404 业务校验或处理失败；404 项目暂无可用 JSON 结果。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/projects/demo/equipment/latest"
```

### API-15 生成汇总 Excel 和 JSON

POST /api/equipment-list/export

operationId 为 export_equipment_list_api_equipment_list_export_post。
只写入有效位号和 PID 对应的设备记录，未找到可写行返回 400。一次生成汇总 Excel 和 JSON。

**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| files | array<string> / null | 否 | — | 多个文件，重复提交 files 表单项 |

**成功响应** HTTP 200，application/json，模型 EquipmentListExportResp，完整字段见第 5 节。

**错误响应** 400 请上传至少一个 Excel 文件；400 No Equipment List rows found. Please upload valve datasheets containing Tag No. and PID No.；400 文件名为空；400 业务校验或处理失败；400 文件超过50MB。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/equipment-list/export" -F "files=@example.xls"
```

### API-16 下载汇总 Excel

GET /api/equipment-list/download/{file_id}

operationId 为 download_equipment_list_api_equipment_list_download__file_id__get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file_id | string | 是 | — | 生成接口返回的结果标识 |

请求体为空。

**成功响应** HTTP 200，正文为文件内容，类型和文件名约定见第 2 节。

**错误响应** 404 文件不存在。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/equipment-list/download/20261114_080000_demo" --output result.xlsx
```

### API-17 向根目录上传文件夹

POST /api/storage/folders/upload

operationId 为 upload_folder_api_storage_folders_upload_post。
paths 必填，每项如 demo/sub/file.xls，第一段决定项目名称。每批最多 50 个文件，大目录分批上传；部分失败时只重试失败项。

**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| files | array<string> / null | 否 | — | 多个文件，重复提交 files 表单项 |
| paths | array<string> / null | 否 | — | 与 files 一一对应的相对路径，顺序一致 |

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "results": [
    {
      "name": "demo/source/example.xls",
      "path": "source/example.xls",
      "project_id": "demo",
      "success": true
    }
  ],
  "uploaded": 1,
  "failed": 0
}
```

**错误响应** 400 Folder relative paths are required；400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/storage/folders/upload" -F "files=@example.xls" -F "paths=demo/source/example.xls"
```

### API-18 获取项目列表

GET /api/storage/projects

operationId 为 list_projects_api_storage_projects_get。


请求体为空。

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "items": [
    {
      "path": "demo",
      "name": "demo",
      "is_dir": true,
      "size": 0,
      "etag": null,
      "modified": null
    }
  ],
  "bucket": "pid-projects",
  "storage_backend": "minio"
}
```

**错误响应** 400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/storage/projects"
```

### API-19 新建项目

POST /api/storage/projects

operationId 为 create_project_api_storage_projects_post。
JSON path 为根目录项目名；已存在返回 409。

**请求体** application/json

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "project_id": "demo"
}
```

**错误响应** 409 Project folder already exists；400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/storage/projects" -H "Content-Type: application/json" --data '{"path": "demo"}'
```

### API-20 删除项目

DELETE /api/storage/projects/{project_id}

operationId 为 delete_project_api_storage_projects__project_id__delete。
递归删除项目。JSON 请求体 path 字段仍必填但当前未使用，建议传空字符串；confirmation 等于 project_id。

**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**请求体** application/json

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |
| confirmation | string | 是 | — | 删除子目录时为末级目录名，删除项目时为 project_id |

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "deleted": "demo",
  "deleted_files": 2
}
```

**错误响应** 400 Project name confirmation does not match；400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X DELETE "http://10.28.31.56:8765/api/storage/projects/demo" -H "Content-Type: application/json" --data '{"path": "", "confirmation": "demo"}'
```

### API-21 列出或搜索文件

GET /api/projects/{project_id}/files

operationId 为 list_files_api_projects__project_id__files_get。
search 非空时递归按文件名搜索。next_cursor 为 null 表示没有下一页。

**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**查询参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| prefix | string | 否 | default="" | 项目内目录，空表示根目录 |
| search | string | 否 | default="" | 文件名包含查询，忽略大小写，非空时递归查找 |
| cursor | string | 否 | default="" | 上次响应的 next_cursor |
| limit | integer | 否 | default=100，minimum=1，maximum=200 | 分页大小，默认 100，范围 1～200 |

请求体为空。

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "items": [
    {
      "path": "source/example.xls",
      "name": "example.xls",
      "is_dir": false,
      "size": 1024,
      "etag": "example-version",
      "modified": "2026-11-14T00:00:00+00:00"
    }
  ],
  "next_cursor": null,
  "prefix": "source",
  "project_id": "demo",
  "storage_backend": "minio"
}
```

**错误响应** 400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/projects/demo/files?prefix=source"
```

### API-22 上传项目文件

POST /api/projects/{project_id}/files

operationId 为 upload_files_api_projects__project_id__files_post。
paths 可选。每批最多 50 个文件，逐项提交；HTTP 200 可能含失败项，已成功文件不回滚。

**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**查询参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| prefix | string | 否 | default="" | 项目内目录，空表示根目录 |

**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| files | array<string> / null | 否 | — | 多个文件，重复提交 files 表单项 |
| paths | array<string> / null | 否 | — | 与 files 一一对应的相对路径，顺序一致 |

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "results": [
    {
      "name": "example.xls",
      "path": "source/example.xls",
      "project_id": "demo",
      "success": true
    }
  ],
  "uploaded": 1,
  "failed": 0
}
```

**错误响应** 400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/projects/demo/files?prefix=source" -F "files=@example.xls" -F "paths=example.xls"
```

### API-23 替换文件

PUT /api/projects/{project_id}/files

operationId 为 replace_file_api_projects__project_id__files_put。
携带 path 和 etag 查询参数以及 file 文件表单，扩展名必须一致。

**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**查询参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |
| etag | string | 是 | — | 文件列表返回的版本标识，原样回传 |

**请求体** multipart/form-data

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file | string | 是 | — | 单个上传文件 |

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "path": "source/example.xls",
  "name": "example.xls",
  "is_dir": false,
  "size": 1024,
  "etag": "example-version",
  "modified": "2026-11-14T00:00:00+00:00"
}
```

**错误响应** 400 替换文件的扩展名必须一致；400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X PUT "http://10.28.31.56:8765/api/projects/demo/files?path=source%2Fexample.xls&etag=example-version" -F "file=@example.xls"
```

### API-24 重命名文件

PATCH /api/projects/{project_id}/files

operationId 为 rename_file_api_projects__project_id__files_patch。
JSON 请求体包含 path、new_name、etag，只能变更文件名。

**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**请求体** application/json

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |
| new_name | string | 是 | — | 新文件名，保留目录和扩展名 |
| etag | string | 是 | — | 文件列表返回的版本标识，原样回传 |

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "path": "source/renamed.xls"
}
```

**错误响应** 400 只能修改文件名，不能修改目录或扩展名；400 新旧文件名相同；400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X PATCH "http://10.28.31.56:8765/api/projects/demo/files" -H "Content-Type: application/json" --data '{"path": "source/example.xls", "new_name": "renamed.xls", "etag": "example-version"}'
```

### API-25 删除文件

DELETE /api/projects/{project_id}/files

operationId 为 delete_file_api_projects__project_id__files_delete。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**查询参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |
| etag | string | 是 | — | 文件列表返回的版本标识，原样回传 |

请求体为空。

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "deleted": "source/example.xls"
}
```

**错误响应** 400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X DELETE "http://10.28.31.56:8765/api/projects/demo/files?path=source%2Fexample.xls&etag=example-version"
```

### API-26 新建子目录

POST /api/projects/{project_id}/files/folders

operationId 为 create_folder_api_projects__project_id__files_folders_post。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**请求体** application/json

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "path": "source"
}
```

**错误响应** 400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X POST "http://10.28.31.56:8765/api/projects/demo/files/folders" -H "Content-Type: application/json" --data '{"path": "source"}'
```

### API-27 删除子目录

DELETE /api/projects/{project_id}/files/folders

operationId 为 delete_folder_api_projects__project_id__files_folders_delete。
递归删除子目录。DELETE 带 JSON 请求体，confirmation 必须等于 path 的末级名称。

**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**请求体** application/json

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |
| confirmation | string | 是 | — | 删除子目录时为末级目录名，删除项目时为 project_id |

**成功响应示例** HTTP 200，application/json。示例值为说明用途。
```json
{
  "deleted": "demo/source",
  "deleted_files": 2
}
```

**错误响应** 400 Folder name confirmation does not match；400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X DELETE "http://10.28.31.56:8765/api/projects/demo/files/folders" -H "Content-Type: application/json" --data '{"path": "source", "confirmation": "source"}'
```

### API-28 下载项目文件

GET /api/projects/{project_id}/files/download

operationId 为 download_file_api_projects__project_id__files_download_get。


**路径参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |

**查询参数**

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |

请求体为空。

**成功响应** HTTP 200，正文为文件内容，类型和文件名约定见第 2 节。

**错误响应** 400 路径或业务参数无效；404 资源不存在；409 资源或版本冲突；503 仓库不可用。参数校验可返回 422。

**调用示例** Bash / Git Bash，文件和 ID 为占位值。
```bash
curl -X GET "http://10.28.31.56:8765/api/projects/demo/files/download?path=source%2Fexample.xls" --output result.bin
```

## 5. 数据模型

必填依据在线 OpenAPI required，null 表示可空。

### BatchJsonExportResp

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file_id | string | 是 | — | 生成接口返回的结果标识 |
| filename | string | 是 | — | 结果文件名 |
| download_url | string | 是 | — | 下载相对 URL |
| report | object | 否 | default={} | 详细统计或逐文件报告 |

### DeleteFolderRequest

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |
| confirmation | string | 是 | — | 删除子目录时为末级目录名，删除项目时为 project_id |

### EquipmentJsonExportResp

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file_id | string | 是 | — | 生成接口返回的结果标识 |
| filename | string | 是 | — | 结果文件名 |
| download_url | string | 是 | — | 下载相对 URL |
| uploaded_files | integer | 否 | default=0 | 上传文件数，扫描模式下为源文件数 |
| success_files | integer | 否 | default=0 | 成功文件数 |
| failed_files | integer | 否 | default=0 | 失败文件数 |
| report | object | 否 | default={} | 详细统计或逐文件报告 |

### EquipmentListExportResp

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file_id | string | 是 | — | 生成接口返回的结果标识 |
| filename | string | 是 | — | 结果文件名 |
| download_url | string | 是 | — | 下载相对 URL |
| json_filename | string / null | 否 | — | 附带的 JSON 文件名，可为空 |
| json_download_url | string / null | 否 | — | 附带的 JSON 下载 URL，可为空 |
| uploaded_files | integer | 否 | default=0 | 上传文件数，扫描模式下为源文件数 |
| source_files | integer | 否 | default=0 | 有效写入源文件数或扫描源文件数，按接口区分 |
| written_rows | integer | 否 | default=0 | 汇总表写入行数 |
| report | object | 否 | default={} | 详细统计或逐文件报告 |

### FolderRequest

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |

### HTTPValidationError

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| detail | array<ValidationError> | 否 | — | 参见结构示例与字段定义 |

### ProjectJsonExportResp

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| project_id | string | 是 | — | 项目根目录名称，URL 编码后放入路径 |
| file_id | string | 是 | — | 生成接口返回的结果标识 |
| filename | string | 是 | — | 结果文件名 |
| download_url | string | 是 | — | 下载相对 URL |
| latest_url | string | 是 | — | 最新项目 JSON URL |
| equipment_list_filename | string / null | 否 | — | 项目 Excel 文件名，可为空 |
| equipment_list_download_url | string / null | 否 | — | 项目 Excel 下载 URL，可为空 |
| equipment_list_latest_url | string / null | 否 | — | 最新项目 Excel URL，可为空 |
| source_prefix | string | 否 | default="" | 项目内扫描目录；建议显式指定 |
| source_files | integer | 否 | default=0 | 有效写入源文件数或扫描源文件数，按接口区分 |
| uploaded_files | integer | 否 | default=0 | 上传文件数，扫描模式下为源文件数 |
| success_files | integer | 否 | default=0 | 成功文件数 |
| failed_files | integer | 否 | default=0 | 失败文件数 |
| missing_pid_files | integer | 否 | default=0 | 未得到有效设备行的文件数，需同时检查位号和 PID |
| equipment_count | integer | 否 | default=0 | 设备记录数 |
| storage_backend | string | 否 | default="local" | local 或 minio |
| storage_prefix | string | 否 | default="" | 存储相对前缀 |
| report | object | 否 | default={} | 详细统计或逐文件报告 |

### RenameRequest

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| path | string | 是 | — | 项目内相对路径；新建项目时为项目名称 |
| new_name | string | 是 | — | 新文件名，保留目录和扩展名 |
| etag | string | 是 | — | 文件列表返回的版本标识，原样回传 |

### SingleJsonExportResp

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| file_id | string | 是 | — | 生成接口返回的结果标识 |
| filename | string | 是 | — | 结果文件名 |
| download_url | string | 是 | — | 下载相对 URL |
| source_filename | string | 是 | — | 源文件名 |
| summary | object | 否 | default={} | 统计对象 |

### ValidationError

| 字段 | 类型 | 必填 | 默认值及约束 | 说明 |
|---|---|---|---|---|
| loc | array<string / integer> | 是 | — | 参见结构示例与字段定义 |
| msg | string | 是 | — | 参见结构示例与字段定义 |
| type | string | 是 | — | 参见结构示例与字段定义 |
| input | any | 否 | — | 参见结构示例与字段定义 |
| ctx | object | 否 | — | 参见结构示例与字段定义 |

### 5.1 文件仓库动态字段

| 字段 | 类型 | 说明 |
|---|---|---|
| items | array<object> | 项目或文件列表 |
| items[].path / name | string | 相对路径及显示名称 |
| items[].is_dir | boolean | 是否目录 |
| items[].size | integer | 文件字节数，目录为 0 |
| items[].etag | string / null | 版本标识，目录为空 |
| items[].modified | string / null | ISO 8601 修改时间 |
| next_cursor | string / null | 下一页游标 |
| prefix / project_id | string | 本次目录和项目名 |
| bucket | string / null | MinIO bucket；local 模式为空 |
| storage_backend | string | local 或 minio |
| results | array<object> | 批量上传逐文件结果 |
| results[].name | string | 请求中的文件名或相对路径 |
| results[].success | boolean | 本文件是否上传成功 |
| results[].path / project_id | string | 成功项的目标路径和项目 |
| results[].status_code | integer | 失败项的状态码 |
| results[].error | string / object | 失败原因 |
| uploaded / failed | integer | 上传成功数和失败数 |
| deleted | string | 已删除文件、项目或目录路径 |
| deleted_files | integer | 递归删除的文件数 |

批量上传可部分成功，无整批事务回滚。收到 200 后检查逐文件 success，失败项可能有 400、409、413 或 503。

## 6. 导出结果 JSON

生成响应是下载元信息，实际业务 JSON 通过 download_url 或 latest_url 获取。

| 字段 | 类型 | 说明 |
|---|---|---|
| project_id | string / null | 项目标识，非项目导出可为空 |
| file_id | string | 结果标识 |
| created_at | string | UTC ISO 8601 生成时间 |
| storage_backend / storage_prefix | string | 存储后端和前缀 |
| summary | object | 文件与设备统计 |
| summary.total_files / unique_files | integer | 总文件数与处理后的唯一文件数 |
| summary.duplicate_count / hash_failed_count | integer | 重复数与哈希失败数 |
| summary.parsed_count / success_count / failed_count | integer | 已解析数、成功数、失败数 |
| summary.missing_pid_count / equipment_count | integer | 无有效设备行的文件数、设备记录数 |
| files | array<object> | 源文件列表 |
| files[].source_file / status | string | 源文件和状态 |
| files[].equipment_count | integer | 设备条数 |
| files[].error | string | 失败项的错误 |
| equipment | array<object> | 有效设备记录 |
| equipment[].project_id / source_file / sequence | string 或 null / string / integer | 所属项目、源文件和序号 |
| equipment[].位号 / PID号 | string | 设备标识 |
| equipment[].字段 | object | 原始明细字段 |
| equipment[].equipment_list_fields | object | 汇总表映射字段 |
| equipment[].equipment_list_field_sources | object | 字段来源 |
| deduplication | object | 去重方式、优先目录、重复项等 |
| raw_extracted | array<object> | 标准化提取结果，含 public_fields、equipment 等 |
| equipment_list | object / null | 汇总 Excel 元信息 |

files[].status 常见值为 success、missing_pid、failed。missing_pid 表示未得到有效设备行，需同时检查位号和 PID。

JSON 的缺失字段可能为 TBD，源数据已有 N/A 保留。Excel 空备注已专门保持空白，JSON 相应字段仍可能为 TBD。

## 7. 典型调用流程

### 7.1 单文件及汇总

1. 用 file 或重复的 files 上传。
2. 等待生成响应，检查统计和报告。
3. 从 download_url 获取结果，Excel 汇总另有 json_download_url。
4. GET 下载并保存文件。

### 7.2 项目处理

1. 获取项目列表，选择 project_id。
2. 浏览文件或按路径分批上传。
3. 调用 export-from-storage，用 source_prefix 指定扫描目录。
4. 检查 failed_files、missing_pid_files、equipment_count 和 report。
5. 使用返回的下载链接。latest 指向最新结果，固定版本使用 file_id。

### 7.3 文件修改

1. 从文件列表获取 etag。
2. 修改请求回传 etag。
3. 遇到 409 时刷新列表并重新核对版本。
4. 删除目录或项目按约定填写 confirmation。当前实现直接递归删除，调用前核对范围。

## 8. 接入示例与返回约定

单文件成功响应结构示例，file_id 与路径由实际接口返回：

```json
{
  "file_id": "20261114_080000_demo",
  "filename": "Equipment_List_20261114_080000_demo.json",
  "download_url": "/api/equipment-json/download/20261114_080000_demo",
  "source_filename": "example.xls",
  "summary": {
    "total_files": 1,
    "equipment_count": 3
  }
}
```

Python 调用示例，需安装 requests：

```python
import requests

base = "http://10.28.31.56:8765"
with open("example.xls", "rb") as source:
    response = requests.post(
        base + "/api/single-json/export",
        files={"file": ("example.xls", source, "application/octet-stream")},
        timeout=300,
    )
response.raise_for_status()
result = response.json()
download = requests.get(base + result["download_url"], timeout=120)
download.raise_for_status()
with open(result["filename"], "wb") as target:
    target.write(download.content)
```

300 秒与 120 秒是客户端示例配置，并非服务承诺。Windows PowerShell 使用 curl.exe，并按终端规则调整 JSON 引号。

## 9. 实现边界与维护

- 在线 OpenAPI 保存为同目录 openapi.json。服务端未完整声明部分业务错误、动态响应和下载 MIME 类型，本文按源码补全。
- 示例均为占位值，优先使用服务响应里的 ID 和链接。
- 部署到其他电脑时修改基址。
- 本文不包含服务端密钥。
- 后续接口或响应结构变更需同步更新文档。

## 10. 参考资料

- [OpenAPI Specification 3.1.0](https://spec.openapis.org/oas/v3.1.0)
- [RFC 9110 HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html)
- [本项目在线 OpenAPI](http://10.28.31.56:8765/openapi.json)
