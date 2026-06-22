# api_switch

`api_switch` 是一个用于切换 Claude Code 和 Codex CLI 第三方 API 配置的桌面工具。

它提供图形界面填写 Base URL、API Key、模型名，并可以测试连接、发现可用模型，然后把配置写入本机对应的 Claude Code / Codex CLI 配置文件。

![api_switch icon](assets/api_switch.png)

## 功能

- 支持 Claude Code 和 Codex CLI 两种工具配置。
- 支持填写自定义 Base URL、API Key 和模型名。
- 支持 Claude Code 的两种鉴权方式：
  - `ANTHROPIC_AUTH_TOKEN`
  - `ANTHROPIC_API_KEY`
- 支持发现模型：
  - 优先读取 `/v1/models`
  - Codex 会进一步探测可用的 Responses API 模型
- 支持连接测试，能区分服务不可达、密钥错误、模型无权限等常见情况。
- 写入配置前会自动备份原配置文件。
- 启动时只读取本地已有配置；没有本地配置时不会自动填入默认接口或模型。

## 运行

### 从源码运行

需要 Python 3.11 或更新版本，并确保系统有 tkinter。

```powershell
python apiswitch_gui.py
```

运行测试：

```powershell
python -m unittest -v
```

默认测试不会请求真实 API。需要手动验证当前本机 Claude Code 配置时，可以显式开启 live 测试：

```powershell
$env:APISWITCH_RUN_LIVE_TESTS = "1"
python -m unittest -v test_live_conn.py
```

## 预编译包

仓库默认不提交 `dist/` 里的打包产物。如果需要发布 Windows 或 Linux 二进制文件，建议重新打包后上传到 GitHub Releases。

### Windows

本地打包后运行：

```powershell
dist\api_switch.exe
```

### Linux

本地打包后的 Linux 版本在：

```bash
dist/linux/api_switch
```

运行前确保有执行权限：

```bash
chmod +x dist/linux/api_switch
./dist/linux/api_switch
```

当前 Linux 包是在 Debian 12 / WSL2 x86_64 环境下构建的，适合常见 x86_64 glibc Linux 桌面环境。没有图形显示环境时，程序无法显示窗口。

## 会修改哪些配置

### Claude Code

写入：

```text
~/.claude/settings.json
~/.claude/settings.local.json
```

主要写入内容包括：

- `ANTHROPIC_BASE_URL`
- `ANTHROPIC_AUTH_TOKEN` 或 `ANTHROPIC_API_KEY`
- `ANTHROPIC_MODEL`
- `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`

同时写入 `settings.local.json` 是为了避免本地覆盖配置导致 Claude Code 仍然读取旧接口。

### Codex CLI

写入：

```text
~/.codex/config.toml
~/.codex/auth.json
```

Codex 会使用名为 `apiswitch` 的自定义 provider，并把 API Key 写入 `auth.json` 的 `OPENAI_API_KEY`。

## 打包

### Windows 打包

```powershell
python -m PyInstaller --noconfirm --clean --onefile --windowed --name api_switch --icon assets\api_switch.ico --add-data "assets\api_switch.ico;assets" --add-data "assets\api_switch.png;assets" apiswitch_gui.py
```

也可以使用现有 spec 文件：

```powershell
python -m PyInstaller --noconfirm --clean api_switch.spec
```

输出：

```text
dist/api_switch.exe
```

### Linux 打包

在 Linux 或 WSL Debian 环境中安装依赖：

```bash
bash build_linux_deps.sh
python3 -m venv .venv-linux
. .venv-linux/bin/activate
pip install -U pip pyinstaller
```

打包：

```bash
pyinstaller --noconfirm --clean --onefile --windowed --name api_switch_linux \
  --add-data 'assets/api_switch.ico:assets' \
  --add-data 'assets/api_switch.png:assets' \
  apiswitch_gui.py
```

整理输出：

```bash
mkdir -p dist/linux
cp dist/api_switch_linux dist/linux/api_switch
chmod +x dist/linux/api_switch
```

输出：

```text
dist/linux/api_switch
```

## 目录说明

```text
apiswitch_core.py        核心配置、测试连接、发现模型逻辑
apiswitch_gui.py         tkinter 图形界面
assets/                 图标资源
build_linux_deps.sh     Linux 打包依赖安装脚本
api_switch.spec         Windows PyInstaller 配置
api_switch_linux.spec   Linux PyInstaller 配置
test_*.py               测试文件
```

## 注意事项

- API Key 不会显示在日志里，界面和日志会尽量使用脱敏内容。
- 如果一个模型出现在模型列表里但测试失败，通常代表当前账号或分组没有该模型权限。
- Claude Code 的部分第三方网关只兼容 `/v1/messages` 或特定鉴权头，遇到失败可以切换鉴权方式后重新测试。
- Codex CLI 通常需要 OpenAI 兼容的 `/v1/responses` 能力；只有 `/v1/chat/completions` 的网关不一定可用。
