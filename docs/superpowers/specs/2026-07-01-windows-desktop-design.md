# VoicePaste Windows 桌面版设计

## 目标

将现有 VoicePaste CLI 包装为轻量 Windows 桌面程序：双击启动后驻留系统托盘，通过全局快捷键录音，使用本地 faster-whisper 转写、OpenCC 简体化和 DeepSeek V4 Pro 润色，最后粘贴到当前光标。

先交付可回退的便携目录版，通过真实使用验证后再制作安装包。

## 明确范围

第一版提供：

- 托盘菜单：设置、暂停/恢复、退出。
- 状态：就绪、录音、处理、暂停、错误。
- 设置：API key、DeepSeek Flash/Pro、快捷键、麦克风、最长录音时间、自动粘贴、提示音。
- API 测试按钮。
- DPAPI 加密 API key，仅当前 Windows 用户可解密。
- 无控制台窗口运行。
- 便携目录版和后续 Inno Setup 安装包。

第一版不提供：

- 开机启动、自动更新、历史记录、自动发送 Enter。
- 多 Prompt 模式、纠错词典、云同步。
- 单文件 EXE。

## 处理链路

```text
全局快捷键
→ sounddevice 录音
→ faster-whisper
→ OpenCC 简体转换
→ DeepSeek V4 Pro
→ 剪贴板
→ Ctrl+V
```

删除现有确定性纠错层。LLM 失败时回退到 OpenCC 简体化后的 ASR，不中断程序。

## 最小架构

保留 `main.py` 中已经稳定的录音、ASR、LLM 和粘贴逻辑，不重写核心链路。

新增一个桌面入口，负责：

- 创建并管理 `VoicePasteApp`。
- 启动系统托盘。
- 按需打开一个 Tkinter 设置窗口。
- 将暂停、退出和状态变化连接到现有应用。

仅当桌面入口确实需要时，才从 `main.py` 提取小型共享函数；不建立 provider 接口、事件总线或插件系统。

## 配置与凭证

用户数据统一放在：

```text
%LOCALAPPDATA%\VoicePaste\
```

文件：

- `config.yaml`：普通设置。
- `credentials.dat`：DPAPI 加密后的 DeepSeek API key。
- `voicepaste.log`：仅错误与耗时，不记录转写正文和密钥。

首次启动时，以随程序附带的默认配置创建用户配置。旧项目 `.env` 只用于开发期 CLI，不复制进发行包。

DPAPI 使用 Windows 原生 `CryptProtectData` / `CryptUnprotectData`，通过 Python `ctypes` 调用，不增加凭证依赖。

## 托盘与设置

托盘使用 `pystray`，图标使用 Pillow 加载。设置窗口使用 Python 自带 Tkinter。

设置保存前验证：

- 快捷键非空且可注册。
- 录音上限为合理正整数。
- 已选择可用麦克风。
- 模型仅允许 `deepseek-v4-flash` 或 `deepseek-v4-pro`。
- API key 非空。

保存后重新注册快捷键；需要重建的音频或 API 客户端在当前任务结束后安全刷新。

暂停状态禁止开始新录音，但不粗暴中断正在处理的请求。退出时停止录音流、注销快捷键并关闭托盘。

## 资源与打包

PyInstaller 使用 `--onedir --windowed`。外部资源：

- `models/`：faster-whisper small 模型。
- `prompts/prompt-v4-source.md`。
- 默认 `config.yaml`。

构建显式收集 CTranslate2、PyAV、sounddevice、OpenCC、Tkinter、pystray 和 Pillow 所需资源。发行包不包含 `.env`、录音、旧日志或开发测试文件。

便携版验证通过后，用 Inno Setup 包装同一目录，不进行第二套构建。安装包创建开始菜单快捷方式和标准卸载入口；不创建开机启动项。

## 错误处理

- 缺少 API key：打开设置窗口并提示填写。
- 热键冲突：保持托盘运行并提示重新设置。
- 麦克风不可用：不开始录音，显示错误状态。
- ASR 失败：不粘贴，恢复就绪。
- LLM 超时或网络失败：粘贴简体化 ASR。
- 配置损坏：保留损坏文件并恢复默认配置，不静默覆盖。

## 验收

自动检查：

- 现有核心测试继续通过。
- 删除纠错层后，回退文本等于 OpenCC 输出。
- DPAPI 往返成功，其他用户无法解密由 Windows 保证。
- 配置验证覆盖非法模型、录音时长和空 key。

人工检查：

- 双击启动无控制台窗口。
- 托盘设置、暂停、恢复、退出正常。
- `Ctrl+Q` 完成录音、Pro 润色和粘贴。
- 更换麦克风与快捷键后生效。
- API key 重启后可用且磁盘上无明文。
- 便携版可删除回退；安装包可完整卸载。
