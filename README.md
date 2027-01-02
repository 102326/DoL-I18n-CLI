# DoL I18n CLI

**v0.2.0 离线 CLI** · [安装、升级与首次迁移](docs/SHARE.md)。需要 Python 3.9+。本版交付命令行工具，语义工作台仍为研究样例。
维护者可在仓库根运行 `python -B tools/bundle.py --share dist`，输出目录中须无同名 ZIP。既有研究批次仍按原版本与输入复现，升级会改变批次指纹。

## 唤醒速查 · 自用，暂停主动扩张

仅在社区包缺失、明显滞后或有具体模块要自己维护时重启。暂不推进 V0.18、公开 1.0、AI 或新运行时。
固定基线为 dev 的 `c672f51`（V0.17），0.5.12.13 旧包 → 0.5.13.8 Thalia / Loader 2.102.0，交付用 TypeB。
先读 [V0.17 记录](docs/SEMANTIC-V17.md) 和本机 `work/V17-DECISION.md`。新任务按 [Windows 指南](docs/WINDOWS.md) 准备独立配置、两版源码和编译 HTML、旧包，核对摘要并指定新输出目录。

在仓库根目录执行。下列路径为示例，第三步前先复制本批审核表并完成人工决定。

```powershell
.\dol-i18n.cmd doctor -c .\work\pair.json
.\dol-i18n.cmd run -c .\work\pair.json
.\dol-i18n.cmd build -c .\work\pair.json --review .\work\review.csv
```

工作台模拟决定不算正式批准。未决项先审，不用试验包代替普通包。换版本后独立核对实载、人物调用及检索。
复现旧工作台前先按本机 `work/HISTORY-V17.md` 恢复 v10/cache。原件和归档不随 Git 分发。


[V0.17 连续审核](docs/SEMANTIC-V17.md) 支持快捷键、自动前进和按位置计数。已查清 V0.16 两组共用的宿主资源缺失。

[V0.16 五类显示字段工作台](docs/SEMANTIC-V16.md) 已验证 11 处普通构建与游戏读回，宿主无错误验收仍未通过。

[V0.15 单位置编辑与普通构建](docs/SEMANTIC-V15.md) 可修改中文正文，例外单独审核，仍为隔离模拟。

[V0.14 人物译稿审核工作台](docs/SEMANTIC-V14.md) 支持筛选、合并复核、进度恢复与隔离普通构建。

[V0.13 代码审核页试用](docs/SEMANTIC-V13.md) 对照组表与并排上下文，支持模拟确认、暂缓和撤回。

[V0.12 纯代码分组与跨版复核](docs/SEMANTIC-V12.md) 记录模拟批量确认与上下文变化后的退回。

[V0.11 两版提取对照与审核分流](docs/SEMANTIC-V11.md) 记录新增草稿、漏项与代码分组边界。

[V0.10 完整工程的模块预览与 Widget 复核](docs/SEMANTIC-V10.md) 仅用于隔离试装，模拟决定不会转为正式批准。

[V0.5 增量审核工作流（研究入口）](docs/SEMANTIC-V05.md) 可用小表接续审核，查看语义目录差异并在构建后回读 TypeB 包。

离线比较两版 Twee 与 JavaScript 源码，核对旧译文，导出审核表，使用本地 ModI18N 原包制作测试副本。优先按文件选样。已在 Windows 隔离环境核对 0.5.12.11 → 0.5.12.13 的一次试装与冷热诊断，适用范围见[开发路线与验收](docs/ROADMAP.md)。

**仓库只包含工具与自造中性样例。** 输入、译文、审核记录和构建产物都只留在本机。请在仓库之外或忽略的目录中放置真实资料。项目不会联网、启动游戏或执行输入包的脚本。

[工程架构](docs/ARCHITECTURE.md) · [开发路线](docs/ROADMAP.md) · [Windows 首次接入指南](docs/WINDOWS.md) · [macOS 离线开发](docs/MAC.md) · [中性实测记录](docs/P0.md) · [输入、审核与验收说明](docs/CONTRACT.md) · [第三方工具与许可](NOTICE.md)

**维护独立模块时**，见 [开局模块的普通构建与回退](docs/M3-MODULE.md)。接续审核要带回累计表，单独使用 `--resume` 只恢复分析。独立模块包不能覆盖已有整包。

**已有两版项目时，用开发分支的 `review --focus changes` 先找增量。** [增量汉化操作与实测](docs/INCREMENTAL.md)介绍了如何带回同一次升级的已审决定、只翻链接标题、处理余项和复验试装包。两版实测筛出 117 个增量位置，其中 69 个有显示正文或按钮。另补选开局等位置后，166 行有 31 行可预填。尚未完成整包汉化。

