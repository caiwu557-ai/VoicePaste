# VoicePaste

VoicePaste 是一款面向 Windows 的开源语音输入工具。按一次全局快捷键开始录音，再按一次停止；程序会在本地使用 faster-whisper 转写中文，通过 DeepSeek 润色和整理，然后把结果粘贴到当前光标位置。

适合在 Claude Code、Codex、编辑器、聊天窗口和文档中输入较长的中文指令。

## 功能

- 全局快捷键切换录音状态，默认 `Ctrl+L`
- faster-whisper `small` 模型在本地完成语音识别
- OpenCC 将 ASR 结果统一为简体中文
- DeepSeek Power Prompt 修正错字、补充标点并按语义组织文本
- 自动复制并粘贴到当前输入框，不自动按 Enter
- Windows 托盘状态指示、暂停/恢复、设置和本次运行记录
- API key 使用 Windows DPAPI 加密，仅当前 Windows 用户可解密
- LLM 超时或网络失败时回退到简体化 ASR，不中断程序
- 转录记录只保存在内存中，退出程序后自动清空

## 工作流程

```text
麦克风
  → faster-whisper 本地转写
  → OpenCC 简体化
  → DeepSeek 文本润色
  → 剪贴板
  → Ctrl+V 粘贴到当前光标
```

语音不会上传给 DeepSeek；发送给 DeepSeek 的只有 ASR 转写文本。使用云端模型仍意味着转写文本会被发送到 DeepSeek API，请根据自己的隐私要求决定是否使用。

## 快速开始

### 方式一：使用 Windows 安装包

从 GitHub Releases 下载最新的 `VoicePaste-Setup-*.exe`，安装后启动 VoicePaste。

首次启动会打开设置窗口：

1. 填写 DeepSeek API key。
2. 选择模型和麦克风。
3. 点击“测试 API”。
4. 设置不会与常用软件冲突的快捷键。
5. 点击“保存并重启”。

第一次加载 ASR 时会下载 faster-whisper `small` 模型，所需时间取决于网络速度。完整操作见[中文使用说明书](docs/USER_GUIDE.zh-CN.md)。

> 当前仓库暂未发布正式 Release 时，请使用下面的源码运行方式。

### 方式二：从源码运行

要求：

- Windows 10/11 x64
- Python 3
- 可用的麦克风
- DeepSeek API key

```powershell
git clone https://github.com/caiwu557-ai/VoicePaste.git
Set-Location VoicePaste
python -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
Copy-Item -LiteralPath '.env.example' -Destination '.env'
```

只在本地 `.env` 中填写：

```dotenv
DEEPSEEK_API_KEY=your_api_key_here
```

启动托盘版：

```powershell
& '.\.venv\Scripts\pythonw.exe' desktop.py
```

启动命令行版：

```powershell
& '.\.venv\Scripts\python.exe' main.py
```

## 使用

1. 把光标放到目标输入框。
2. 按 `Ctrl+L` 开始录音。
3. 说完后再次按 `Ctrl+L`。
4. 等待托盘图标变绿，文本会自动粘贴；程序不会自动发送。

快捷键可在设置窗口中修改，必须包含一个普通按键，例如 `ctrl+alt+z` 或 `alt+z`。仅填写 `ctrl+alt` 不能注册，因为修饰键组合本身无法区分“正在组合”与“完整快捷键”。

## 托盘状态

| 状态 | 指示 |
| --- | --- |
| 启动中 | 黑色叉号 |
| 就绪 | 白色 |
| 录音 | 白色闪烁 |
| 处理中 | 黄色 |
| 成功 | 绿色 |
| 失败 | 红色 |

托盘菜单提供：

- 转录记录：查看本次运行的最终文本并逐条复制
- 设置：配置 API、模型、快捷键、麦克风和录音时长
- 暂停/恢复：临时停用或恢复全局快捷键
- 退出：结束程序并清空内存中的转录记录

## 配置与隐私

- 桌面版 API key：`%LOCALAPPDATA%\VoicePaste\credentials.dat`
- 桌面版普通设置：`%LOCALAPPDATA%\VoicePaste\config.yaml`
- 源码命令行版 API key：项目根目录 `.env`
- ASR 模型缓存：项目或应用目录下 `models/`
- 最近一次录音：`temp/last_recording.wav`

`.env`、录音、日志、模型、虚拟环境和构建产物均已加入 `.gitignore`。默认配置不把转写正文写入长期日志。

## 开发与测试

安装开发依赖后运行：

```powershell
& '.\.venv\Scripts\python.exe' -m unittest discover -s tests -v
```

常用诊断命令：

```powershell
& '.\.venv\Scripts\python.exe' main.py --test-llm
& '.\.venv\Scripts\python.exe' main.py --test-cleanup
& '.\.venv\Scripts\python.exe' main.py --test-paste --delay 5
```

构建便携目录版：

```powershell
& '.\.venv\Scripts\python.exe' -m pip install -r requirements-build.txt
& '.\.venv\Scripts\python.exe' -m PyInstaller --clean --noconfirm VoicePaste.spec
```

产物位于 `dist\VoicePaste\VoicePaste.exe`。安装包脚本位于 `installer\VoicePaste.iss`，需使用 Inno Setup 编译。

## 已知限制

- 目前只支持 Windows。
- 第一次启动需要下载 ASR 模型。
- 全局快捷键可能与其他软件冲突，需要用户自行调整。
- 自动粘贴依赖目标窗口仍然保持焦点；部分高权限窗口可能拒绝普通权限程序模拟按键。
- DeepSeek 的模型名称和 API 可用性以用户账号实际支持情况为准。

## 安全

请勿提交 `.env`、API key、录音、日志、模型文件或构建产物。发现安全问题时，请通过 GitHub Security Advisory 私下报告，不要在公开 Issue 中粘贴密钥或敏感转写内容。

## 许可证

[MIT](LICENSE)
