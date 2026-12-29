# 2026-12-29 Windows 实测与接续

## 人物称呼

**`scope.4` 在同一批 58 行里又消除了 6 行的英文。** 继续使用下文的版本、旧包和隔离环境。41 个 Passage 的行内容保持原样。固定人物描述为中文且不触发首次介绍时，检测到连续英文字母的从 24 行降到 18 行。涉及 `person` 的 7 行还剩 1 行，同行的 `genitals` 仍有英文。单独把描述改为英文 `slight` 后，7 行都检出英文。这一差异不能由称呼本身解决。

批次 `4fa6ceed2db13dc830bb` 相对 `94b4658549f11c2a17ed` 新增 6 条原样继承，原有自动项零退出、零变化。158,804/198,095 原样继承（80.1656%），加 95 条改写共 158,899（80.2135%）。另有 39,196 条未解释旧译、135,807 个待审目标和 11,735 组审核。常规构建仍报 `REVIEW_REQUIRED`。

- 15,792 个目标只有 `Widgets Text` 变化。复放普通包和诊断包，确认仅 `person` 和 `personsimple` 各 3 行改变。诊断包首次和刷新后均精确命中 158,899 条，逐组摘要一致，缓存为 `miss → hit`。
- 经过正常欢迎页，进入自定义再返回基础。用游戏对话框核对中性称呼。另用真实 Wikifier 及受控人物副本核对 6 个选择器、具名与匿名切换、角色和类型分支、旧中文别名、首次介绍与随后读取。首次的 `He` 仍可能保留 `The`，介绍标记只消耗一次。复制到其他显示变量的称呼会随译文改变，换人后已复制的值不变。
- 普通包、诊断包的首次和刷新结果一致。原有 58 次正常、58 次缺字段和 22 次修正索引对照通过。切回独立旧包实例复核，结果与首轮相同。5 个实例的进程和监听均已退出。未跑整段剧情、自然随机生成或存档迁移。
- 单独核查旧包的 4 张描述词表。92 个位置在受控副本上经真实选择器和显示宏读出对应中文。35 个英文词在各表中译法一致，但其中 6 个词共用 3 个中文标签。游戏按英文描述去重，不能直接改写生成表。另一处 `monk` 和 `person` 的前缀赋值完全相同。

## 内层服装名称

**这轮少了 19 行中英混排。** 固定人物、服装与介绍状态，用实际加载的 41 段中同一批 58 行分别渲染，按是否检出至少两个连续英文字母计数。旧版原包为 0 行，上轮试装为 43 行，本轮为 24 行。涉及 `undies` 的 22 行从 22 降到 3。剩下三行的该宏已输出中文，另外两种调用 `person` 和 `bottom` 在单测中仍有英文。这项检查不能衡量整包翻译质量。

## 本次结果

使用 DoL `0.5.12.11 → 0.5.12.13`、旧版 `auto-nightly` 汉化包、ModLoader `2.101.1`、Windows 隔离 Chrome `159.0.8154.113`。Gold Experience `8.1.2` 提供隔离宿主与文档绑定。每个测试页保留原有 23 个包，末尾只追加一个待测 ModI18N。未加载历史存档。

| 批次前缀 | 原样继承 | 改写 | 自动合计 | 未解释旧记录 |
|---|---:|---:|---:|---:|
| 上轮 Windows `885a9ac5317b38db7bd1` | 158,737 | 93 | 158,830 | 39,265 |
| Mac 规则在 Windows 重算 `5fb97feeb9d30fdc5ccd` | 158,737 | 93 | 158,830 | 39,265 |
| `scope.3` 新试装 `94b4658549f11c2a17ed` | 158,798 | 95 | 158,893 | 39,202 |

按同一份旧包的 198,095 条计算，原样继承率 80.1625%，自动处理率 80.2105%。`compare-runs` 分别核对旧记录及新版目标，均为新增 63、退出 0、已自动项变化 0。冻结规则并完成冷热联合验证后，另对照新版参考包。新增的 61 个字段逐字相同，2 处赋值的原译读取相同字段，本工具增加缺失回退。未使用新版译包筛选候选。

