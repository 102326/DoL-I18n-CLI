# Windows 双版本对账与加载验证

整个流程在本地完成。先复制要用的资料，保留原版、旧包和原存档。工具不会替你安装 Mod、启动游戏、清空浏览器存储或发布文件。

接续上次实测请先看 [2026-12-29 晚间交接](WINDOWS-HANDOFF-2026-12-29.md)。其中列出了当日进展、优先检查项和本机记录模板。

## 复查人物描述

准备两版源码、对应的原始 HTML 和旧汉化包。把下面的示例路径换成实际路径。用两个不同的新配置目录运行，避免误用旧输出。

~~~powershell
$inputs = @('--old', '.\inputs\old', '--new', '.\inputs\new',
            '--old-host', '.\inputs\old.html', '--new-host', '.\inputs\new.html',
            '--mod', '.\inputs\old.mod.zip', '--file', 'base-system/text.twee')
.\dol-i18n.cmd prepare -c .\work\one\pair.json @inputs
.\dol-i18n.cmd prepare -c .\work\two\pair.json @inputs --file 'base-combat/npc-generation.twee'
.\dol-i18n.cmd verify -c .\work\one\pair.json --prepared
.\dol-i18n.cmd verify -c .\work\two\pair.json --prepared
~~~

本次固定输入中，只选第一个文件时 `summary.pronouns.description_rows` 为 0。加入生成文件后为 1。对照 `rows.jsonl`，`person` 的 UTF-16 位置 57315 获得改写，`monk` 的位置 149790 仍留审。两份选样都完成离线双包回放，选样范围不同，不能拿两份总数算继承收益。完整试装另见[匿名人物描述](WINDOWS-HANDOFF-2026-12-29.md#匿名人物描述)。

## 分槽检查

本节的分槽功能从 `scope.3` 起可用。在 [dev 源码](https://github.com/102326/DoL-I18n-CLI/tree/dev) 中含 `dol-i18n.cmd` 的目录用 PowerShell 执行。复查旧批次无需重新跑完整 `run`。

**先看旧批次。** 若保留了上次的分析结果，指定含 `manifest.json` 的那一层目录。下面命令不需要源码和 HTML，也不读取后续手填审核表。没有旧批次时直接进行下一步。

```powershell
$prior = 'D:\I18n\work\runs\替换成上次的批次目录名'
$check = .\dol-i18n.cmd inspect-undies --baseline $prior --json | ConvertFrom-Json
if (!$check.ok) { throw ($check.error | ConvertTo-Json -Depth 5) }
$check.result | Select-Object run, previous_auto, inspected, flagged
$check.result.by_reason
$check.result.mixed | Select-Object rows, calls, undies_rows, undies_calls
$cases = @($check.result.mixed.cases | Where-Object { $_.undies_calls -gt 0 })
$cases | Select-Object -First 3 id, line, pos, calls, before_read, flagged
```

核对 `run` 和 `previous_auto` 是否对应想看的批次。若 `flagged` 非零，用 `by_reason` 下的目标 ID 在原批次 `rows.jsonl` 定位。保留旧批次，不要改写其中的文件。这个数字只反映本轮新增检查的影响，不能直接从旧复用率扣减。

`$cases` 只保留曾自动改写且调用 `undies` 的行，先列调用较少的行。`line` 是源码行号，`pos` 是该行在编译段落内的 UTF-16 位置，`before_read` 是下装名读取前的调用次数。按批次和 ID 定位，不在不同段落之间仅凭 `pos` 关联。上次记录为 58 行混排、98 次调用、22 行涉及 `undies`。同一行可多次调用。这个清单不能判断哪次调用实际输出了英文。

**再核对两个名称表。** 以下 `$c` 用已有配置，需含 `old`、`new`、`mod`、`old_host`、`new_host`。即使是完整项目，这个命令也只选固定依赖和指定表。已有 `sample` 缺少依赖时会停止并列出缺项。请用单独配置，保留原样本。只有旧包时也可单独用 `inspect-undies --mod 'D:\I18n\old.mod.zip'` 查看文件线索。

```powershell
$c = 'D:\I18n\pair.json'
.\dol-i18n.cmd inspect-undies -c $c
```

以下是 0.5.12.11 和 0.5.12.13 已核对的实际文件名。暂时只有一张表时可省略另一组参数，缺表的槽会单独标注。

```powershell
$u = 'base-clothing/clothing-under-lower.js'
$g = 'base-clothing/clothing-genitals.js'
.\dol-i18n.cmd inspect-undies -c $c --under-lower $u --genitals $g
```

需要保存证据时，在命令末尾加 `--json` 并将输出保存在本机私有工作目录。核对版本、`dependency_matches`、两侧编译摘要、`aligned`、`reads`、`assignments` 和 `blockers`，解释见[检查口径](CONTRACT.md#内层名称的只读检查)。脚本中找不到直接赋值、宿主不符、同名冲突或服装检查位置存疑时先追踪对应定义，不从别的槽借用字段。

**实际验证仍在个人 Windows 上进行。** 上述两版配合本轮旧包，`scope.3` 的 `matched_fields` 分别为 53 和 8。用 `prepare` 在**新输出目录**生成试装包，检查 `summary.lower_names` 的分槽计数。保留旧批次和原包。校验旧版原包和新版普通试装包时分开启用，在隔离副本记录游戏版本、加载器、Mod 列表及顺序、各表摘要和输入编号。实测结果见[本轮交接](WINDOWS-HANDOFF-2026-12-29.md)。

| 核对项 | 记录内容 |
|---|---|
| 两版数据来源 | 逐槽从名称表追到构造、初始化、裁剪、克隆和当前对象。观察英文 `name` 与 `cn_name_cap` 的实际存在性、类型和去向 |
| 运行分支 | 分别使两槽之一被选中，再测两者都不可用。记录实际条件、服装检查与索引修复顺序、`_text_output` 写入和最终显示。不得把赋值换成立即打印 |
| 回退与副作用 | 在可丢弃的对象副本上逐槽测试缺字段、空串和错类型。另一槽保留不同的有效标签。若两槽均不可用，应保持原描述。相同起始条件比较随机数消耗、状态写入和显示次数 |
| 复量与恢复 | 从上次 22 条调用中先选可复现的行，再按相同条件对照上次 58 行。分别记录整行与宏单测的英文残留数及分母。刷新、回到原包，核对相同交互。若有新试装包，再用原有冷、热诊断流程核对 |

只有实际核过的项目才记为通过。命令成功、旧版读点存在和中性模拟通过均不证明新包已翻译宏内输出。

## 对照两份已有分析

若已有相同输入、相同范围在两套规则下的分析目录，可直接比较。只有一个批次时跳过此步，无需为了对比重跑完整项目。

```powershell
$prior = 'D:\I18n\work\runs\原批次目录名'
$later = 'D:\I18n\work\runs\新批次目录名'
.\dol-i18n.cmd compare-runs $prior $later
```

先看旧记录的新增自动、退出自动、仍自动但有变化，再看目标行。两种计数不能相加。加 `--json --limit 5` 可取每类最多 5 个例子。`references.examples.lost` 给出两边旧记录 ID 和目标 ID，`targets.examples.changed` 给出保留自动但内容、位置或角色改变的目标。不同选样、版本、宿主或词典会报 `RUN_INPUTS`。文件损坏时先找完整备份。不要编辑清单来凑齐分母。

## 推荐先选一个文件

下载 [源码 ZIP](https://github.com/102326/DoL-I18n-CLI/archive/refs/heads/main.zip)，解压后在含 `dol-i18n.cmd` 的目录打开 PowerShell，使用 Python 3.9+。以下路径均为占位符。先挑一个两版都有、含可见文字且容易在界面找到的文件，替换 `a/menu.twee`。使用相对于 `game/` 的完整路径，不用复制整个源码目录。

**材料齐备时**，一条命令完成选样、对账和试验包准备。保留原包，使用它的明文 ZIP 副本。编译 HTML 需要是对应版本、可解析的未压缩页面。

```powershell
$c = '.\work\small\pair.json'
.\dol-i18n.cmd prepare -c $c --old 'D:\I18n\old' --new 'D:\I18n\new' --file 'a/menu.twee' --mod 'D:\I18n\old.mod.zip' --old-host 'D:\I18n\old.html' --new-host 'D:\I18n\new.html'
```

1. 打开生成的 `next.txt` 与 `spot-check.csv`。核对两侧各选中一个文件，旧译去向和实际目标数符合预期。试验包不含范围外的常规 TypeB 词条。
2. 独立配置下依次加载旧版原包、新版普通副本、新版诊断副本，同一时间只开一个 ModI18N。核对一处已选译文和可见交互。诊断副本加载后点击「导出诊断」，确认下载后刷新同一页，再点一次。
3. 执行下方命令。最后切回原版原包，复核同一个操作。保留本机证据，具体要求见下文第 4 节。

```powershell
.\dol-i18n.cmd verify -c $c --prepared --captures "$HOME\Downloads"
```

**只有局部源码时**，可先单独做静态对账。首次运行可以附加手头已有的 `--mod`、`--dictionary` 或 HTML 路径。

```powershell
$c = '.\work\source-test\pair.json'
.\dol-i18n.cmd sample -c $c --old 'D:\I18n\old' --new 'D:\I18n\new' --file 'a/menu.twee'
.\dol-i18n.cmd report -c $c
```

- 新旧路径不同，用 `--old-file 'a/menu.twee' --new-file 'b/menu.twee'` 替换 `--file`。这些参数都可以重复。不能用通配符。查看输出的 `differences.txt`，里面按段落和脚本分组展示待审改动。
- 不提供新版 HTML 时只做静态分析。后续在项目配置补齐 `mod`、`new_host` 及可选的 `old_host`，再运行 `.\dol-i18n.cmd prepare -c $c`。配置内使用相对路径或正斜杠，例如 `D:/I18n/new.html`。修改输入后须核对新批次。
- 缺旧版 HTML 时旧译仅作候选。如果收到 `EMPTY_OUTPUT`，在当前 `-pilot.csv` 中人工核对一条定位安全的候选，在 `action` 填 `accept`，保持 `translation` 为空。然后运行 `.\dol-i18n.cmd prepare -c $c --pilot`。不要把这份表用于其他批次。
- 有歧义的脚本、对不上的正文或无法确认的版本应保留问题记录。无需扩大到全量，也不要为了出包而删除配置里的 `sample`。没有指定范围的全新 `prepare` 会按原有完整输入模式工作。

## 继续审核与记录结果

```powershell
.\dol-i18n.cmd review -c $c --pilot
.\dol-i18n.cmd prepare -c $c --pilot
```

第一条核对本批抽样表的有效操作和剩余条数，第二条打包。使用完整审核副本时，将两条命令的 `--pilot` 都换为 `--review '审核表路径'`。另一个版本的旧决定可以用 `review -c $c --from-review '上一批审核表路径'` 生成[只读建议](CONTRACT.md)。仅在需要时调用。

`field-notes.txt` 已填好批次、构建、版本及词典摘要。补记实际加载器、Mod 组合、一次交互、刷新和回退的结果即可。同一构建复跑会保留笔记。换批次或重做审核产生新构建时，请看新打印的路径。

## 完整输入的原有接入方式

下载 [源码 ZIP](https://github.com/102326/DoL-I18n-CLI/archive/refs/heads/main.zip)，解压后在含 `dol-i18n.cmd` 的目录打开 PowerShell。只需要 Python 3.9+。使用两版源码目录或源码 ZIP，以及一个旧版明文 ModI18N 包。只有编译 HTML 时无法完成双版本源码对账。

```powershell
.\dol-i18n.cmd prepare --old 'D:\I18n\old' --new 'D:\I18n\new' --mod 'D:\I18n\old.mod.zip'
```

- 路径只填一次。默认配置是当前目录的 `dol-i18n.json`，复跑只需 `.\dol-i18n.cmd prepare`。已有配置不会被覆盖。另一对版本请在各命令都加 `-c 'D:\I18n\另一组\pair.json'`，每个项目用独立输出目录。
- 第一次就有对应版本的未压缩编译 HTML 时，可加 `--new-host 'D:\I18n\new.html'`。它能提前核对正文、编译后的空白变化和有边界标记的脚本。已有旧版 HTML 时也可以加 `--old-host`。已有配置也可直接编辑其中的 `new_host`。没有 HTML 时，首轮按源码回放，结合诊断结果判断实际差异。
- 优先打开输出的 `next.txt`。它列出本次版本、依赖、试验副本位置及实测步骤。`spot-check.csv` 从已选择的译文中抽取最多 12 条，优先列出同文不同译、人工批准项和脚本。它只供核对，编辑请用 `-pilot.csv`。
- 若提示 `EMPTY_OUTPUT`，先核对旧包 GameVersion 和两版 version 文件。也可在打印的 `-pilot.csv` 中审核少量可定位行，保存后执行 `.\dol-i18n.cmd prepare --pilot`。之后如需保留这些决定，每次重新准备都带 `--pilot`。只有明确指定的审核表会生效。
- 在测试配置中依次核对原版和原包、新版和普通试验包、新版和诊断包。一次只能启用一个同名包。等待诊断版界面加载完成，点右下角的「导出诊断」，确认浏览器已下载第一份 JSON。刷新同一页，加载完成后再点一次。按钮右侧的 × 可以隐藏控件。普通包没有该控件。

保留原文件名。在 PowerShell 中运行以下命令。若下载位置不同，用实际目录替换示例。

```powershell
.\dol-i18n.cmd verify --prepared --captures "$HOME\Downloads"
```

只匹配指定目录这一层、当前词典前缀的两份导出。同词典已多次试验或文件改过名时，用 `--pair '首次文件路径' '刷新后文件路径'` 替换 `--captures "$HOME\Downloads"`。只有一份时用 `--runtime '实际路径.json'`，不判断冷热启动。

只执行 `verify --prepared` 会核对普通包、配套诊断包与清单，静态回放诊断包。核验不改写当前批次或审核副本。加入两次观测会核对启动顺序、环境及冷启动 miss 和热启动 hit。两份记录都能解析并匹配文件名时，在项目输出的 `observations\<批次短号>\` 内另存 `pair-*.json`。成功看 `result.runtime.record`，失败看 `error.details.record`。两次分别替换成功仍可能联合失败。最后仍要在界面检查文字、交互和回退。遇到加载限制请保留记录，不更改浏览器安全策略。

## 1　可选的中性演练

下载 [main 源码 ZIP](https://github.com/102326/DoL-I18n-CLI/archive/refs/heads/main.zip)，解压到短路径，在有 `dol-i18n.cmd` 的目录打开 PowerShell。需要 Python 3.9 或更高版本。只有开发探针模拟测试才用到 Node。

```powershell
.\dol-i18n.cmd --version
.\dol-i18n.cmd demo ".\work\first-demo"
```

预期显示 50/50。示例目录必须是新目录。要完整模拟下面的流程，包括修改一行审核 CSV，可运行 `.\tools\windows-smoke.ps1`。若系统禁用脚本，直接使用下文的 CMD 命令即可。

## 2　分步接入或仅做静态对账

建议先只给这三个路径。用实际路径替换示例。CLI 可读目录中的 `game/`、直接指向 `game`、或含源码的 ZIP。**只有编译 HTML 无法完成源码对账。**

```powershell
$c = 'D:\I18n\pair.json'
.\dol-i18n.cmd init -c $c --old 'D:\I18n\source-old' --new 'D:\I18n\source-new' --mod 'D:\I18n\old.mod.zip'
.\dol-i18n.cmd doctor -c $c
.\dol-i18n.cmd run -c $c
```

`init` 不覆盖已有配置。复跑时保留 `$c` 并从 `doctor` 开始。JSON 内的相对路径以配置文件为起点，建议使用正斜杠。默认在配置旁的 `.dol-i18n` 目录写结果。不要把输出目录放进输入目录。

| 材料 | 配置字段 | 注意事项 |
|---|---|---|
| 两版版本号 | `old_version`、`new_version` | 优先读各自 version 文件。缺失时填实际编号，例如 `0.1.0`。与已有文件冲突会停止。 |
| 旧包 | `mod` | 明文 ModI18N ZIP，根目录有 boot.json 和 i18n.json。只有完整游戏 HTML、二次打包文件或加密外壳时先用 `--sources-only`。 |
| CSV 或 JSON | `dictionary` | 可选。可使用导出 ZIP、utf8 目录、原始 JSON 树、单个 TypeB 词典。CSV 按文件保留相对路径和键。 |
| 对应的旧提取快照 | `snapshot` | 可选。仅与 dictionary 搭配。必须来自同一批旧词典，能核对 filepath、key、original、passage、pos。 |
| 编译 HTML | `old_host`、`new_host` | 可选。若有对应版本的未压缩 HTML，建议填写。静态对照 tw-passagedata 和 twine-user-script 边界。压缩、缺段或前置 Mod 改写仍可能影响定位。 |

先看 `doctor` 的实际解释器、旧包依赖和源版本。`MOD_OLD_VERSION_UNVERIFIED` 表示该旧包不会直接提供自动译文。`SOURCE_ONLY` 表示仅在源码位置上回放。未提供旧源码时仍可生成候选。遇到 CSV 重键或快照失配，可先执行 `run -c $c --no-dictionary` 只核对原包与源码，后面的 build 和 verify 也要带相同参数。

## 3　看差异，先试少量词条

`run` 会打印两个可编辑 CSV 的位置。`-pilot.csv` 按问题类型抽取最多 50 条可定位词条，完整审核副本还列出待处置的旧记录。两者独立，单次构建只读取显式传入的审核表。不要编辑 `runs` 下的基线文件。完整表和试验表不会自动合并。

- 先看两个不同上下文的同文短词、一处新增、一处改写、一处迁移，再检查 title、placeholder 和同名脚本。`before_context`、`after_context` 是紧邻行的预览。
- 只改 `action` 和 `translation` 两列，保存为 UTF-8 CSV，保留标题行。`accept` 使用表中唯一的候选，译文列留空。`approve` 使用手工填写的译文。`skip` 明确排除该目标及它映射的旧译。`retire` 仅允许用于确认失效的未映射旧记录。其余留空。需要重排时移动整行。
- 若要先测已有的自动继承项，可省略 `--review`。明确传空审核表不会让未审核的词条生效。

```powershell
$review = 'D:\I18n\.dol-i18n\review\替换为屏幕显示的批次-pilot.csv'
.\dol-i18n.cmd validate -c $c --review $review
.\dol-i18n.cmd build -c $c --trial --probe --review $review
```

`review_actions` 应等于本次有效动作数。`--trial` 只装入已确认行。未解释旧项和省略目标留在本次输出的 `ledger.jsonl` 和 `omitted.jsonl` 中。未完成全部审核前，不应把这个包当作完整汉化。

## 4　验证真实加载

1. 在隔离的测试配置中用旧版与原包跑一次对照。记录游戏、加载器、依赖和 Mod 顺序，确认旧译本身可用。
2. 在新版只启用一个同名汉化包。先试普通副本，核对固定界面、场景文本、可见属性和控制台错误，再换诊断副本。原包、普通包、探针包不能并排启用。不要把 demo 壳放进游戏。
3. 在测试配置第一次加载诊断副本。等替换和界面加载完成，用诊断按钮导出，确认下载完成后刷新并再次导出。也可以在开发者控制台手动调用下列接口。返回的 requested 是申请下载的文件名，仍需确认实际文件。不要为得到 miss 清理日常浏览器数据。

```js
await window.dolI18nProbe.save()
```

4. 使用 CLI 打印的诊断 ZIP 原路径和下载得到的两份 JSON。保留包旁的 `build.json`，移动包后可用 `--receipt` 指明原清单。

```powershell
$pkg = 'D:\I18n\替换为实际生成目录\ModI18N-trial-probe.mod.zip'
.\dol-i18n.cmd verify -c $c --package $pkg
.\dol-i18n.cmd verify -c $c --package $pkg --runtime 'D:\I18n\cold.json' --runtime 'D:\I18n\hot.json' --check-cache
```

单次观测只写一次 `--runtime`，不加 `--check-cache`。双次检查要求首次 miss、再次 hit，时间先后正确，环境和启用顺序相符。两次 hit 不能证明冷启动。若浏览器明确拒绝存储或导出，记录限制，不修改安全策略。

**验收需同时核对页面。** `exact` 只表示所选目标的输入、字典签名及替换输出摘要相符，不能证明语义正确、实际可见或后续 Mod 没有再次覆盖。手查一处真实交互，确认页面状态与译文，刷新或重新进入后复核。最后切回原包进行回退检查。

## 5　失败时从哪里查

| 提示或文件 | 下一步 |
|---|---|
| `SAMPLE_SCOPE`、`SAMPLE_ROOT`、`SAMPLE_MISSING` | 核对两版各自相对 game/ 的路径。若 ZIP 不能唯一定位，改用指定根目录。 |
| `SAMPLE_TRIAL_ONLY`、`SAMPLE_RETIRE` | 局部样本只允许试验包。范围外去向不明确的旧记录保持未定。 |
| `SAMPLE_HOST_REQUIRED` | 在本地配置补充 `new_host`，无法提供时保留静态结果。 |
| `HISTORY_MISSING`、`SAME_REVIEW_BATCH` | 指定旧批次的 `--from-workspace`。若只是同批次复核，请用 `--review` 或 `--pilot`。 |
| `dependency_failed` | 加载器检测到依赖冲突。核对日志、所需 Mod、版本和顺序，包含其他启用的 Mod。 |
| `dependency_unverified`、`loader_unavailable`、`source_unavailable` | 当前加载器未暴露预期接口。保留版本和日志，不能确认运行时兼容。 |
| `MOD_ORDER_CHANGED` | 核对加载器、游戏版本及来源、页面协议、选包来源和 Mod 顺序，尤其留意 IndexedDB 中的同名包。 |
| `PROBE_SCHEMA`、`PROBE_CHANGED` | 保留旧记录，使用当前 CLI 重新 `prepare`，装入新诊断副本后另行导出。不要混用新旧观测。 |
| `STALE_PREPARED` | 输入、规则或试装版本已变。先核对配置。要复验旧结果时沿用生成时的工具和输入。需要新试装时只对选定样本重新 `prepare`。 |
| `PREPARED_RECEIPT`、`PREPARED_ANALYSIS` | 保留原目录。前者检查普通包、诊断包与 `build.json` 是否同组。只剩指定副本可用 `--package` 单独验。后者表示缺少分析清单，确认范围后可用 `verify --prepared --no-cache` 在内存重算。 |
| `CAPTURE_NAME`、`CAPTURE_COUNT` | 目录内多组、重复下载、改名或时间戳有疑问。确认实际下载文件，按冷、热顺序显式传 `--pair`，仍会检查内容与时间。 |
| `CONFIG_CONFLICT` | 当前参数与已有项目不同，检查配置或为另一对输入新建独立项目。 |
| `NO_PREPARED` | 当前项目未完成准备。复核配置和抽样表后重新执行 `prepare`。 |
| `GAME_UNOBSERVED` | 等游戏启动完成后再导出。检查游戏是否提供 `StartConfig.version` 或旧式 `Version` 段落。两份记录都需有游戏版本。 |
| `game_version_conflict` 或 `game_version` | 检查页面上的版本来源是否相符，再核对新版 HTML、源码与实际启用的包。保留失败文件，勿手改观测。 |
| `NO_EARLYLOAD` | 先核对旧壳脚本。仅静态或普通包可继续，无法按本流程判定诊断通过。 |
| `STALE_REVIEW` | 输入或规则版本有变。保留旧表，在新批次复核。 |
| `CANDIDATE_COUNT` | 没有唯一候选。手填译文并用 approve。 |
| `REVIEW_REQUIRED` | 常规构建有待审行或未解释旧项。先用 --trial 试验，保留缺口。 |
| `EMPTY_OUTPUT` | 没有可用的安全译文。手工批准少量可定位行，检查旧版本号。 |
| `TARGET_UNSAFE` | basename 冲突、宿主正文不符或类型未支持。查看 warnings.jsonl 和 rows.jsonl。 |
| `BUILD_HASH` 或 `BUILD_BATCH` | 确认使用本批次生成的包、原包和清单。 |
| `host_drift` | 对照编译 HTML、换行和前置 Mod。先在最小 Mod 组合下复核。 |
| `dictionary_drift` | 核对包版本、实际缓存和目标签名，排查加载到旧包。 |
| `unchanged` 或 `output_mismatch` | 替换器整段退回、位置错配或输出不同，查看 observation 路径下的差异记录。 |
| `window.dolI18nProbe` 不存在，或 `phase` 不是 replaced | 检查是否选择了探针副本、版本门槛、earlyload 顺序和内部接口，保留错误日志。不能据此判定加载通过。 |
| `BAD_CACHE` | 先另存自己修改的文件，再加 `--no-cache` 重算。中断后的首选是重复原命令。 |

本机保留配置、批次号、build.json、运行时观测、Mod 组合及实测结论。分析目录含原文和译文，诊断记录含 Mod 名称、版本与摘要，均不要直接上传公共仓库。
