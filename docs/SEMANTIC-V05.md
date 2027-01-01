# V0.5 从旧译到可核对的 TypeB 包

研究入口 `tools/semantic_flow.py` 复用原 CLI 的项目配置、分析缓存、审核决定、包构建和回放。语义目录提供精确位置、风险分流和上下文，只有原审核工作流决定哪些内容入包。不使用模型、游戏运行时或联网服务。

## 从哪里开始

准备现有项目 JSON 或 TOML，至少有 old、new、old_host、new_host、mod，输入要求见 [Windows 指南](WINDOWS.md)。使用两版完整源码或明确的独立文件项目，不用 sample。新工作区与构建输出必须是尚不存在的目录，建议放在被忽略的 work 内。以下以 12.13 → 13.8 为例。目录和原件只在本机。

```powershell
$c = 'work/next138/pair.json'
$w = 'work/my-review'
python -B -X utf8 tools/semantic_flow.py prepare -c $c $w --catalog work/semantic-v02/catalog.jsonl
python -B -X utf8 tools/semantic_flow.py check -c $c $w --next "$w/batch1.csv" --limit 20
```

没有语义目录可省略 --catalog，走原项目审核路径，不生成语义卡片。现有目录来自 [V0.1](SEMANTIC-V01.md) 的历史样本，仍需与旧宿主匹配。prepare 只读已有分析，不覆盖项目 current.json。未缓存时会重算，冷启动效率未测。flow.json 写入后才表示准备完成。

1. 打开 batch1.csv，按 message 在 index.html 中查双版条件、人物和变量变化。卡片中的记录号指总表 review.csv，小表请按 ID 查。不要编辑原总表。
2. 同意唯一候选填 accept，translation 留空。改译填 approve 和正文。暂缓填 defer，会保留在累计表内，仍然待审。不要用 skip 清空未决项。保存为 checked1.csv。
3. 运行以下命令。接续表前面是新任务，末尾带回以往决定。保留这些行，填完另存 checked2.csv。--previous 显式检查上次决定是否遗漏或改写，暂缓可改成明确决定。下一批只跳过有决定的行及 hold，留空行会再出现。--next 写到当前工作目录下的新 CSV，不覆盖已有文件。

```powershell
python -B -X utf8 tools/semantic_flow.py check -c $c $w --review "$w/checked1.csv" --next "$w/batch2.csv" --limit 20
python -B -X utf8 tools/semantic_flow.py check -c $c $w --review "$w/checked2.csv" --previous "$w/checked1.csv"
python -B -X utf8 tools/semantic_flow.py build -c $c $w --review "$w/checked2.csv" --previous "$w/checked1.csv" --out "$w/result"
```

普通构建要求待审和未解释旧项均为零。确需不完整测试包时，显式加 --trial 并换一个新输出目录。查看输出 verified.json 的 profile、目标版本、条数、摘要和 exact 回放。仅有 ZIP 不代表验证完成。入口不会自动检测遗漏的旧表，接续时请带 --previous。小表末尾累计决定会随审核量增长。未填写任何决定的表不能冒充有效审核。

## 审核范围

- confirm 为能精确编译且仍需确认的旧译。sensitive 为带对照页的优先核查项。context 同样要核对，包含无法可靠解析的条件变化，不能批量签字。
- hold 需要单独回到总表查看。本入口按回执拒绝直接 accept，修改队列标签无效。应在审核副本中按 ID 加回这些行，核对后显式决定。原 CLI 不认识额外分流，不能假定所有入口都强制这一规则。
- other 表示目录未给出专项提示的已有候选，no_candidate 表示无候选，可能包含代码。legacy 为单列旧记录。后两类都不能直接当成新增待翻译剧情。
- 判定来自本批真实源码、目标位置与原始候选。不会把另一版社区中文答案送进编译器。目录外仍采用原严格流程。多处同文、无法定位或来源冲突时，不用目录覆盖原决定。

## 本轮真实结果

**整包 0.5.12.13 → 0.5.13.8**　沿用 V0.2 固定输入和 8fad54c7c85cd0a067df 批次。工作目录 work/semantic-v05-main。1867 个目录样本去掉 3 个竞技场特制表达式。1864 条逐项核对 V0.2 的状态、坐标和理由一致，499 原位、143 重绑、1020 拒收、202 跳过。目录审核建议与原 CLI 自动继承是两个维度。642 条可编译正文中原 CLI 已选 492 条，150 条只标注 confirm。

首轮误把 old_host_pos 视为必填，产生 555 个冲突。按 matching.py 的校正位置优先、否则使用原 pos，并在原宿主回读 UTF-16 字节。复查余 1 个真实冲突，同一行关联两个旧引用。另有 87 个多位置、6 个缺少精确原句。历史试跑目录 work/semantic-v05 不作现用入口。

|工作表队列|条数|
|---|---:|
|confirm|150|
|sensitive|245|
|context|429|
|hold|433|
|other|87210|
|no_candidate|105228|
|legacy|16483|

总表 210178 条（193695 个目标加 16483 个单列旧记录），91422019 字节。245 张卡片全部按 ID、行号和页内锚点回查，包含 V0.4 全部 120 条。目录内另有 513 条属于原自动继承，包括原流程自己已能定位的部分重复项。

本批仅使用作者明确接受的三个移位旧译。first.csv 只含苹果一句，跨进程累计 accepted.csv 加入农场货车和服装图标两句。首次剩 193694 条，累计后剩 193692 条、未解释旧项 90496 条，两种计数有重叠。普通构建返回 REVIEW_REQUIRED 且未创建 ordinary 输出。显式试验包含 107591 条、14535 个目标，核对 25 个壳成员。直接读取 ZIP 以目标类型、目标名、坐标、原文和译文逐项扣除原自动 107588 项及三项决定，无多余或缺失。ZIP SHA-256 为 224b4f7b3fc1f609844bd2379c8caec90b259e05c208df5f76c7d9624eb8f004。

下一张表 next.csv 为 10034 字节，20 个待审确认和 3 个原决定。原 CLI 独立 validate --resume --dry-run --review 再读为 3 项批准。继续时另存编辑副本，--previous 指向 accepted.csv。小表减少一次打开的内容，不等于免审或工时降幅。

**独立开局模块 0.5.12.11 → 0.5.12.13**　work/semantic-v05-start 不带目录，复用 [M3 实际审核](M3-MODULE.md)。32 项自动，首批 9 个决定仍剩 5 项，普通构建正确拒绝。累计 14 项决定后待审及未解释均为零，普通包 36 条、2 个目标，ZIP SHA-256 为 61898c9288d7d906a3bf8650f8557054cbbd42a9c6202d7685dbca381b4f03a4，与 M3 已验收包逐字节一致。未重复启动游戏，不能据此认定 13.8 整包实载或验收通过。

定向回归运行 `python -B -X utf8 -m unittest discover -s tests -p 'test_semantic*.py'`。当前主要瓶颈是每次审核都需全项目加载校验，以及缺少把无候选展示文案和内部代码分开的可靠统计。仍为仓库工具，未发布。