**接着翻剩余文案时，用 `review --assist --limit 20 --review 上轮累计表.csv`。** [翻译辅助指南](docs/ASSIST.md)介绍了如何查译文出处、保留宏和变量、复查动态英文并接续下一批。

**有中文参考、但旧译改动了动态内容时，试用 `review --assist drafts --limit 12`。** [离线批量译稿与实测](docs/DRAFTS.md)介绍了如何把编号交给翻译者或 AI，用 `--answers` 回收建议，再人工核稿。工具不调用模型，接收译稿不会增加已批准条数。

**好几句都缺人称、冒出英文时，先看 `review --assist pronouns`。** [共享人物输出与 48 句复核](docs/SHARED-OUTPUTS.md)列出按分支确认的办法。旧中文可以保留，只让译者补编号、调整必要的语序。共享建议影响多处用词，留空沿用原值。

**“他拿起他的帽子”想写成“他拿起帽子”时，先核对帽子归谁。** [中文省略与人物归属](docs/ELISION.md)说明怎样用 `⟦2省⟧` 保留原调用、核对首次介绍，并在跨人物时留下必要的物主。需要逐句确认。

[Windows 实测与复查步骤](docs/WINDOWS-HANDOFF-2026-12-29.md#开局与设置导航)保留了前一轮开局和设置导航的 32 项审核、互动与回退记录。

[选样与审核验证记录](docs/SAMPLE-TESTS.md) 包含可直接复跑的中性示例。开发版 `0.2.0.dev0` 增加了文件选样、段落差异、跨批参考和本机实测笔记。

## Windows 小样本接入

在两版各选一个文件。将下面的 `a/menu.twee` 换成相对 `game/` 的路径。使用 Python 3.9+。

```powershell
.\dol-i18n.cmd sample -c .\work\pair.json --old 'D:\I18n\old' --new 'D:\I18n\new' --file 'a/menu.twee'
.\dol-i18n.cmd report -c .\work\pair.json
.\dol-i18n.cmd review -c .\work\pair.json --focus 'a/menu.twee'
```

只做源码对账可先到这里。若材料齐备，参照 [Windows 小样本步骤](docs/WINDOWS.md) 直接用带选样参数的 `prepare` 开始。局部项目只能生成试验包，构建需要新版编译 HTML 核对目标。已有范围保存在配置里，抽样审核表仅用于处理选中范围内的部分待审行。

`--focus` 使用 `dev` 分支工具，旧版本可先查 `review --help`。只审部分行时可指定 `--focus 'a/menu.twee:15-36'`。编辑导出的 CSV 后，需显式传入 `--review` 才会采用决定。见[按新版位置审核](docs/CONTRACT.md#按新版位置审核)。

已有分析目录时可以跳过首次接入。`inspect-undies --baseline` 列出[混排行复测清单](docs/WINDOWS.md#分槽检查)。同一组输入已有两份分析时，用 [compare-runs](docs/WINDOWS.md#对照两份已有分析) 逐条核对自动处理的增减和改写。两个命令只读指定批次，无需原包、源码或浏览器。

## 已有完整输入时的其他用法

以下命令会分析所给源码根目录内的全部支持文件。局部实验请使用上方选样入口。

下载 [源码 ZIP](https://github.com/102326/DoL-I18n-CLI/archive/refs/heads/main.zip) 并解压。需要 Python 3.9+。在包含 `dol-i18n.cmd` 的目录打开 PowerShell，替换下方的三条路径。

```powershell
.\dol-i18n.cmd prepare --old 'D:\I18n\old' --new 'D:\I18n\new' --mod 'D:\I18n\old.mod.zip'
```

若有两版对应的未压缩编译 HTML，建议首次准备就加上 `--old-host 'D:\I18n\old.html' --new-host 'D:\I18n\new.html'`。旧版 HTML 用于核实旧包的 TypeB 位置，新版用于确定输出位置。只有整组位置都能由编译前后的空白差异解释，才会自动校正。

首次运行会保存配置，完成双版本静态对账，生成试验包、诊断副本和本地 `next.txt`。在独立测试配置中按清单核对原包与新版。一次只启用一个同名包。使用诊断副本，等游戏启动完成后点右下角的「导出诊断」，确认下载完成，刷新同一页再点一次。下面按默认下载目录复验。

```powershell
.\dol-i18n.cmd verify --prepared --captures "$HOME\Downloads"
```

下载目录不同请替换路径。文件重命名或同批次重复试验时，用 `--pair '首次.json' '刷新后.json'` 替代 `--captures`。`verify --prepared` 核对两个 ZIP 及清单，加入冷热观测后另存联合结论。界面交互与回退仍需人工记录。试验包可能只覆盖部分词条。详细步骤见 [Windows 指南](docs/WINDOWS.md)。

## 从中性样例开始

使用 Python 3.9 及以上版本，无需安装第三方 Python 包。Windows 在项目根目录运行以下命令。

```powershell
.\dol-i18n.cmd demo ".\work\first-demo"
.\dol-i18n.cmd report -c ".\work\first-demo\dol-i18n.json"
```

macOS 或 Linux 将 `.\dol-i18n.cmd` 换成 `python3 -B -m dol_i18n`。也可用 `python tools/bundle.py` 生成单文件 `dist/dol-i18n.pyz`，再执行 `python dist/dol-i18n.pyz --help`。

示例创建两版各 50 条文本，自动继承 44 条，用预置审核答案补齐 6 条并核对每一条译文。示例包使用空壳，不能用作实际 Mod。

## 分步执行

仅使用有权处理的副本。以下路径、版本号均为占位示例。可直接指定含 `game/` 的项目目录、源码 ZIP 或 `game/` 目录。保留原始文件。

```powershell
.\dol-i18n.cmd init --old "D:\I18n\old" --new "D:\I18n\new" --mod "D:\I18n\old.mod.zip"
.\dol-i18n.cmd doctor
.\dol-i18n.cmd run
```

`run` 默认只执行静态流程，输出批次目录、完整审核副本和最多 50 条的试验表。可选的 `--dictionary` 指向 UTF-8 CSV 树、带上下文的提取 JSON 或 TypeB 词典。`--snapshot` 可指定旧 CSV 对应的提取 JSON 树。`--old-host` 和 `--new-host` 静态核对编译 HTML 的 Passage 及带边界标记的用户脚本，不执行 HTML。配置文件内的相对路径以该文件为基准，命令行路径以工作目录为基准。

```powershell
.\dol-i18n.cmd run --build --trial --probe
.\dol-i18n.cmd validate --review "D:\I18n\review.csv"
.\dol-i18n.cmd build --review "D:\I18n\review.csv" --probe
```

- `--trial` 只打包已确认的译文，遗漏项见 `omitted.jsonl` 和 `ledger.jsonl`。试验包不能代表完整翻译。
- 常规构建要求所有目标已决定，且旧译记录有去向。只改审核副本的 `action`、`translation` 列。`approve` 批准填写的译文，`accept` 采用已核对的唯一候选，`skip` 明确跳过目标及其映射的旧记录，`retire` 仅用于退役确实不再适用的旧记录。未经确认请保留空白。
- `--probe` 额外创建含本地诊断脚本的副本。普通包和诊断包同名，分开测试。换壳需要明文 ZIP，根目录含严格 JSON 格式的 `boot.json` 与 `i18n.json`。
- 源码位置使用 UTF-16，自动校验精确命中与范围重叠。运行时加载、缓存、翻译语义和真实界面仍须独立验证。

## 验证

```powershell
.\dol-i18n.cmd verify --package "D:\I18n\ModI18N-trial.mod.zip"
.\dol-i18n.cmd verify --package "D:\I18n\ModI18N-trial-probe.mod.zip" --runtime "D:\I18n\observation.json"
```

在隔离的本地测试环境内，诊断包提供可关闭的导出按钮和手动接口 `await window.dolI18nProbe.save()`。只在明确操作时请求下载。记录包含加载器版本、依赖检查结果、Mod 来源及顺序、词条签名和段落哈希，不含原始正文。诊断依赖特定版本的内部接口，未捕获或对不上时不会判定通过。

重复 `--runtime` 并加 `--check-cache` 可核对冷、热启动顺序。`--json` 提供结构化输出，`--events` 向 stderr 输出进度。退出码 0 表示请求操作成功，2 表示输入无效，3 表示审核或构建被阻断，4 表示校验不符，130 表示用户中断。运行 `python -B -m unittest discover -s tests -v` 可复跑测试。探针模拟测试需要 Node 22+。

## 来源与边界

本项目的原创代码和文档采用 [MIT 许可证](LICENSE)。上游提取器保留原作者的 MIT 声明。该许可不涵盖用户提供的游戏、翻译、Mod 壳及其他第三方素材。

感谢 [NumberSir](https://github.com/NumberSir) 的 vrelnir_localization 和 DoL-I18n-Build，以及 [Lyoko-Jeremie](https://github.com/Lyoko-Jeremie) 的加载器与 ModI18N。固定提交、复用方式、修改记录及许可见 [NOTICE](NOTICE.md) 和 [上游 MIT 原文](dol_i18n/extractors/LICENSE)。已有翻译、Mod 壳、素材与游戏的授权须另行确认。
