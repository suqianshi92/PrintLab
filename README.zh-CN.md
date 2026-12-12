# PrintLab

[English](README.md) · 简体中文

把一个想法，接着做成一件拿得起来的东西。

PrintLab 是阿方（Eric）在 E41 视频中使用的 3D 打印工作台与协作流程，面向 **Mac / Windows + Codex + 拓竹打印机**。你描述需求，Codex 协助选外形、建立模型、比较切片，再把版本、材料、打印记录和实物反馈保存在同一个工作空间。

## 此 fork 的 Linux 服务器适配

新增 Docker 工作台、独立数据目录、浏览器 CAD 查看、官方 Bambu Studio 切片接口和内部 Bambuddy 接入。部署方式见 [Linux 服务器说明](docs/LINUX_SERVER.md) 与 [三服务 Compose](compose.linux.yaml)。保留上游 Mac/Windows 入口；离线建模和切片验证不等同于实机发送验证。

## 看视频了解 PrintLab

[![当 ChatGPT 接上 3D 打印机——阿方的 PrintLab 演示（中文）](https://i.ytimg.com/vi/q7G8J5Tz0aQ/hqdefault.jpg)](https://www.youtube.com/watch?v=q7G8J5Tz0aQ)

[在 YouTube 观看](https://www.youtube.com/watch?v=q7G8J5Tz0aQ) · [在 B 站观看 · 阿方EricFang](https://www.bilibili.com/video/BV1r1W26hEHg/)

阿方 EricFang：《当 ChatGPT 接上 3D 打印机……》。视频语言：中文。当前发送支持范围以本页和打印指南为准。

> **致谢与项目分工**：感谢 [Text-to-CAD](https://github.com/earthtojake/text-to-cad) 提供 CAD 建模与查看工具、[Bambuddy](https://github.com/maziggy/bambuddy) 提供打印机状态、耗材与打印记录管理，以及 [Bambu Studio](https://github.com/bambulab/BambuStudio) 提供切片与官方发送能力。PrintLab 的原创部分是工作台、协作流程和适配接口；这些第三方工具由各自作者维护，从原项目独立安装并遵循各自许可。完整来源与许可见 [第三方说明](docs/DEPENDENCIES.md)。

## 从这里开始

首次启动后打开**项目图册**，你会看到空的项目列表，打印机也处于未配置状态。

把仓库链接和下面这段话发给具有本机终端、文件读写能力的 Codex 或其他 Agent。

> 请安装 https://github.com/AFangTeam/PrintLab 并按仓库的 Agent 指南配置好我的工作台和团队。

<details>
<summary>给 Agent 的安装与验收说明</summary>

先读 AGENTS.md 和[上手指南](docs/AGENT_START.md)，在同一个长期工作空间启动并验证工作台，建立共享资料的 Sarah 和 Mike。按[入门协议](docs/ONBOARDING.md)处理宿主限制、用户授权和角色读回，交代工作空间、工作台地址、角色入口、验证结果与下一步。安装不包含打印授权。

</details>

仓库内提供原创 [PrintLab Skill](.agents/skills/printlab/SKILL.md)。支持仓库 `.agents/skills` 的 Agent 可在此工作空间加载；其他宿主按自身技能安装规则安装该目录，技能仍需指向实际工作台。首次设备信息按 [配置访谈](docs/FIRST_RUN.md) 收集。

观众的聊天、网页操作与分工示例见 [交互指南](docs/GETTING_STARTED.md)。Agent 的执行步骤与完成标准见 [接手指南](docs/AGENT_START.md)。

想自己安装，可以使用 Python 3.11+ 与 Node.js 22+，在终端执行以下命令。

```bash
git clone https://github.com/AFangTeam/PrintLab.git
cd PrintLab
bash scripts/setup.sh
bash scripts/start.sh
```

打开 <http://127.0.0.1:8018>。安装程序生成空工作空间与本机配置，重复运行会保留已有配置。系统 Python 版本较旧时，用 `PRINTLAB_PYTHON=/你的/python3路径 bash scripts/setup.sh` 指定解释器。详细步骤见 [安装指南](docs/SETUP.md)。

也可以从 [Release](https://github.com/AFangTeam/PrintLab/releases/latest) 下载 `PrintLab.zip`。解压得到 `PrintLab/` 文件夹，在 Codex 中打开，或执行以下命令。

```bash
curl -fL -o PrintLab.zip https://github.com/AFangTeam/PrintLab/releases/latest/download/PrintLab.zip
unzip PrintLab.zip
cd PrintLab
bash scripts/setup.sh
bash scripts/start.sh
```

Windows 用户在 PowerShell 中运行以下命令。安装 Python 3.11+ 和 Node.js 22+ 后，打开仓库目录。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Windows 的工具路径、验证命令和官方 Studio 交接见 [Windows 指南](docs/WINDOWS.md)。

工作台界面目前为中文。默认首页、安装和核心 Agent 协作说明采用英文，部分深入指南及项目模板仍为中文；Agent 可以按你的语言偏好解释。详见 [语言范围](docs/LANGUAGE.md)。

## v0.7.0 设计配色

打开已有项目，或点「新想法 → 创建项目」。进入「设计配色」，在 3D 模型上点部件，再点色块。可以比较几套方案、保存和确认配色。还没连接库存也能用 12 个参考色试搭。

建模前，Agent 就能通过 [MCP 或命令行](docs/DESIGN_COLORS.md)规划分件、提出配色。后续修改会保留已确认的方案。单个网格只支持整体换色。确认配色只保存设计，不会改写已有 3MF 或启动打印。[升级已有工作台](docs/UPGRADING.md#design-colors-in-v070)

## 这支队伍怎样配合

- **Sarah · 3D 打印顾问** 了解你的设备、材料和常见故障，帮助核对配件与耗材。购物清单可以跨项目汇总。实际加购物车由你授权后，交给具备浏览器操作能力的 Codex 完成。
- **Mike · 工作流设计师** 维护工具连接、工作台和共用规则，处理安装、版本、接口与流程问题。
- **任务小组 · 作品名称** 每件作品开一个对话，保存需求、选图、源模型、切片与反馈，后续会话接着同一项目继续。

角色可直接从 [角色提示词](docs/ROLES.md) 复制。工作台通过文件和命令向 Codex 提供上下文，具体模型与工具能力取决于使用者当前安装的 Codex 环境。

## 工作台里有什么

- 在项目图册查看模型和设计版本。打开项目，点击 **删除项目**，核对名称和编号后点 **永久删除**。工作台会清理本地项目文件夹、待打印条目和该项目的购物需求。
- Bambuddy 提供的设备、材料与已捕获打印历史。
- 灵感收藏、个人偏好和每轮选图记录。
- 跨项目配件清单、库存与采购记录。
- 已准备的打印包、材料映射、时间和用量，以及绑定具体任务的确认与回执。

## 历史与收藏的同步范围

当前发布版汇总 Bambuddy 已捕获的打印记录，并展示本地维护的灵感收藏。安装前的 Bambu Cloud 历史和 MakerWorld 账号收藏导入已排除在本轮开发范围外。需要保留 Handy、云打印和账号收藏的使用者，应在安装时明确这些需求，按同步排查核对已有功能。

已有档案缺图时，可用 `printlab history-recover` 从 Mac Studio 缓存或明确绑定的本地 PNG / 3MF 恢复。

[模型预览恢复](docs/PREVIEW_RECOVERY.md) · [历史与收藏来源说明](docs/SYNC_TROUBLESHOOTING.md)

## 从需求到实物

描述用途与尺寸 → 选外形 → 确认三视图 → 实际 CAD → 对照修改 → 配色与材料 → 切片比较 → 确认这一版打印 → 实物反馈。

新外形默认先选单张方案，再从同一方案的四套三视图中选一套。小改动按影响范围处理，已有决定接续使用。Text-to-CAD 提供建模和查看能力，尺寸、接口和实际装配仍逐项检查。完整步骤在 [工作流](Context/workflow.md)。

## 支持范围

v0.4.3 新增只读 `dispatch-plan`，先判断机型和供料方式，再建议所需权限。已适配的 A1、A1 mini、P1S、X1 Carbon AMS 组合优先评估 Bambuddy 队列，Mac 与 Windows 共用该通道；真实设备接收仍需现场验证。用户拒绝权限、需要保留云功能或本版未适配时，走官方 Studio 后备，必要时交接人工发送。**A1 无 AMS / Ext 的 PrintLab 自动发送尚未适配。** 发送结果未知时先对账，不能换通道重发。

Mac 使用 macOS 14+，推荐 Apple Silicon。Windows 提供原生 PowerShell 安装、命令行与浏览器工作台。通用工作台可独立启动，设备状态与历史依赖单独安装的 Bambuddy。Mac 自动发送助手对应 **X2D、中文 Bambu Studio 02.08.02.61、0.4 mm、单主料 AMS、左主喷嘴、纹理 PEI 单盘**。其他机型、软件版本和多材料路线需要 Codex 按现场情况核对，详见 [兼容性与打印](docs/PRINTING.md)。

本仓库提供工作台源码、原创流程文档、角色提示词和空项目模板。第三方项目、模型权重、Bambu 软件和插件从各自官方来源独立获取。你自己的作品保存在本机 `Project/`。第三方来源及职责见 [依赖说明](docs/DEPENDENCIES.md)。

## 开发与验证

```bash
Runtime/venv/bin/python scripts/verify_onboarding.py
Runtime/venv/bin/python -m pytest Harness/tests -q
node --test Harness/tests/native-inspection.test.mjs
cd Harness/studio && npm run build
```

测试使用临时工作空间与合成设备。已安装设备的只读检查需显式设置 `PRINTLAB_LIVE_TEST=1`。发布版验证记录见 [验证说明](docs/VERIFICATION.md)。

## 使用许可与署名

PrintLab 原创源码和文档采用 **PolyForm Noncommercial 1.0.0**。允许在许可规定的非商业用途下使用、修改和再发布，再发布须附上许可及 `NOTICE.txt` 中的署名声明。商业用途需要另行取得 AFangTeam 授权。

原作者为 **AFangTeam / 阿方（Eric）**，项目地址为 <https://github.com/AFangTeam/PrintLab>。许可全文见 [LICENSE.md](LICENSE.md)，署名要求见 [NOTICE.txt](NOTICE.txt)。独立安装的第三方软件遵循各自的许可。

当前机型与验证边界见 [支持范围](docs/MACHINE_SUPPORT.md)，发送与接续故障见 [排障指南](docs/TROUBLESHOOTING.md)。

## v0.6.1 · Studio 窗口恢复

如果 macOS 的 Computer Use 找不到 Bambu Studio，请按[窗口诊断与恢复指南](docs/STUDIO_COMPUTER_USE.md)操作。助手能报告隐藏窗口和辅助功能读取错误，并等待预览加载完成。A1 外挂料和未经验证的 Studio 版本仍不支持自动发送。

## v0.6.0 流程更新

按需求选择尺寸驱动 CAD、外观设计或现成模型导入三条流程。`archive-models` 保留并去重归档原件，`ingest-model` 导入几何并建立受控版本与真实预览；可选先验证功能接口再做外观。跨打印机适用的经验随项目发布，个人偏好、库存、打印记录与凭据留在本地。

Studio 诊断与已批准发送共用工作台适配器。已独立安装的 X2D 原生适配器也可接入工作台；这不会安装适配器、切换设备模式或扩大硬件支持。详见[流程及迁移说明](docs/WORKFLOW_SYNC.md)。
