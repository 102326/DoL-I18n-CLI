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
python3 -B -m unittest discover -s tests -p 'test_assist.py' -v
python3 -B -m unittest discover -s tests -p 'test_history.py' -v
python3 -B -m unittest discover -s tests -p 'test_lower_names.py' -v
python3 -B -m unittest discover -s tests -p 'test_undies.py' -v
python3 -B -m unittest discover -s tests -p 'test_regression.py' -v
python3 -B -m unittest discover -s tests -p 'test_verification.py' -v
python3 -B -m unittest discover -s tests -p 'test_sampling.py' -k sample_symlink_rejected -v
node tests/undies.cjs
```

`test_history.py` 覆盖[增量审核](INCREMENTAL.md)、历史表、标题展开和输入变化拒绝。另有服装名称、内层槽位、规则变化、试装与诊断观测。符号链接测试会尝试创建临时链接，CLI 应以 `LINK_INPUT` 拒绝链接输入。无法创建链接时记录跳过原因。完整回归用 `python3 -B -m unittest discover -s tests -v`。JS 模拟已包含在内层槽位测试中，单独执行可读到组合数。

`test_assist.py` 用中性数据验证[分批翻译](ASSIST.md)，包括标题和编号、脚本边界、审核决定续接及只读复查。此测试不需要 Windows 的审核表或游戏文件。

## 本轮结果与剩余边界

[上次 Windows 实测](ROADMAP.md#当前进度)的 58 条新增改写在指定条件下都有下装中文名，其中 43 条仍含英文词。22 条调用了 `undies`，其中 19 条只有这个宏单独测试时检出英文。旧包两个内层表各有 54、9 条字段，53、8 条仅满足追加字段的文本形式。以上是旧实测记录，本轮没有打开游戏或真实译包。

1. [中性 JS 模拟](../tests/undies.cjs)逐槽指定分支。每个名称分支覆盖 4 种提供者组合、2 种索引状态、10 种字段状态，原描述分支另测 8 组，共 168 组。缺字段、空串或错类型时使用本槽原名。检查必须先于读取，写一次临时输出，最后显示一次。两槽都不可用时保留描述、随机数消耗和最终状态。此模拟不决定真实分支优先级。
2. [候选、审核与回放](../tests/test_lower_names.py)分别检查独立外层字段、无授权内层表、跨槽写入、提前打印、漏掉提供者、宏移位和截断词条。未许可的内层写入不能用 `accept`、`approve` 或伪造外层角色通过。直接塞回包的完整违规赋值在项目回放报 `UNSAFE_TEXT`。摘要替身只存在于中性测试。
3. [只读诊断](../tests/test_undies.py)核对两版路径、唯一宿主、UTF-16 坐标、重复属性、重叠位置、先行检查、互斥分支和额外读取。单独核对旧批次时，若使用的基线文件被修改会报 `BAD_CACHE`。分槽检查不生成输出包。

在 Python 3.9.6 和 Node 26 上全套 167 项通过，包含符号链接检查。另跑 `python3 -B tools/check_shuffles.py --rounds 1000`，50,000 次逐条对账零错配。

**旧版差异复现。** 在临时目录取 `2cd1d21` 的工具，用两组中性项目分别生成旧批次。每组有三个旧自动项。第一组改写 `name_cap`、把 `undies` 移过名称读取、翻译普通描述。第二组只替换槽位子串、只替换拼接名称里的后半个字面量、翻译普通描述。先对旧批次运行 `inspect-undies --baseline`，再用当前规则重跑同一输入。每组前两项转审核，普通描述保留。两组中预测和实际转审核的目标 ID 均一致。

**只用已有分析对账。** 对上述两组批次运行 `compare-runs`，每组各记录两条 `retained → unresolved` 和一条 `retained → retained`。另用 20,000 条中性记录模拟倒序及一进一出。两侧自动总数均为 10,000，旧记录和目标行分别检出新增 1、退出 1、保持不变 9,999。独立乱序、重新编号、两个 `Open` 互换、位置和译文变化、同一目标来自两份字典等反例见 [test_regression.py](../tests/test_regression.py)。

**接续旧试装。** 用 `fa2b333` 生成 44 条中性试装和 28 条自定义版本的局部试装。新工具按原批次核验普通包及诊断副本。默认复用和显式 `--no-cache` 均通过，每个工作目录原有的 29 个文件摘要均未改变。再测普通包丢失、替换副本、试装版本漂移、下载中断、时间重叠、缓存倒序和选包来源变化。两个单次核对通过时仍可留下整组失败记录，见 [test_verification.py](../tests/test_verification.py)。

**Windows 已接续到 `scope.3`。** [分槽实测](WINDOWS-HANDOFF-2026-12-29.md)已核对两槽的初始化、读取和缺失回退。Mac 按页首步骤核对 `origin/dev` 后再接续，避免在 `scope.2` 上重复实现。新用例在 `test_undies.py`，已包含重复赋值挪位、跨槽、单表漂移和普通包脱离宿主的反例。

**`scope.4` 已验证称呼。** [人物对照](WINDOWS-HANDOFF-2026-12-29.md#人物称呼)已分开核对显示、选人、首次介绍和缓存读取。Mac 用 `python3 -B -m unittest discover -s tests -p test_pronouns.py -v` 验证中性反例。重点看同一原文缺一处、分支互换、同名覆盖和脱离宿主的检查。真实游戏和汉化包留在个人 Windows。

**`scope.5` 已验证匿名描述。** 快进接续 `origin/dev` 后运行 `python3 -B -m unittest discover -s tests -p test_descriptions.py -v`。有 Node 时包含中性 JS 显示模拟。缺表、错位、同译冲突、配套称呼缺失和 `monk` 误用各有反例。下一步可在中性用例中比较随机选择前后的调用次数与临时输出。见[实际覆盖与未测项](WINDOWS-HANDOFF-2026-12-29.md#匿名人物描述)。
