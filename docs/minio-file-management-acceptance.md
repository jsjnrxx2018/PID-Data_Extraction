# MinIO 项目文件管理验收

日期：2026-09-22。

## 新增功能

- 项目内目录浏览、以当前目录为根递归搜索子目录中的文件、分页、刷新、下载。
- 项目根目录可返回 `pid-projects`，列出全部项目并切换到其他项目继续浏览。
- 多文件上传、新建文件夹、文件重命名、同扩展名替换、单文件删除。
- 覆盖/删除二次确认，版本过期返回 409，同名上传默认不覆盖。
- 文件管理所选目录可填入原有项目扫描流程，保持 PID 筛选与汇总规则不变。
- 文件管理与生成按钮在前端互斥；不同客户端同时修改同一对象仍需避免。
- 项目级页面按“扫描配置 → 项目文件仓库 → 生成结果”排列；步骤、当前扫描范围和主操作集中显示，空结果区不再占用首屏空间。
- 桌面侧栏在窄屏切换为顶部导航；项目配置和文件仓库针对手机宽度重新排版。

## 验证结果

1. `tests/test_project_files_api.py`：36 项通过，覆盖本地与 MinIO 模拟存储、中文路径、英寸双引号文件名、跨项目隔离、路径穿越、冲突与版本校验、上传限制、复制失败不删除原文件、下载资源释放等。
2. `tests/test_storage_projects_api.py`：验证 `pid-projects` 根目录只返回项目目录，不返回 bucket 根部普通文件。
3. 服务器环境运行文件管理、项目级 JSON、去重测试：共 54 项通过，3 条既有弃用警告。
4. `npm run build`：通过。
5. 浏览器操作验证：上传、新建目录、搜索、选择扫描目录、重命名、替换、删除确认/取消，以及返回 `pid-projects`、切换项目均通过；电脑端 1440x1050 无 JavaScript 运行错误。
6. 真实 MinIO 临时项目：上传 2 个 Excel，1 个有 PID、1 个无 PID；成功 1、缺 PID 1、汇总 1 行。验证真实复制改名、替换、过期版本拒绝、下载、删除；JSON 和 Excel 内容可读，设备位号、PID、材质正确。验收生成的 6 个对象已删除，临时前缀为空，未改动业务项目。
7. 布局更新验证：`npm run build` 通过；浏览器分别以 1600x1000 和 390x844 渲染项目级页面，文档宽度与视口宽度一致，没有页面级横向溢出。手机端使用顶部图标导航，配置字段纵向排列；文件仓库导航分行，大小与修改时间列在窄屏隐藏。

## 既有失败

扩大执行 `test_equipment_list_api.py` 和 `test_equipment_list_writer.py` 后有 23 项失败。用修改前服务器源码在独立目录复跑，失败测试名称与数量相同：修改前 22 passed / 23 failed；增加文件管理测试后 56 passed / 23 failed。

原因包括旧 `test_data_cleared` 样本缺失，以及字体、无 PID 兜底、文档号来源等旧测试断言与当前行为不一致。本次未改 Excel 解析器、映射规则、模板和汇总 writer，也未删除或放宽旧测试。不能据此宣称全项目测试全部通过，旧测试与规则需单独核对。

## 可重复执行

```bash
.conda/bin/python -m pytest tests/test_project_files_api.py tests/test_project_json_api.py tests/test_source_deduplication.py -q
cd frontend
npm run build
```

在启用 MinIO 的项目根目录，可显式运行真实存储验收：

```bash
.conda/bin/python -c "import runpy; runpy.run_path('tests/smoke_project_files_minio.py', run_name='__main__')"
```

该脚本仅创建随机的 `__file_api_acceptance_` 临时项目，结束后清理此临时前缀；不会接收或清理业务项目编号。

## 安全边界

目前无账号/角色权限系统，仅按项目路径隔离，部署应限制可信内网。文件替换、删除后，历史 JSON 和 Equipment List 不自动更新；重新生成产生新批次。未开启 MinIO 版本管理，未实现整目录递归删除、跨项目移动或 PDF 在线编辑。