**从一行定位。** 目标 `8fbe9d4bcf1df7babe5f1e73` 在开局发放物品的副本上可以复现。上轮试装的两张表在打包时就没有带入中文名，赋值也仍读英文。旧版原包带 54 和 9 个字段，复制、裁剪后中文名均保留。旧包在测试对象缺少字段或为空串时输出空白。本轮只追加 53 和 8 个字段，保留会改写原英文属性的两个反例，索引分别为 37 和 8。

**实际读点与回退。** 两表共 63 项，51 项在对应条件下会进入名称分支。其中 49 项显示中文，另两项回退到本槽原名。其余 12 项由游戏的类型判断跳过，不能计为显示成功。两槽均可用时先读 `under_lower`，都不可用时保留原描述，本组消耗一次随机数。人为设置错误索引和来源时，`outfitChecks` 在赋值前修正了 `under_lower`，没有修正 `genitals`。本工具不修复物品数据。

**交互与取证分开。** 首次加载经正常欢迎界面，在基础与自定义之间切换并返回。对两槽分别用游戏对话框检查可见输出。逐行和异常输入另用真实 Wikifier、受控对象副本核对。58 次正常、58 次外层字段缺失及 22 次索引修正对照通过，调用顺序、介绍状态和随机数消耗符合预期。内层缺值、空串、错类型、标记和超长标签均退回本槽原名。核对了参数 1 和 2 的分支。`underoutfit` 通过 `State.local.secondhalf` 传递结果，离开该宏后恢复。最初把它当作普通游戏变量读取，断言失败，按实际编译表达式改正了观测。另一调用点只核对局部赋值与拼接，没有进入整段剧情。

**冷热与恢复。** 普通包、诊断包的首次和刷新结果一致。诊断包在同一环境中 `miss → hit`，各 158,893 条精确命中、15,792 组摘要吻合。切回旧版本原包使用新的隔离实例，原样本结果恢复。未验证原地卸载、存档迁移、其他版本和全游戏的调用点。常规构建仍报 `REVIEW_REQUIRED`，保留 135,813 个待审目标。构建仅供试装。

