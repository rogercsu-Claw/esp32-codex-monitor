# Codex 无线任务圆屏

把一块 240 × 240 的 ESP32-C3 触摸圆屏放在电脑旁，抬眼就能看到 Codex 还有几个任务在跑。点开刚结束的任务可以读到最终回复，长内容左右滑动翻页。点「已读返回」后，这一轮会从圆屏移除，Codex 原聊天和已读状态保留。

![圆屏任务列表、完成详情和全部已读，使用模拟数据](docs/preview.png)

大数字只统计运行中的主任务。每页显示三项，完成未读的任务排在前面。等待确认、失败和中断分别标注。阅读详情时，即使任务状态变化，当前页面也会保持原样。

## 准备设备

| 项目 | 已验证的配置 |
| --- | --- |
| 电脑 | Windows、Python 3.12（含 Tk）、Codex 桌面端本地聊天 |
| 圆屏 | ESP32-C3，4 MB Flash，MicroPython 1.25.0，原生 USB Serial/JTAG |
| 显示 | GC9A01，240 × 240，SCK 6、MOSI 7、CS 10、DC 2、背光 3 |
| 触摸 | CST816D，I²C 地址 0x15，SDA 4、SCL 5、RST 1 |
| 网络 | 圆屏接入 2.4 GHz Wi-Fi，电脑与圆屏在可互访的同一局域网 |

安装工具通过 USB 更新 MicroPython 应用。请先确认引脚匹配、板上已有 MicroPython，且可进入串口 REPL。已有其他固件时，先用适合该板的工具备份。安装器支持原 Orbit Pad2 的启动脚本和没有 `main.py` 的干净环境，遇到未知的启动脚本会停止。板端需有 `ssl`、`deflate`、`esp32.NVS` 等模块。

## 首次运行

下载源码并解压，或克隆仓库。在项目根目录打开 PowerShell，安装依赖。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

用 USB 数据线连接圆屏，关闭占用该串口的其他工具。双击 **重新配网.cmd**，选实际串口，在本地窗口输入 Wi-Fi 名称及密码。也可以从 PowerShell 启动，下面的 `COM5` 是示例。

```powershell
.\wifi.ps1 -Port COM5
```

电脑有多张网卡时，可以用 `-ComputerIP` 指定圆屏能访问的电脑局域网 IPv4 地址。首次配对会在本机记录所选板的设备指纹，以后安装时核对。配网成功后监控程序自动启动，圆屏可改用独立电源供电。

## 日常使用

- **启动圆屏监控.cmd** 在后台启动电脑端。电脑重启后双击一次即可。**停止圆屏监控.cmd** 用于暂停服务。
- 刚配对时从当前活动的任务开始。之后的结束记录按轮次保留到你读完，重连也能补看。
- 「已完成」表示该轮执行正常结束。判断任务是否达到预期，请打开详情看最终回复。
- 如果提示「连接中断」，检查电脑端是否运行，以及两台设备能否通过局域网互访。同步使用 TCP 17432，设备发现使用 UDP 17432。黑屏时先检查供电和 Type-C 插头。

## 还原启动程序

在同一台电脑上停止监控，用 USB 接回已配对的圆屏，替换下面的示例串口后执行。

```powershell
.\.venv\Scripts\python.exe host\install.py --port COM5 --restore
```

还原会恢复安装前保留的 Orbit 启动脚本，或移除安装器在干净环境中创建的启动脚本。它会清除板上的监控配网项并解除本机的板卡绑定。这个操作不等同于恢复整片 Flash。

## 数据来源和兼容性

电脑端通过只读连接查询当前用户 `CODEX_HOME`（默认 `~/.codex`）的 `state_5.sqlite` 和 `thread_history_1.sqlite`。只列出未归档、本机用户发起的主聊天，忽略后台自动化和子代理。应用使用写入锁和近 120 秒的活动辅助判断运行状态，异常退出或等待输入时可能有短暂误差。Codex 更新数据表后，可能需要调整 [source.py](host/source.py)。

电脑负责排版，圆屏每两秒左右请求一次状态，界面变化时才传送压缩画面。USB 配对后通过 TLS 连接，一次支持一块屏幕。任务标题及回复会在这块屏幕上显示，程序会过滤部分常见敏感字段，无法识别所有隐私内容。电脑端的证书、配对信息、已读标记和连接日志保存在当前用户的 `%LOCALAPPDATA%\CodexRoundMonitor` 目录，依赖 Windows 用户环境。换电脑需重新配对。

## 测试与目录

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s host -p "test_*.py"
.\.venv\Scripts\python.exe tools\preview.py
```

测试使用模拟任务。预览脚本使用 Windows 的微软雅黑、Segoe UI 和 Consolas 字体。屏幕图来自实际的 [界面渲染器](host/display.py)。

- [device](device) 包含 MicroPython 启动脚本、显示和触摸驱动、Wi-Fi 重连逻辑。
- [host](host) 包含 Windows 数据源、交互、排版、配网和传输代码。
- [第三方说明](THIRD_PARTY_NOTICES.md) 记录屏幕初始化参数的来源。

开发机上已验证 Orbit Pad2 的显示、触摸、无线同步和断线重连。仓库版将本机专用的安装路径和板卡绑定改为首次配对设置，其他硬件版本需要按实际接线核对。
