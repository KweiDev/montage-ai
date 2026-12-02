# 开发、测试与构建

以下命令从**仓库根目录**执行，即包含 `README.md` 和 `montage/` 的目录。当前实现以 Windows 10/11 x64 为运行目标；本机验证使用 Python 3.9.13 与 Node.js 24.20.0。Python 3.9+ 是源码的最低目标版本，其他组合仍应自行测试。

## 1. 建立开发环境

```powershell
py -3.9 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\montage\requirements-stage1.txt
npm ci --prefix .\montage
```

`requirements-stage1.txt` 会引用 `requirements-contracts.txt`，包含 FastAPI、数据库迁移、图片处理、凭据存储和测试依赖。`npm ci` 按锁定版本安装仅供前端测试使用的 `playwright-core` 与 TypeScript。运行应用无需 Node.js 或 Edge。

## 2. 运行本机应用

```powershell
$montageData = Join-Path (Get-Location) '.local-data'
python -m montage.apps.launcher.main --data-dir $montageData
```

应用使用临时的 `127.0.0.1` 端口，并由启动器打开浏览器。不要直接双击 `stage2.html`：网页需要本机 API 和启动会话。测试时始终传入单独的数据目录，避免碰到正常使用的数据。`--no-browser` 可以用于无界面健康检查。也可从 `montage/` 目录运行 `run_stage4.ps1 -DataDir <测试目录>`。

## 3. 测试

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
python -m pytest .\montage\tests -q
npm run test:types --prefix .\montage
npm run test:web --prefix .\montage
```

测试使用临时数据目录与假的模型响应。它们检查图片分组、数据库迁移、API 合同和网页行为；模型实际效果仍需设计师验收。若修改数据表，新增 Alembic 迁移，不要编辑已发布的迁移。若修改跨层请求，更新 `montage/tools/build_contracts.py` 并重新生成合同。

在 Windows 的深层临时路径下，某些 Python 测试可能遇到路径长度问题；可用 `--basetemp <仓库内较短的临时目录>`。

## 4. 在本机构建 Windows 安装包

本节面向开发者，从源码在本机生成安装包；执行这些命令**不会**在 GitHub Releases 页面发布文件。需要 PyInstaller、NSIS 与 Windows。打包脚本使用自己的 `montage/packaging/.venv`：

更换图标源文件后，先运行 `python .\montage\tools\build_icons.py`。它会生成网页图标和 `montage/packaging/montage.ico`；打包脚本将 `.ico` 写入启动器，安装器也使用它。

```powershell
py -3.9 -m venv .\montage\packaging\.venv
& .\montage\packaging\.venv\Scripts\python.exe -m pip install -r .\montage\requirements-stage1.txt -r .\montage\packaging\requirements-build.txt
& .\montage\packaging\build_windows_release.ps1 -Version 0.5.8 -Makensis 'C:\Program Files (x86)\NSIS\makensis.exe'
```

如 NSIS 安装在其他位置，修改 `-Makensis` 参数。脚本不打包 Node.js、Playwright 或采集代码。成功构建后，安装包位于 `montage/packaging/Montage-0.5.8-win-x64.exe`；构建目录和运行时不属于源码仓库。若没有 NSIS，脚本只生成便携版运行目录并给出警告，不会生成安装包。发布前请在隔离目录运行：

```powershell
& .\montage\packaging\smoke_windows_release.ps1 `
  -Installer .\montage\packaging\Montage-0.5.8-win-x64.exe `
  -InstallDir (Join-Path (Get-Location) 'tmp-program') `
  -DataDir (Join-Path (Get-Location) 'tmp-data')
```

冒烟脚本会真实安装、启动、重装、卸载，并检查数据库仍在。所选的两个测试目录必须是新目录；不要指向正常使用的 Montage 数据。再用相同的 `InstallDir` 和 `DataDir` 验证同目录安装。验收后，维护者还需单独把安装包上传为 GitHub Release 附件，用户才能从仓库下载。

## 5. 常见修改位置

- 页面、按钮与布局：`montage/apps/web/`；静态文件由 `apps/api/main.py` 提供。
- API 请求及返回：`montage/apps/api/` 与 `montage/packages/contracts/`。
- 业务规则：`montage/packages/application/`、`montage/packages/domain/`。
- 数据读写与迁移：`montage/packages/persistence/`。
- 图像合成、模型请求：`montage/packages/image_pipeline/`、`montage/packages/ai_gateway/`。

更详细的调用关系和数据对象见 [ARCHITECTURE.md](ARCHITECTURE.md)。

