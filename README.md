# Montage

Montage 0.5.8 是在 Windows 本机运行的服装设计工作台。应用提供工作成果首页、灵感收件箱、区域标记、素材库、款式工作台、图像模型生成与微调，以及备份恢复。网页由本机启动器打开，API 仅监听 `127.0.0.1`。

## 下载与启动

Windows 10/11 x64 用户请先查看仓库的 **Releases** 页面：只有列出安装包或便携版 ZIP 附件时，才能从 GitHub 下载应用。若页面显示 **No releases published**，说明仓库尚未提供可下载的应用包。仓库页面的 **Code → Download ZIP** 只包含源码，不能直接作为应用运行。

安装包发布后，只需下载并运行 `Montage-0.5.8-win-x64.exe`；它已包含启动器、Python 运行时、网页、模板和本地处理依赖，无需再下载便携版 ZIP、Python 或 Node.js。图像模型的生成与微调仍需用户自行配置服务商 API 密钥，并保持网络连接。

安装时可分别选择程序目录和用户数据目录；两者选择同一目录时，数据实际存放于其 `UserData` 子目录。安装完成后可从桌面或开始菜单启动。运行安装包前，请先关闭正在运行的 Montage 并备份重要数据；只关闭浏览器标签页不会结束本机的 `MontageLauncher.exe` 进程。

便携版发布后，需要完整解压并运行 `MontageLauncher.exe`。默认读取本机已配置的数据目录；如需独立测试，可在 PowerShell 中运行：

```powershell
.\MontageLauncher.exe --data-dir 'D:\Montage-TestData'
```

## 卸载与数据保留

先结束正在运行的 Montage，再打开 Windows **设置 → 应用 → 已安装的应用**，找到 **Montage** 并选择 **卸载**。卸载程序只移除应用文件和快捷方式，默认保留用户数据目录中的数据库与图片，以便重装或迁移。

如果明确要连个人数据一起删除，请先完成备份、确认不再需要这些数据，再手动删除安装时选择的用户数据目录。可在 PowerShell 中查看当前记录的目录：

```powershell
(Get-ItemProperty -Path 'HKCU:\Software\Montage').DataRoot
```

不要将数据目录、备份文件或 API 密钥提交到 GitHub。

## 从源码运行

需要 Windows 10/11、Python 3.9+ 和项目依赖；Node.js 仅用于前端测试。在仓库根目录运行：

```powershell
py -3.9 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\montage\requirements-stage1.txt
$montageData = Join-Path (Get-Location) '.local-data'
python -m montage.apps.launcher.main --data-dir $montageData
```

构建、测试和安装验收步骤见 [开发指南](docs/DEVELOPMENT.md)。

## 使用流程

首页展示工作成果、最近效果图和工作足迹；统计口径见 [首页说明](docs/HOME.md)。在“灵感收件箱”上传本地图片并标记成衣或局部素材，随后可归档；在“素材库”整理素材，再到“款式工作台”创建任务并生成效果图。调用图像模型需要自行配置服务商 API 密钥，服务商可能收取费用。

应用数据目录包含数据库和图片。可以在应用内创建备份并恢复到指定目录；模型密钥保存在 Windows 当前用户的凭据系统或加密备用文件中，不进入备份。

## 项目与许可

`montage/apps/` 包含启动器、API 和网页；`montage/packages/` 包含业务规则、持久化、图像处理与模型服务；`montage/tests/` 包含测试。模块关系见 [架构说明](docs/ARCHITECTURE.md)。

项目代码和随包素材的许可见 [MIT License](LICENSE) 与 [第三方组件说明](docs/THIRD_PARTY.md)。
