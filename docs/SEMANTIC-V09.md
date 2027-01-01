# V0.9 人物模块合并审核和普通构建

仅做模拟审核。Windows、DoL 0.5.13.8 Thalia、ModLoader 2.102.0、Chrome 159.0.8154.113、Gold Experience 9.0.0-rc.6。继承来源为 0.5.12.13，详见 [V0.8](SEMANTIC-V08.md)。

## 怎样使用

在已有本机固定输入的仓库根执行，换用新目录。要有原 V0.6 运行清单、V0.7 风险表、V0.8 实载规格及 M2 试验包。源码或规则变化后重新生成本批表，不改旧表 run。review.py 参与 CLI 运行指纹，旧项目重新分析也会生成新运行号。

~~~powershell
python -B -X utf8 tools/semantic_actor_module.py work/v09-next
# 复制 groups.csv 为 sim.csv，参照 positions.jsonl，保留只读列，仅填 action
python -B -X utf8 tools/semantic_actor_module.py work/v09-next work/v09-next/sim.csv simulation
~~~

- 按 pair 查看组内全部位置。approve_group 仅针对表上绑定的这一组、这一稿。空白或 defer 仍待审。不能跳过依赖。V0.8 的 reference 文本意见不能直接批准。输出目录按决定摘要独占，失败后改正决定或换新目录，保留首个失败。
- 本次只在 simulation 下展开模拟决定。单独运行指纹、独立账本、版本名含 simulation。模拟写入的 approved 仅为工程验证，不得作为真人决定导入历史。未运行 reviewed，未改整包审核。产物沿用 ModI18N 标识，不能叠装或覆盖日用整包。
- 工具复用 review.finalize 与 pack.build，profile 为 merged，trial 和 probe 都关闭。模块只含原始位置已确认的 193 条及配套 Widgets Text 727 条。后者是一份固定的运行依赖，非 727 条新获批准的社区译文。旧账只核对本模块的 193 条来源。未批量跳过其余旧账。
- 现阶段为锁定组合的单独入口。复核原宿主、源文件清单、旧包、作用域、试验包候选、逐位置调用顺序、完整译后 Widget 和目标正文摘要。ZIP 往返仍查 UTF-16 原文、重叠和包壳。只有整组加匹配宿主才能识别该证明，脱离源码的独立 ZIP 检查不能代替它。改任一条、增加目标或换版本都需重新取证。未推广到混合整包。

## 审核工作量

193 个位置分成 164 组，其中 146 个单例、18 个重复组覆盖 47 个位置。按组填意见少填 29 次（15.03%），加一次固定 Widget 依赖确认共 165 次。展开后逐位置 920 项，待审 0、未解释 0，仅指模块模拟账。没有减少真人签字或实测用时。

## 另 51 条为何保留

244 条均有单个旧绑定。全量核对后 193 条满足既有范围证明，另 51 条不导出。1 个被排除的位置与入组样本同文同译，验证不能用同文代替位置。work/v09/scope.json 保留逐 ID 分类。

- no_block 29 条、12 个 Widget Passage。按 widget_index.definitions 的实际返回点追查，旧版均因带连字符的 Widget 名不满足头部语法而整段失去索引。新版 26 条同因，3 条在定义内遇到 MACRO.match 失败。失败点未必就是目标句。未改解析器，不推断 29 条都安全。
- prefix 22 条、19 个目标。两版能定位范围，但目标前的宏序列全部有变化。9 条差异集中于 if 或 elseif，其他包括人物选择、状态写入、链接、定义或宏名差异。没有证明所有改动都作用于目标，不自动继承。
- 初查曾把可选 old_host_pos 当必填引发 KeyError。按原匹配器以 pos 兜底并回查真实旧包原文和译文，不猜偏移。

## 构建与实载证据

- 模拟模块运行 be938d096d424bb9b78b87d6c6050681e0eb48363e993164d148c2048ebb0850。work/v09/simulation/5075aa1b4c9c782e/receipt.json。ZIP SHA-256 为 abd324885aa3f1e03c2f966bd6817e6855ad5d50065056c539b34a45b2444ae6。补上译后 Widget 与调用序列独立复核再构建，ZIP 字节相同。
- 从 V0.8 载体将唯一旧试验 ZIP 替换为新包，确认原包字节不存在。work/v09/actor.html SHA-256 为 8e5475d33b2d591fbf0ed4ea89fdeea199d9bd9f8fdd1d7f0ea8f0efa34b5c54。正常欢迎、菜单往返、唯一 ModI18N、Local 来源、版本和顺序通过。174 项正文摘要核对成功，169 项与整包不同。按新包重新定位 193 处。
- 真实引擎 Start 页 Wikifier 片段回放。172 his、21 he，五种代词 × 初见开关，直接 1,930 组、切换 1,930 组，分别 945 次消耗初见。另 40 个基础人物、14 个隐藏调用检查。逐项比较英文执行、中文输出与独立逐宏结果，人物、临时与局部变量、随机和回合均符合。work/v09/trialA/evidence.json 与 V0.8 trialC 相同（b248ca46…），独立载体和启动记录见 trialA-run.json、trialA/menu-ready.json、trialA/loaded.json。进程正常退出，端口核清，释放纯缓存 27 文件、8,223,734 字节。
- 故意选错人检出 193/193，故意漏调用仅句末状态抓到 171/193，另 22 条靠调用序列拦下。未观察到新增失败，未实测自然剧情、中文语义准确率或其他版本。
- work/v09/checks 保留实包负例。漏审、改稿、跳过、旧批次、额外位置均拒绝，删 Widget、删调用、移动偏移均无法重放。全套 unittest 306 项，305 通过，1 跳过。未向仓库提交游戏、译包、审核输入、Profile 或原始记录。
