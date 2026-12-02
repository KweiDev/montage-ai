# Montage 架构与模块说明

本文对应 **Montage 0.5.8**、SQLite 迁移头 `0012_template_back_assets`、备份格式 2。仓库根目录包含 `montage/` Python 包。

## 总体结构

首页是启动后的默认页面，通过受本机会话保护的 GET /api/v1/home 读取现有 SQLite 记录，只读汇总工作成果；统计边界与排除规则见 [HOME.md](HOME.md)。

Montage 是单用户、本机运行的网页应用。Windows 启动器检查程序完整性、升级数据库，启动绑定随机 `127.0.0.1` 端口的 FastAPI/Uvicorn 服务，并打开本机浏览器。网页调用本机 API；生成图片时 API 调用用户配置的外部图像模型。

```mermaid
flowchart LR
    UI[HTML/CSS/JavaScript 网页] --> API[FastAPI 本机 API]
    Launcher[Windows 启动器] --> API
    API --> App[应用服务]
    App --> Domain[领域规则]
    App --> Store[SQLite 与文件存储]
    App --> Image[本地图像处理]
    App --> AI[图像模型网关]
```

依赖方向见 `montage/module_boundaries.json`。

## 模块

| 路径 | 技术与作用 |
| --- | --- |
| `montage/apps/launcher/` | Python、Uvicorn、Windows 进程锁；选择数据目录、检查发布清单、升级数据库、启动本机服务。 |
| `montage/apps/api/` | FastAPI、Pydantic；会话保护、图片、设计、生成、底稿准备和备份接口。 |
| `montage/apps/web/` | 原生 HTML、CSS、JavaScript；收件箱、标注、素材库、款式工作台、模型设置与备份页面。 |
| `montage/packages/contracts/` | OpenAPI 3.1 与 TypeScript 类型；`build_contracts.py` 生成 HTTP 合同。 |
| `montage/packages/domain/` | 设计规则、图片限制、素版、版本与任务状态。 |
| `montage/packages/application/` | 图片接收、设计、生成和成衣底稿准备用例。 |
| `montage/packages/persistence/` | SQLite、Alembic、文件存储、备份与数据目录迁移；来源关联表支持读取已有图片记录。 |
| `montage/packages/image_pipeline/` | Pillow、resvg_py；标注预览与图像合成。 |
| `montage/packages/ai_gateway/` | httpx、Windows Credential Manager、DPAPI；提示词、模型传输及密钥保存。 |
| `montage/packaging/` | PowerShell、PyInstaller、NSIS；Windows 构建与安装冒烟测试。 |
| `montage/tests/` | pytest、Node 测试；覆盖 API、数据、工作台、备份与网页逻辑。 |

## 数据流与数据位置

`本地上传 → MediaService → FileStore + SQLite source_image → 上传待处理 → 区域标记 → 素材库 → 款式任务/位置 → 本地预览 → 图像模型任务 → 结果版本`。

收件箱呈现“上传待处理”和“已归档”。已有图片通过 `source_image`、`source_product` 和 `collection_source` 关联读取，可按商品分组、标注、归档和删除。数据库迁移记录由 Alembic 管理。

模型密钥不进入数据库或备份；外部生成请求由用户明确触发。安装器允许程序目录和数据目录分开或相同，同目录时数据位于 `UserData`。卸载默认保留用户数据。

## 验证

网页修改运行 `npm run test:web --prefix montage`；Python 用例运行 `python -m pytest montage/tests -q`。数据库与备份改动需检查迁移、恢复及图片保留。安装包需重新构建并执行隔离安装冒烟测试。开发命令见 [DEVELOPMENT.md](DEVELOPMENT.md)。