后续称呼实测见[人物称呼](#人物称呼)，中性复查见 [Mac 接续](MAC.md#本轮结果与剩余边界)。

## 白天交付了什么

下表保留 Mac 阶段 [`5974c50`](https://github.com/102326/DoL-I18n-CLI/tree/5974c50108ba4569df8906ce937852dfa7c6901d) 的中性证据。复查内层服装批次可用 [`scope.3`](https://github.com/102326/DoL-I18n-CLI/tree/ee3abefbcc9a8704942acb538c20d29fe7785401)。在含 `dol-i18n.cmd` 的目录用 PowerShell 执行，需要 Python 3.9+。

| 今天的改动 | 晚上怎么用 |
|---|---|
| `e6b1555`、`fa2b333` 增加分槽检查，拦截改写英文属性、截断变量和移动读取顺序 | 用旧批次检查影响，再核对两个表。`scope.1` 升至 `scope.2`，原有自动项可能转审核 |
| `dd0161c` 增加混排行清单和 `compare-runs` | 直接选复测行。两份同输入分析齐备时，分别查看新增、退出和仍自动但译文或位置改变的记录 |
| 同一提交加强 `verify --prepared` 和冷热联合记录 | 同时核对普通包、诊断包和清单。旧批次失配会停止，不切换当前批次。两次单独成功仍可能联合失败 |

**白天的证据仅限中性数据。** Mac 和 [Windows、Linux 三组 CI](https://github.com/102326/DoL-I18n-CLI/actions/runs/52484214019) 各通过 167 项测试。168 组脚本模拟通过，50,000 次乱序匹配零错配。两组旧规则反例各有 2 条转审核，筛查与重算 ID 一致。`fa2b333` 生成的 44 条试装和 28 条局部试装均能接续。详见 [Mac 验证记录](MAC.md#本轮结果与剩余边界)。

晚间 Windows 的 `scope.3` 发现 169 项测试，通过 168 项，另 1 项因无法创建符号链接跳过。首轮 10 个反例均遭拒，但单独验包报错码改变。恢复孤立字段原有的 `UNSAFE_TEXT` 拒绝并增加赋值挪位检查后，定向和全套回归通过。

## 1　只读旧批次，先挑一行

把 `$prior` 换为上次输出中直接含 `manifest.json` 的 `runs\<批次短号>` 目录。无需源码和 HTML。若旧目录不在，跳到第 2 步。

```powershell
$prior = 'D:\I18n\work\runs\原批次目录名'
$check = .\dol-i18n.cmd inspect-undies --baseline $prior --json | ConvertFrom-Json
if (!$check.ok) { throw ($check.error | ConvertTo-Json -Depth 5) }
$r = $check.result
$r | Format-List run, previous_auto, inspected, flagged
$r.by_reason | Format-List
$r.mixed | Format-List rows, calls, undies_rows, undies_calls
$pick = @($r.mixed.cases | Where-Object { $_.undies_calls -gt 0 } | Select-Object -First 3)
$pick | Format-Table id, line, pos, calls, before_read, flagged -Wrap
if ($pick.Count -gt 0) {
    $ids = @($pick.id)
    Select-String -LiteralPath (Join-Path $prior 'rows.jsonl') -Encoding UTF8 -SimpleMatch -Pattern $ids |
        ForEach-Object { $_.Line | ConvertFrom-Json } |
        Where-Object { $_.id -in $ids } |
        Format-Table id, path, name, line, pos -Wrap
}
```

核对批次号以及 `rows=58`、`calls=98`、`undies_rows=22`。若不同，先查版本和选样范围，保留实际分母。`previous_auto` 统计目标行，上面的复用率按旧记录统计。不能把 `flagged` 从旧复用率中直接扣除。遇到 `BAD_CACHE` 或 `BASELINE_MIXED`，保留原目录，先找完整备份。

最后一张表在本批 `rows.jsonl` 中按 ID 找到文件和段落。优先选调用少、能重现的一行，有标记的行单列复核。`pos` 是段落内的 UTF-16 位置，不能跨段落单独配对。只有一种宏调用也不能证明英文来源。没有候选时先做第 2 步。

## 2　确认两张表和宏的读点

`$c` 指向已有配置，含两版源码 `old`、`new`、旧包 `mod` 和两份编译 HTML `old_host`、`new_host`。以下表名适用于本轮两版。仅有旧包时可先执行 `.\dol-i18n.cmd inspect-undies --mod 'D:\I18n\old.mod.zip'`。

```powershell
$c = 'D:\I18n\pair.json'
.\dol-i18n.cmd inspect-undies -c $c
```

对照两版初始化代码确认槽位归属，再填相对 `game/` 的路径。先确认一张时只传对应参数。两张都选时每版读取 7 个固定依赖和 2 个表，另需读取旧包、版本及编译 HTML。已有局部配置缺依赖会报 `SAMPLE_SCOPE`，保留原样本，改用具备这些材料的独立配置。

```powershell
$u = 'base-clothing/clothing-under-lower.js'
$g = 'base-clothing/clothing-genitals.js'
$scan = .\dol-i18n.cmd inspect-undies -c $c --under-lower $u --genitals $g --json | ConvertFrom-Json
if (!$scan.ok) { throw ($scan.error | ConvertTo-Json -Depth 5) }
$scan.result | Format-List input_id, versions, mod_version, dependency_matches, automatic
$scan.result.slots | ConvertTo-Json -Depth 8
```

先核版本和 `dependency_matches`，逐槽记下 `hosts`、`aligned`、`matched_fields`、`reads`、`assignments`、`table_issues` 和 `blockers`。同名冲突、读点移位、赋值跨槽或检查顺序不明时，先追原定义。`automatic=false` 和 `runtime_unverified` 是静态命令的预期结果。若仍有 `provider_provenance_unverified`，该槽未配对。见[字段解释](CONTRACT.md#内层名称的只读检查)。

## 3　实机区分缺字段和读错字段

在隔离配置和可丢弃的状态副本上，先用旧版原包，再用新版已有普通试装包。每次只启用一个 `ModI18N`。固定人物、服装、介绍状态和起始条件，先对照同一行，再单测同行宏。区分实际界面交互、真实 Wikifier 单行渲染和宏单测三种证据。

**先看试装包有没有带入该字段。** 第 2 步检查的是旧包。在没有默认选样配置的工具目录执行 `.\dol-i18n.cmd inspect-undies --mod 'D:\I18n\ModI18N-trial.mod.zip'`，对照两包的脚本线索，再按表和位置核实具体词条。若旧包有字段、新试装包未纳入，记录为试装范围缺口，不能据此判断构造或克隆丢失了字段。副本临时补标签的测试与自然加载分开记录。

| 顺序 | 观察与判断 |
|---|---|
| 首先复现 `under_lower` | 从表项追到构造、初始化、裁剪、克隆和当前对象。逐处核对 `name` 与 `cn_name_cap` 是否存在、类型和值。若中文字段消失，记下首次丢失的步骤。对象仍有中文时，查实际分支读了哪个字段 |
| 再对照 `genitals` | 给两槽可区分的标签，分别触发单槽可用、两槽都可用、两槽都不可用。记录实际分支次序。检查 `outfitChecks` 和索引修复是否先于读取，追到 `_text_output` 的写入与最终显示 |
| 检查回退和恢复 | 在副本上分别测试缺字段、空串、错类型。候选规则应退回本槽原名，两槽均不可用时保留原描述。对照随机数消耗、状态写入和显示次数。刷新或重新进入后复查同一操作，最后切回旧版原包复核 |

先记实测行为与偏差。若只测了 1～3 行，按实际行数报告。能复现后再扩到涉及 `undies` 的 22 行，最后才考虑 58 行。整行英文残留和宏单测结果分开计数。未确认来源或运行路径的槽继续待审。

## 4　材料齐备再做的检查

- **已有两份同输入分析**时执行 `.\dol-i18n.cmd compare-runs $prior $later --json --limit 5`，其中 `$later` 是新批次目录。分别看 `references` 与 `targets` 的 `gained`、`lost`、`changed`。遇到 `RUN_INPUTS` 先核对输入与范围。只有旧批次就跳过。
- **已有匹配当前工具和配置的试装双包**时执行 `.\dol-i18n.cmd verify -c $c --prepared`。用 `2cd1d21` 生成的中性旧批次实测，`--baseline` 可读，跨规则验包报 `STALE_PREPARED`，加 `--no-cache` 结果相同。旧 Windows 包遇到此提示时保留原目录，用生成时的工具和配置复核。需要新包时只准备选定样本。
- **需要重验加载时**单独启用诊断包，启动完成导出一次，确认下载后刷新同一页再导出。执行 `.\dol-i18n.cmd verify -c $c --prepared --captures "$HOME\Downloads"`。有多组时用 `--pair '首次.json' '刷新后.json'` 替换 `--captures` 及其目录。核对同环境 `miss → hit` 和 `observations` 下的 `pair-*.json`。遇到浏览器策略拒绝就记录限制。联合通过仍需单独记录交互和回退。

## 交回哪些结果

把下面几行记入本机实测笔记。有 `field-notes.txt` 可直接沿用。只同步不含私有内容的结论和中性复现，原文、译文、实际路径、存档、安装包及观测文件留在个人环境。

```text
环境    工具提交 / 游戏两版 / 浏览器与加载器 / 原包与试装版本 / Mod 顺序
选样    run / input_id / 目标 ID / flagged 及原因 / 实测行数
逐槽    表与宿主摘要 / 字段保留到哪一步 / 实际分支与读取 / 首个差异
表现    整行英文数与分母 / 宏单测英文数与分母 / 可见交互前后状态
恢复    刷新或重入 / 切回原包 / 冷热联合结果或未测原因
结论    各槽已确认、受阻、未验证的部分 / 下一步最小复现
```
