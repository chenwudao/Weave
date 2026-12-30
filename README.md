# Weave

[中文](#zh) · [English](#english)

Weave is a local-first AI project workspace. Follow a task from a source document to a hypothesis, an experiment and a saved result. Try the built-in forecasting example without a model key.

<a id="zh"></a>


Weave 是一个本地优先的 AI 项目工作区。它把项目对话、资料、任务分派、实验记录和交付文件放在一起。项目主对话负责澄清和验收，负责具体工作的功能 Bot 保留独立对话和结构化画布。暂停之后，可以从原对话、任务状态和已保存的产物继续。

科研是 Weave 的主要应用场景。可以从论文原文找到证据，在导图上连接证据与假设，把假设变成可验收的任务，再通过工程台记录实际运行和结果。产品需求、代码检查和数据分析也可以使用同一套项目与 Bot。

[安装与启动](#安装与启动) · [第一次使用](#第一次使用) · [项目和 Bot](#项目和-bot) · [科研应用](#科研应用) · [分类实验验收与恢复](#分类实验验收与恢复) · [常见问题](#常见问题)

**第一次试用可以跳过模型配置。** 启动后打开「示范项目 · 需求预测」，从一条预测假设追到七天的逐日误差，再回到证据导图看结论如何修订。[查看示例数据和计算方法](demo/api/showcase.py) · [核对预期结果](#核对示范项目的结果)

## 安装与启动

**环境**：Windows PowerShell 或 Linux Bash，Python **3.12**（仓库固定验证版本为 **3.12.6**）。使用下面的克隆命令、在项目里克隆代码仓库或查看 Git 信息时需要 Git。首次启动需要联网安装固定的 Python 依赖。运行工作区使用随依赖安装的 Web 运行时，无需安装 Node.js 或构建前端。

### Windows

在 PowerShell 中运行：

```powershell
py -3.12 --version
git clone --branch main https://github.com/chenwudao/Weave.git
Set-Location Weave
.\start.ps1
```

如果 `py -3.12 --version` 失败，但 `python --version` 显示 3.12，可以在仓库根目录直接运行 `python scripts/start.py`。若 PowerShell 的脚本策略阻止启动，也可以用 `py -3.12 scripts/start.py` 调用同一个启动器。

### Linux

```bash
python3.12 --version
git clone --branch main https://github.com/chenwudao/Weave.git
cd Weave
bash start.sh
```

启动器会创建 `.venv`、安装 [固定依赖](requirements-runtime.txt) 并打开本机浏览器。默认 Web 地址为 `http://127.0.0.1:8770`。如果浏览器没有自动打开，使用终端输出的完整登录链接。使用期间保留启动窗口，结束后按 `Ctrl+C`，或另开终端在仓库根目录执行 `--stop`。

| 参数 | 用途 |
| --- | --- |
| `--no-open` | 在终端输出本机登录链接，由用户打开。 |
| `--port 8780` | 改用 8780 作为 Web 端口。本机管理端口仍使用 8765。 |
| `--install-only` | 安装运行依赖。安装日志在 `.venv/weave-install.log`。 |
| `--stop` | 关闭此仓库启动的 Weave 服务。 |
| `--backup` / `--restore <备份.zip>` | 停止服务后备份或恢复，见[数据、访问与备份](#数据访问与备份)。 |

示例：Windows 运行 `.\start.ps1 --no-open --port 8780`，Linux 运行 `bash start.sh --no-open --port 8780`。

## 第一次使用

首次打开「使用指引」时，浮窗位于右上方。挡住输入框或画布时，按住「使用指引」方块拖到空白处，打开的面板会随它移动。也可以按 Tab 选中方块，再用方向键移动。刷新后会恢复你在此浏览器保存的位置。

### 没有模型密钥：先看示范项目

1. 如果首次启动弹出「配置模型 API」，点击「稍后配置」。然后在欢迎页或浮动的「使用指引」点击「打开示范项目」，进入「示范项目 · 需求预测」。
2. 打开示范项目的「聊天」，按顺序看数据整理、证据导图、假设、验收目标、实际对照记录和复盘。示范使用随仓库分发的合成数据，打开时无需 API Key 或模型调用。
3. 在「预测对照」工程台打开实验卡片，查看误差曲线和产物。也可以从项目对话右上角的「工具 → 空间存储」打开 `outputs/showcase-forecast.csv`。
4. 打开「证据总览」，通过画布左上角筛选聚合成员。也可用侧栏名称左侧的箭头展开来源 Bot。通过侧栏的「归档 Bot」查看一次性核对任务的历史与成果。

#### 核对示范项目的结果

这个例子检验「前三天的平均值会比昨天的需求量预测得更准」这一假设。前 6 天用于准备历史数据，第 7–13 天逐日评估，每次只用当天之前的信息。打开 CSV 后，先看第 7 天，再比较 7 天的平均绝对误差（MAE）。

| 预测方法 | 第 7 天预测值 | 第 7 天绝对误差 | 7 天 MAE | CSV 误差列 |
| --- | ---: | ---: | ---: | --- |
| 最近一天 | 14 | 6 | 2.43 | `last_day_error` |
| 前三天平均 | 13 | 7 | 2.67 | `average_3_error` |

第 7 天需求从 14 跃升到 20。第 8 天，三天平均仍受到跃升前两个低值的影响，预测约为 15.33，实际为 21。把 CSV 中的两列误差分别对 7 行取平均，即可核对工程台的结果。**这组样例不支持原假设。** 回到「预测假设」查看复盘，再从「证据导图」追溯它引用的数据和结论。以上数值仅用于检查内置合成样例。

### 配置模型：发起自己的任务

1. 在首次弹出的「配置模型 API」或设置里的「模型与 API」选择供应商，按界面提示保存 API Key，选择可用模型。首次配置可展开「第一次使用 API Key？」查看帮助。使用自定义供应商时，按对应供应商的文档填写接口地址和模型 ID，并在界面验证配置。
2. 通过左侧「工作区」旁的加号创建一个项目。按需在创建时或项目设置中关联本机资料目录。关联来源仍留在原路径，通过项目的只读来源入口访问。
3. 进入项目的「聊天」，先发一条范围清楚的消息。完成首次发送后，可在项目历史中打开该会话继续。试用示例：`先查看我关联的资料，列出可用文件和缺少的输入。本轮只做盘点。`
4. 想完整练一遍，可以在「使用指引」选择「开始科研快跑」，选取练习项目。每轮把示例提示词填入项目聊天，检查内容后自行发送，在同一对话答复澄清或审批。检查对应 Bot 的产出后再继续。进阶带练覆盖 Bot 聚合、归档、项目工具和设置。

可以暂缓配置模型，同时创建项目、查看示范和整理已有资料。运行助手对话、自动分派或实际发送「科研快跑」提示词时，需要已配置的可用模型。

**第一次跑闭环怎么选模型？** 选择能稳定调用工具的模型，在项目聊天输入框查看该模型提供的推理档位。先试低档；没有低档就保留模型默认。低档可能缩短单轮等待，但请以实际拿到带来源的笔记、可打开的文件和复盘结果为准。若多次漏掉交付项，回到原任务提高一档再试。浏览示范项目可以跳过这一步。

全局助手另有「助手设置 → 助手模型」，初始使用「智能选择」，也可以固定模型、推理强度和上下文窗口。项目聊天有自己的设置。权限、Bot 画布、项目记忆和自动化的初始行为见[使用指南中的默认设置](docs/Weave项目介绍与功能说明.md#常用功能和默认设置)。

## 项目和 Bot

| 入口 | 适合做什么 |
| --- | --- |
| 顶部「新对话」 | 打开全局助手，处理跨项目咨询和管理。请它执行项目工作时，明确说出目标项目，由它按当前权限向项目主对话转交。点击助手头像可找到人设与全局记忆。 |
| 项目「聊天」 | 提供资料、说明任务、确认范围、答复提问和核对交付。简单查询可以直接在此完成，实际执行由项目主对话协调功能 Bot。 |
| 项目行「＋」 | 手动选择范式、命名 Bot。也可在项目聊天里说明所需职责，请主对话复用现有 Bot 或按需创建。 |
| Bot 的对话与画布 | 检查该 Bot 的工作进展、来源、草稿、正式卡片和交付文件。点击画布上方的 Bot 名称可查看职责和模型继承设置。 |

项目主对话和同项目的 Bot 可使用共享的项目资料、规则、决定与成果。每个 Bot 有自己的对话和一种主画布排布。输入框中键入 `@`，可从有权访问的候选里选发言者、会话、资料或任务。键入 `/` 可查看当前入口支持的导航和指令。

| 内置范式 | 适合记录 | 示例 |
| --- | --- | --- |
| **目标** | 子任务、前置依赖、截止时间和验收条件 | 给复现实验设定数据切分、必须提交的输出和停止条件。 |
| **笔记** | 文献摘录、来源位置、资料目录和时间线 | 为每条关键论断保留 PDF 页码、DOI 或项目来源。 |
| **思维导图** | 观察、推断、支持或反驳、验证依赖 | 从假设节点回查原始证据，区分已核对关系与待证实关系。 |
| **点子** | 假设、反例、验证方案与实测结论 | 记录在什么条件下候选方法可能优于基线，以及怎样证伪。 |
| **工程台** | 执行状态、命令、日志、指标、曲线与产物 | 在获准后执行对照脚本，登记真实指标和逐样本输出。 |

一个项目可以有多个同范式 Bot，也可在创建面板的「项目扩展范式」为项目定义字段和排布，例如数据集许可台账。持续承担相近职责的同范式 Bot 可以聚合到一个长期 Bot 下，成员来源、对话和成果仍可查询。符合归档条件的临时 Bot 在完成交付后可自动归档，历史可从「归档 Bot」打开或恢复。

### 分派、审批与交付

- **发起任务。** 在项目聊天说清目标、指定资料、允许的操作、交付文件和验收方式。若出现提问卡，选择选项或补充答案。中途要扩大范围时，回到项目聊天确认。
- **跟踪执行。** 打开项目对话上方的「项目任务」，查看实际承接 Bot、状态、依赖和阻塞原因。独立任务可并行，有依赖的任务等待已验收的前置成果。侧栏蓝点表示进行中，绿点表示有未查看的完成状态，红点表示失败。
- **核对输出。** 从 Bot 画布检查卡片、来源和草稿状态。可预览的 CSV/TSV 可用于绘制折线、柱状或散点图。生成文件写入项目的 `outputs/`，可在「工具 → 空间存储」中打开。「项目文件变更」记录文件的新增、修改和删除，识别到的代码仓库可在 Git 面板查看。
- **继续同一个任务。** 从 Bot 对话中的分派记录选择「跟进任务」，或回到原发起对话补充条件。遇到明确阻塞时先处理缺少的资料、权限或运行环境，再继续。访问模式与审批决定本轮可用的文件和命令能力。

## 科研应用

在项目聊天里提出研究问题即可开始。科研工作流使用内置技能引导调研、组织证据、形成假设、制定目标、运行和复盘。关键条件缺失或需要选择方向时，在提问卡选择下一步，也可以填写自己的方案。若只想看一个例子，可以在提问中明确本轮范围。

下面是一条可直接照做的流程。将示例里的论文、数据和脚本换成自己的项目材料，每轮核对结果后继续。

| 阶段 | 可以在项目聊天里这样说 | 到哪里验收 |
| --- | --- | --- |
| 找到可核查证据 | 「请笔记 Bot 对照这两份 PDF，列出三条方法差异，附文件名和页码。把仅从摘要或元数据得到的信息单独标明。」 | 笔记卡片的来源与对应 PDF 原文。 |
| 组织证据与假设 | 「请把已核对的笔记交给思维导图 Bot，标明哪些证据支持、反驳或尚不足。再请点子 Bot 写一条可证伪的假设。」 | 导图连接及来源，点子卡片的验证条件。 |
| 确定验收条件 | 「请目标 Bot 写出基线、数据切分、主指标、样本数、输出路径和停止条件。本轮只保存计划，等我确认后再运行。」 | 目标卡片及项目主对话的确认记录。 |
| 运行并核对 | 「现在批准按确认的范围运行。请工程台登记真实命令、日志和指标，把逐样本结果保存到 `outputs/`，并报告任何阻塞。」 | 工程台的运行记录、实际文件及「项目任务」的交付状态。 |
| 复盘 | 「根据实际产物更新目标、点子和证据导图，说明结果在哪些条件下支持假设，哪些还需要验证。」 | 来自真实产物的引用、适用范围和后续待办。 |

论文搜索支持 Crossref、OpenAlex、arXiv 和 Europe PMC，默认检索 Crossref 与 OpenAlex。可通过 `OPENALEX_API_KEY` 为启动进程配置 OpenAlex。索引命中适合定位论文，核查具体论断时请打开对应版本的原文。可从项目中逐页读取有文本层的 PDF，扫描件可先做 OCR。论文、新闻和仓库的动态订阅，以及定时任务，依赖本机服务运行。

## 分类实验验收与恢复

在项目内准备参考标签文件，并在分派前告诉项目主对话参考路径、预测输出路径和最低准确率：

| 文件 | 示例路径 | 必需 CSV 列 |
| --- | --- | --- |
| 参考标签 | `labels.csv`（项目内，`outputs/` 之外） | `id,label` |
| 本次运行生成并登记的预测 | `outputs/predictions.csv` | `id,prediction` |

示例提示词：

> 我批准按以下范围运行分类脚本。请交给工程台执行。参考标签是项目根目录的 `labels.csv`，预测保存并登记为 `outputs/predictions.csv`，最低准确率 0.90。请按样本 ID 独立验收，报告正确数、总数和准确率。若发现漏行、重复 ID 或参考标签发生变化，请说明阻塞原因。

参考标签和预测都使用 UTF-8 CSV，样本 ID 唯一，两份文件的 ID 集合须一致。每个文件上限 8 MiB、10 万行。分派时冻结参考标签的 SHA-256，验收时核对本次运行登记的文件，按 ID 比较标签并重算准确率。

如果运行已经产出文件，但原任务在交付前中断，请在原项目对话要求继续同一项任务，并明确输入、输出和验收阈值是否变化。已有通过验收且哈希仍匹配的检查点可复用。文件变动或缺少可验证产物时，以系统报告的阻塞或重跑结果为准。修改参考标签或指标门槛时，先确认新的验收协议。实现细节见 [独立验收模块](demo/api/experiment_acceptance.py)。

## 数据、访问与备份

| 内容 | 默认位置 |
| --- | --- |
| 工作区数据库 | `demo/.local/workspace.sqlite3` |
| 项目目录和交付文件 | `demo/.local/projects/<project_id>/`，交付文件在其 `outputs/` 下 |
| 全局助手工作目录 | `demo/.local/web-global/` |
| Windows 原生 Web 会话与设置 | `%LOCALAPPDATA%\LabWeave\web\<数据目录标识>` |
| Linux 原生 Web 会话与设置 | `${XDG_STATE_HOME:-$HOME/.local/state}/LabWeave/web/<数据目录标识>` |
| 早期 SDK 会话与备份 | `demo/.local/dsh-home/`、`demo/backups/` |

项目改名后仍使用原目录 ID。关联到项目的外部目录留在原位置，需要单独管理。项目数据存放在本机，启用在线模型、论文检索或仓库克隆时，相关请求由对应外部服务处理。系统命令的权限和隔离依赖当前会话设置及操作系统后端。

先停止 Weave，再执行备份。备份命令会打印 ZIP 路径。恢复时，从 `demo/backups/` 选择备份，只传 ZIP 文件名。若备份移到了其他位置，先把它复制回 `demo/backups/`。恢复前会生成回滚备份。带原生会话的备份应在原数据目录恢复，因为会话中包含绝对工作目录。模型凭据和外部关联目录请单独管理。

```powershell
.\start.ps1 --stop
.\start.ps1 --backup
# 将示例文件名换成实际备份文件名
.\start.ps1 --restore 'backup.zip'
```

```bash
bash start.sh --stop
bash start.sh --backup
# 将示例文件名换成实际备份文件名
bash start.sh --restore backup.zip
```

## 常见问题

| 遇到的问题 | 怎么处理 |
| --- | --- |
| 找不到 Python 或版本不符 | 检查 `py -3.12 --version` 或 `python3.12 --version`，安装 Python 3.12 后重新执行启动命令。 |
| 首次依赖安装失败 | 打开 `.venv/weave-install.log` 找到具体安装错误，检查网络与软件包源后重新运行启动命令。 |
| 浏览器未打开，或 Web 端口被占用 | 用 `--no-open` 获取完整登录链接。若 8770 被占用，增加 `--port 8780`。若提示 8765 被占用，先停止占用该管理端口的服务。 |
| 对话提示模型不可用、密钥不正确或额度不足 | 在「模型与 API」检查供应商、模型 ID、接口地址和账户额度。修正或切换到可用模型后，从原对话重试。可以同时使用免密钥示范。 |
| Bot 显示待核验、失败或阻塞 | 打开「项目任务」查看前置依赖和实际阻塞原因，再到 Bot 对话核对执行记录。需要命令或写入权限时，在项目对话处理对应审批。 |
| 找不到输出文件 | 从项目聊天打开「工具 → 空间存储」，并核对 Bot 的交付是否引用了当前项目 `outputs/` 下实际生成的文件。 |
| 本地 PDF 没提取出内容 | 检查 PDF 是否有可选取的文本层。扫描件先做 OCR，再导入文本可提取的 PDF。 |

## 技术架构

Weave 使用固定版 DSH SDK/runtime `0.2.2rc2`。浏览器使用原生 Web 和 Weave 插件，Python 服务持久化项目、任务、证据与产物，后台 SDK 通过带项目作用域的 MCP 使用相同的工具契约。

```mermaid
flowchart LR
    Web["浏览器和 Weave 插件"] --> Host["DSH 宿主"]
    Host --> Service["本机 Python 服务"]
    SDK["后台 SDK 工作进程"] -->|带作用域的 MCP| Service
    Service --> SQLite[("项目与任务记录")]
    Service --> Files["本机项目文件"]
```

## 验证

在仓库根目录安装运行依赖后执行 Python 测试。Node.js **24** 与锁定的 Playwright 用于开发和浏览器集成测试。

```powershell
.\start.ps1 --install-only
.\.venv\Scripts\python.exe -m unittest discover -s tests
npm ci
.\.venv\Scripts\python.exe tests/integration_showcase.py
```

```bash
bash start.sh --install-only
.venv/bin/python -m unittest discover -s tests
npm ci
npx playwright install chromium
PLAYWRIGHT_CHANNEL=chromium .venv/bin/python tests/integration_showcase.py
```

Windows 浏览器测试默认使用 Edge。使用 Node 24 可从仓库根目录运行 `node --test tests/test_*.cjs` 执行宿主逻辑测试。更多入口见 [DSH 运行时验收](docs/dsh-runtime-validation.md)，包括 [Bot 分派浏览器验证](tests/integration_bot_delegation.py) 和 [科研验收案例](tests/research_case.py)。

## 进一步阅读

- [Weave 使用指南](docs/Weave项目介绍与功能说明.md)
- [Bot、项目上下文与任务交付](docs/Bot与项目上下文需求.md)
- [功能 Bot 与项目执行](docs/功能Bot与项目代码沙盒设计.md)
- [原生 Web、使用指引与示范项目实现](docs/DSH前端适配路线.md)
- [开发基线与接口地图](docs/开发基线与接口地图.md)


<a id="english"></a>

## English

[Launcher](scripts/start.py) · [Forecast example](demo/api/showcase.py) · [Acceptance checks](demo/api/experiment_acceptance.py) · [Runtime tests](docs/dsh-runtime-validation.md)

### Start locally

Use Git and Python 3.12. The project pins 3.12.6 for validation. The first launch downloads [the runtime dependencies](requirements-runtime.txt) into `.venv` and opens the browser. The bundled runtime serves the interface, so normal use requires no Node.js build.

**Windows PowerShell**

```powershell
py -3.12 --version
git clone --branch main https://github.com/chenwudao/Weave.git
Set-Location Weave
.\start.ps1
```

If the PowerShell launcher is unavailable, run `py -3.12 scripts/start.py` from the repository root.

**Linux Bash**

```bash
python3.12 --version
git clone --branch main https://github.com/chenwudao/Weave.git
cd Weave
bash start.sh
```

Keep the launch terminal open. The default address is `http://127.0.0.1:8770`. Use the full login link printed in the terminal if the browser does not open automatically. Pass `--no-open` to print the link, `--port 8780` to choose another web port or `--install-only` to prepare the environment. Stop this instance with Ctrl+C or the launcher's `--stop` option.

### Check a forecast without a model key

1. Choose **稍后配置** to defer model setup. Select **打开示范项目** in the welcome screen or floating guide. Open **示范项目 · 需求预测**.
2. Read the hypothesis in the project chat. Does the average of the previous three days forecast demand better than yesterday’s value?
3. Open **预测对照** to view the experiment. Find `outputs/showcase-forecast.csv` through **工具 → 空间存储**. The first six days provide history, and days 7–13 are scored using only earlier observations.
4. On day 7, actual demand was 20. Check that the two forecasts and absolute errors match the table, then average each error column over the seven evaluated days.

| Predictor | Day 7 forecast | Day 7 absolute error | Seven-day MAE | CSV column |
| --- | ---: | ---: | ---: | --- |
| Previous day | 14 | 6 | 2.43 | `last_day_error` |
| Previous three days | 13 | 7 | 2.67 | `average_3_error` |

The previous day performed better on this synthetic series. Follow the result back to the hypothesis and evidence map to see how the conclusion changed. To start new assistant conversations and delegate work, configure a provider and model in **模型与 API**.

### Work with project Bots

The global assistant handles navigation and coordination. The project conversation defines tasks, assigns work and checks results. Each Bot has its own conversation and one primary canvas. Project members share sources, rules and confirmed decisions within that project.

| Canvas | Example |
| --- | --- |
| Goals | Define inputs, dependencies, deadlines and acceptance criteria. |
| Notes | Save an excerpt with a page number and source. |
| Mind map | Trace evidence that supports or challenges a claim. |
| Ideas | Record a testable hypothesis and possible counterexamples. |
| Engineering | Inspect commands, logs, metrics and output files. |

In project chat, specify the inputs, permitted actions, deliverables and acceptance criteria. Ask the project to reuse a suitable Bot or create one as needed. Open **项目任务** to inspect the actual assignee and blockers. Independent tasks can run together. Dependent tasks wait for accepted inputs. Follow up in the original conversation to resume an interrupted task.

### Verify an experiment

For classification, provide a UTF-8 reference CSV with `id,label` outside `outputs/`. Ask the engineering Bot to register a new `outputs/predictions.csv` with `id,prediction`. Set the required accuracy before dispatch. IDs must be unique and match across files. Each file is limited to 8 MiB and 100,000 rows.

The [acceptance module](demo/api/experiment_acceptance.py) records the reference digest and recomputes accuracy by ID. If inputs or the acceptance threshold change, agree on the new conditions before resuming. The workspace can reuse an accepted checkpoint while its files still match.

### Local data and backups

Project state lives in `demo/.local/workspace.sqlite3`. Generated files live under `demo/.local/projects/<project_id>/outputs/`. External directories and provider credentials need separate backups. An online model, literature search or repository clone sends requests to the corresponding service.

Stop Weave before taking a backup. On Linux, run `bash start.sh --stop` followed by `bash start.sh --backup`. On Windows, use `.\start.ps1 --stop` and `.\start.ps1 --backup`. The launcher prints the ZIP path. To restore, place the archive in `demo/backups/` and pass only its filename to `--restore`. Restore native sessions to the original data location because they can contain absolute paths.

### Development checks

Use Node.js 24 and the locked Playwright dependencies for browser integration tests. For Linux, run the following from the repository root.

```bash
bash start.sh --install-only
.venv/bin/python -m unittest discover -s tests
npm ci
npx playwright install chromium
PLAYWRIGHT_CHANNEL=chromium .venv/bin/python tests/integration_showcase.py
```

On Windows the browser tests use Edge by default. See [the user guide](docs/Weave项目介绍与功能说明.md), [delegation test](tests/integration_bot_delegation.py) and [research example](tests/research_case.py) for additional checks.

[返回中文](#zh)
