# 2026-12-29 晚间交接 · Windows 实机验证

**今晚先查一个问题。** 上次试装中，下装名已显示中文，同行的 `undies` 宏仍可能输出英文。先找一行能复现的记录，追到 `under_lower` 的真实名称来源和运行时读取位置，再用 `genitals` 做独立对照。两槽都仍待审，今天没有新增内层译文。

**时间有限时，选一行、核一张表、做一次实机对照。** 留下目标 ID、走到的分支、字段在哪一步出现或消失、刷新后结果。缺少材料时写明卡点。今晚无需先跑全量、合并分支或重做中性测试。

## 白天交付了什么

将 [dev-mac 源码 ZIP](https://github.com/102326/DoL-I18n-CLI/archive/refs/heads/dev-mac.zip) 解压到独立目录，保留 Windows 原有 `dev` 工作区。以下命令在含 `dol-i18n.cmd` 的目录用 PowerShell 执行，需要 Python 3.9+。本次验证对应 [`5974c50`](https://github.com/102326/DoL-I18n-CLI/tree/5974c50108ba4569df8906ce937852dfa7c6901d)。

| 今天的改动 | 晚上怎么用 |
|---|---|
| `e6b1555`、`fa2b333` 增加分槽检查，拦截改写英文属性、截断变量和移动读取顺序 | 用旧批次检查影响，再核对两个表。`scope.1` 升至 `scope.2`，原有自动项可能转审核 |
| `dd0161c` 增加混排行清单和 `compare-runs` | 直接选复测行。两份同输入分析齐备时，分别查看新增、退出和仍自动但译文或位置改变的记录 |
| 同一提交加强 `verify --prepared` 和冷热联合记录 | 同时核对普通包、诊断包和清单。旧批次失配会停止，不切换当前批次。两次单独成功仍可能联合失败 |

**今天的证据仅限中性数据。** Mac 和 [Windows、Linux 三组 CI](https://github.com/102326/DoL-I18n-CLI/actions/runs/52484214019) 各通过 167 项测试。168 组脚本模拟通过，50,000 次乱序匹配零错配。两组旧规则反例各有 2 条转审核，筛查与重算 ID 一致。`fa2b333` 生成的 44 条试装和 28 条局部试装均能接续。详见 [Mac 验证记录](MAC.md#本轮结果与剩余边界)。

**上次 Windows 实测基线**为 DoL `0.5.12.11 → 0.5.12.13`、隔离 Chrome、ModLoader `2.101.1`。旧记录自动处理 158,830 / 198,095，其中原样继承 158,737、改写 93。58 行混排共 98 次调用，43 行仍检出英文。22 行涉及 `undies`，其中 19 行在逐个宏单测时仅该宏检出英文。今天未用真实数据重算。详见[历史记录](ROADMAP.md#当前进度)。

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

`$c` 指向已有配置，含两版源码 `old`、`new`、旧包 `mod` 和两份编译 HTML `old_host`、`new_host`。以下路径均为占位符。仅有旧包时可先执行 `.\dol-i18n.cmd inspect-undies --mod 'D:\I18n\old.mod.zip'`。

```powershell
$c = 'D:\I18n\pair.json'
.\dol-i18n.cmd inspect-undies -c $c
```

对照两版初始化代码确认槽位归属，再填相对 `game/` 的路径。先确认一张时只传对应参数。两张都选时每版读取 7 个固定依赖和 2 个表，另需读取旧包、版本及编译 HTML。已有局部配置缺依赖会报 `SAMPLE_SCOPE`，保留原样本，改用具备这些材料的独立配置。

```powershell
$u = 'base-clothing/clothing-已核实的第一张表.js'
$g = 'base-clothing/clothing-已核实的第二张表.js'
$scan = .\dol-i18n.cmd inspect-undies -c $c --under-lower $u --genitals $g --json | ConvertFrom-Json
if (!$scan.ok) { throw ($scan.error | ConvertTo-Json -Depth 5) }
$scan.result | Format-List input_id, versions, mod_version, dependency_matches, automatic
$scan.result.slots | ConvertTo-Json -Depth 8
```

先核版本和 `dependency_matches`，逐槽记下 `hosts`、`aligned`、`reads`、`assignments`、`table_issues` 和 `blockers`。同名冲突、读点移位、赋值跨槽或检查顺序不明时，先追原定义。`automatic=false`、`provider_provenance_unverified` 和 `runtime_unverified` 是预期结果。字段对齐只说明静态位置吻合。见[字段解释](CONTRACT.md#内层名称的只读检查)。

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
