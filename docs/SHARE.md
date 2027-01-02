# DoL-I18n-CLI v0.2.0 | 中文使用说明

给维护 DoL 汉化包的译者和 Mod 作者。它能比较两版游戏源码、找回旧译、生成审核表，并把审核后的文本写入新版 ModI18N TypeB 包。离线使用，不调用翻译模型。

## 安装和升级

完整解压到可写目录。不要把工具 ZIP 装进 ModLoader。
需要 Python 3.9 或更新版本，无需安装第三方 Python 库。Windows 可用 py -3 --version 或 python --version 检查。
本版不含游戏、社区译文、ModLoader、ModI18N 原包和研究工作台。请自备有权使用的材料。
升级请另解压到新目录，保留旧工具、原包、配置、完整审核表和输出。版本变化会生成新批次，旧决定请先复核，不要直接覆盖新表。

## 先用一分钟检查环境

Windows 双击 demo.cmd，在解压目录下新建独立的 demo 子目录。看到 PASS 即说明 50 条自造样例已完成校验。
也可以在解压目录打开 PowerShell，执行以下命令。演示目录必须不存在。

    .\dol-i18n.cmd --version
    .\dol-i18n.cmd demo ".\我的演练"

其他平台可用 python3 -X utf8 dol-i18n.pyz 替换上面的 .\dol-i18n.cmd。演示包不能用于真实游戏。

## 第一次迁移

准备旧版和新版的源码目录（各自包含 game 文件夹）、对应的未翻译编译 HTML、旧版明文 ModI18N ZIP。
原包根目录需有严格 JSON 的 boot.json、i18n.json。只有游戏 HTML 时不能代替源码。
下面用 PowerShell 演示。把 D:\I18n 下的路径换成你的材料，配置和输出放在游戏目录外。

    .\dol-i18n.cmd prepare -c ".\pair.json" --old "D:\I18n\old" --new "D:\I18n\new" --old-host "D:\I18n\old.html" --new-host "D:\I18n\new.html" --mod "D:\I18n\old.mod.zip"
    .\dol-i18n.cmd doctor -c ".\pair.json"
    .\dol-i18n.cmd run -c ".\pair.json"

prepare 生成试装包和本地检查清单。run 输出分析目录、差异预览与审核副本路径。要沿用同一批次，请保持配置与输入不变。
把完整审核副本另存为 my-review.csv，使用 UTF-8 并按文本导入。保留所有行和标识列，只改 action 和 translation。
accept 采用已核对的唯一候选，approve 使用你填写的译文，skip 明确跳过该目标，retire 仅处理已确认不再适用的旧记录。拿不准就留空。

    .\dol-i18n.cmd validate -c ".\pair.json" --review ".\my-review.csv"
    .\dol-i18n.cmd build -c ".\pair.json" --review ".\my-review.csv"

出现 REVIEW_REQUIRED 请继续核对剩余位置和未解释旧记录。每次接续都传入累计审核表。普通构建通过后按终端显示的路径取包。
如果只想看新旧版本的差异，用 sample --help 了解选样。选样项目只能试装。

## 可选的增量试验

    .\dol-i18n.cmd build -c ".\pair.json" --incremental

同时生成严格试装包、兼容试验包和 remaining.csv。兼容包会带回更多未经审核的旧译。两包只选一份在独立游戏环境验证。
普通版和诊断版也不要同时启用。不要把 trial、UNREVIEWED 或诊断包当成审核完成的译包分发。

## 更新和注意事项

本版提供选样、差异定位、累计审核、结构检查和 TypeB 回放，修复了便携包缺少增量迁移模块的问题。
构建成功不保证语义和游戏行为正确。请复核人物指代、链接跳转、条件分支与物品检索。保留能回退的原包。
使用可信的旧包。工具会沿用其中的脚本，不能证明第三方代码安全。审核表、诊断和输出可能带有本地路径、游戏正文和译文，不要随工具分享。
更多参数见 --help 和对应命令的 --help。许可证与来源见 LICENSE、NOTICE.md 及 dol_i18n/extractors/LICENSE。
