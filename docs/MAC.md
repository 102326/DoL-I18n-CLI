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

## 先跑这两项

从仓库根目录执行。测试会自行建立临时目录。

```sh
python3 --version
python3 -B -m unittest discover -s tests -p 'test_lower_names.py' -v
python3 -B -m unittest discover -s tests -p 'test_sampling.py' -k sample_symlink_rejected -v
```

本次交接时第一组有 14 项。第二项在 Windows 因无法创建符号链接而跳过。能创建链接时，CLI 应以 `LINK_INPUT` 拒绝链接输入。若仍跳过，记录原因，不能算验证通过。有 Node 时可加跑 `python3 -B -m unittest discover -s tests -v`。全程都无需打开游戏。

## 最有价值的下一步

[两版实测](ROADMAP.md#当前进度)发现，保留宏调用和翻译宏的输出是两个不同问题。58 条新增改写在指定条件下都有下装中文名，其中 43 条仍含英文词。22 条调用了 `undies`，其中 19 条只有这个宏单独测试时检出英文。优先排查它，暂不放宽自动继承。

1. 从 [test_outer_call_does_not_authorize_an_inner_slot_or_its_assignment](../tests/test_lower_names.py) 开始。它构造两种内层读取。外层 `lower` 的字段可原样继承，显示行可改写，内部赋值仍待审。把未批准赋值塞回包里，项目回放须报 `UNSAFE_TEXT`。测试中的摘要替身只用于中性样本。
2. 用中性对象分开模拟 `under_lower`、`genitals` 及两者均不可用时的原描述分支。两个槽位都要检查是否具备各自的名称提供者。缺字段、空串、类型不符时用本槽原名。保留原控制流、先行服装检查和临时输出写入，不能把赋值换成会立即显示的打印宏。
3. 在 [lower_names.py](../dol_i18n/lower_names.py)、[matching.py](../dol_i18n/matching.py) 核对候选入口，在 [review.py](../dol_i18n/review.py) 和 [pack.py](../dol_i18n/pack.py) 核对审核与回放。加入跨槽误配、重复位置、漏掉提供者、调用移位的反例。保留普通 `lower` 的独立判定。

这两个槽位的旧包字段分别有 54、9 条，其中 53、8 条仅满足追加字段的文本形式。它们尚未具备宿主和数据来源证明。Mac 上可完成反例、静态规则和差异说明，保留真实输入的放行条件。回到隔离 Windows 再核对两版字段初始化、裁剪与克隆、宏内读点、显示和缺失回退，复量夹英文的行数，并比较随机数消耗和状态。不要把中性测试或候选数算作真实继承收益。
