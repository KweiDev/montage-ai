# 第三方组件与素材

仓库根目录的 MIT 许可证适用于 Montage 代码、文档和经权利人确认可以公开发布的随项目素材（包括 `montage/packages/domain/template_assets/` 与 `montage/packages/ai_gateway/assets/`）。测试用示例图片位于 `montage/tests/fixtures/`。

Python 依赖列在 `montage/requirements-contracts.txt`、`montage/requirements-stage1.txt` 和 `montage/packaging/requirements-build.txt`；Node 依赖及精确版本列在 `montage/package.json`、`montage/package-lock.json`。这些依赖、Node.js、Edge、NSIS 及 PyInstaller 各自适用其上游许可，**不因本仓库采用 MIT 而改为 MIT**。

本源码包不包含 `node_modules`、Python 虚拟环境、浏览器程序或安装器构建产物。若维护者发布包含第三方运行时的 Windows 安装包，应在发布前核对所捆绑组件当时的许可证及随包说明要求。
