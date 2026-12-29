# macOS 离线开发

只需要工具仓库和 Python 3.9 以上版本。以下检查使用自造数据，无需下载游戏、汉化包、真实 HTML 或浏览器资料。完整中性测试里的 JS 探针模拟需要 Node 22 以上版本。

## 从开发分支接续

保留三条长期分支。`main` 是主线，`dev` 用于常规开发和实测，`dev-mac` 用于 Mac 上的静态分析和中性测试。直接在对应分支接续。不要每次开工都另建分支。

已有仓库先看 `git status -sb`。如有尚未保存的改动，先处理本地工作。工作区干净时执行以下命令。第一次切换时，Git 可从唯一的同名远端分支建立跟踪。

```sh
git fetch origin
git switch dev-mac
git merge --ff-only origin/dev-mac
git log --oneline --left-right origin/dev...HEAD
```

两侧起点相同时最后一条没有输出。若只有 `<`，核对后可用 `git merge --ff-only origin/dev` 接入新进展。若两边都有提交，保留本地工作，逐项比较差异。不要强制覆盖另一端。没有本地仓库时，先用 `git clone --branch dev-mac https://github.com/102326/DoL-I18n-CLI.git`。

## 优先回归

从仓库根目录执行。测试会自行建立临时目录。

```sh
python3 --version
python3 -B -m unittest discover -s tests -p 'test_lower_names.py' -v
python3 -B -m unittest discover -s tests -p 'test_undies.py' -v
python3 -B -m unittest discover -s tests -p 'test_sampling.py' -k sample_symlink_rejected -v
node tests/undies.cjs
```

当前前两组各有 22 和 16 项。符号链接测试会尝试创建临时链接，CLI 应以 `LINK_INPUT` 拒绝链接输入。无法创建链接时记录跳过原因。完整回归用 `python3 -B -m unittest discover -s tests -v`。JS 模拟已包含在第二组，单独执行可读到组合数。

## 本轮结果与剩余边界

[上次 Windows 实测](ROADMAP.md#当前进度)的 58 条新增改写在指定条件下都有下装中文名，其中 43 条仍含英文词。22 条调用了 `undies`，其中 19 条只有这个宏单独测试时检出英文。旧包两个内层表各有 54、9 条字段，53、8 条仅满足追加字段的文本形式。以上是旧实测记录，本轮没有打开游戏或真实译包。

1. [中性 JS 模拟](../tests/undies.cjs)逐槽指定分支。每个名称分支覆盖 4 种提供者组合、2 种索引状态、10 种字段状态，原描述分支另测 8 组，共 168 组。缺字段、空串或错类型时使用本槽原名。检查必须先于读取，写一次临时输出，最后显示一次。两槽都不可用时保留描述、随机数消耗和最终状态。此模拟不决定真实分支优先级。
2. [候选、审核与回放](../tests/test_lower_names.py)分别检查独立外层字段、无授权内层表、跨槽写入、提前打印、漏掉提供者、宏移位和截断词条。未许可的内层写入不能用 `accept`、`approve` 或伪造外层角色通过。直接塞回包的完整违规赋值在项目回放报 `UNSAFE_TEXT`。摘要替身只存在于中性测试。
3. [只读诊断](../tests/test_undies.py)核对两版路径、唯一宿主、UTF-16 坐标、重复属性、重叠位置、先行检查、互斥分支和额外读取。单独核对旧批次时，若使用的基线文件被修改会报 `BAD_CACHE`。分槽检查不生成输出包。

在 Python 3.9.6 和 Node 26 上全套 143 项通过，包含符号链接检查。另跑 `python3 -B tools/check_shuffles.py --rounds 1000`，50,000 次逐条对账零错配。

**旧版差异复现。** 在临时目录取 `2cd1d21` 的工具，用两组中性项目分别生成旧批次。每组有三个旧自动项。第一组改写 `name_cap`、把 `undies` 移过名称读取、翻译普通描述。第二组只替换槽位子串、只替换拼接名称里的后半个字面量、翻译普通描述。先对旧批次运行 `inspect-undies --baseline`，再用当前规则重跑同一输入。每组前两项转审核，普通描述保留。两组中预测和实际转审核的目标 ID 均一致。

**下一步在个人 Windows 上进行。** 按[分槽检查](WINDOWS.md#分槽检查)检查原批次影响和两个名称表的来源，核对真实执行顺序、索引修复、缺失回退及英文残留。两槽的字段和赋值继续待审。不能把候选数或模拟结果计为实际收益。
