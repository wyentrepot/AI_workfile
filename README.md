# CCO 分钟采集日志分析器

离线解析 CCO 串口日志，通过本地浏览器按任务和冻结周期展示配置状态、STA主动上报、CCO补抄、集中器上报及确认统计。

页面采用渐进展开：默认显示任务和周期摘要；异常表优先；点击周期、状态分组和表地址后逐层查看判断原因、处理过程与原始日志。全局长时间线不在主页面展示。

## 直接运行

要求 Python 3.9 或更高版本，不需要安装第三方依赖。

Linux：

```bash
chmod +x run_linux.sh
./run_linux.sh
```

Windows：双击 `run_windows.bat`。

浏览器通常会自动打开 `http://127.0.0.1:8765/`。在页面选择日志文件即可；日志只在本机处理。

也可以启动时直接指定日志：

```bash
./run_linux.sh /path/to/cco.log
run_windows.bat "D:\logs\cco.log"
```

## 命令行分析与导出

```bash
PYTHONPATH=src python3 -m mclt_analyzer analyze cco.log --json result.json --csv meters.csv
```

JSON 包含完整事件和原始日志行；CSV 是逐表状态汇总。

## 打包独立程序

独立可执行文件必须在目标操作系统上分别构建，PyInstaller 不支持从 Linux 直接交叉生成 Windows EXE。

- Linux：运行 `build_linux.sh`，产物为 `dist/mclt-log-analyzer`
- Windows：运行 `build_windows.bat`，产物为 `dist\mclt-log-analyzer.exe`

构建过程需要联网安装 PyInstaller；最终可执行文件运行时不需要 Python，也不需要联网。

## 状态口径

- 配置成功：CCO 收到 STA 的 `0x00E2` 回复，结果码为 0。
- 收到数据：CCO 收到 STA 主动上报，或 CCO 补抄收到有效回复。
- 集中器确认：CCO 发出 `AFN=06H/F230` 后收到序号匹配的确认帧。
- 主动上报与补抄分开统计，避免“最终采集成功”掩盖主动上报质量。
- 配置异常区分“CCO未下发”“已下发但STA无回复”和“STA明确回复失败”。
- 采集周期以“任务号 + 冻结时刻”收敛，每块表在每个周期独立判定。
- 日志解析问题单独展示原因、影响、协议恢复结果、关键原文和前后文，可一键复制。

解析结果始终保留源文件、行号、原始日志和关联可信度。无法唯一关联的事件不会强行归属，会显示在警告中。

## 项目结构

```text
src/mclt_analyzer/
  reader.py       时间戳和跨平台文件读取
  protocol.py     协议帧基础解析
  parser.py       日志事件提取与跨行聚合
  correlator.py   任务/表/冻结轮次状态关联
  models.py       领域模型和指标口径
  api.py          UI查询层
  server.py       仅监听本机的HTTP服务
  exporter.py     JSON/CSV导出
  web/            无外部网络依赖的前端
tests/            解析和端到端测试
```
