# 同一份消息目录，两个交付出口｜最小原型

**裁决：先保留路线 1 作为默认候选出口。路线 3 只保留研究样本，暂不立项独立运行时。** 这次 TypeB 只负责定位和安装展示表达式，没改食物字段，达到了本题相同的业务效果。不能推论它在多语言切换、大型共享词表或所有第三方冲突上都能胜任。

## 对照是什么

Windows Chrome 159.0.8154.113，Playwright 独立无头实例、临时上下文、拦截本地资源请求，GE 9.0.0-rc.6 的 inspectLoadedMods 辅助核顺序。两版都是实际游戏和 Loader 2.102.0 隔离载体，.13.8 使用 Thalia 的 SugarCube 2.36.1+2，.14.8 是英文实验载体 2.36.1+34。固定宿主 SHA-256 前缀 f6659c9a6f93、9ec0fd7c0c27。使用 M2C 相同的 23 个本地基础包，移除原汉化，未带 UI、美化或存档。不是玩家整合包安装验收。

- 目录仅一条两版都存在的社区沏茶句、男性与女性指代、两组受控人物所有格、两项食物标签。目录没有版本偏移。英文段名与代码锚点属于绑定层。读取 .13.8 原包取一个句对及原壳，不迁全库，未调用翻译模型。
- 路线 1 使用真实 ModI18N 原壳及新的三条 TypeB，按目标重新计算位置。表达式内嵌小表，只在显示处读取。不能大规模复制内联表。
- 路线 3 是独立 preload 包 ArenaDisplay，按唯一段名和唯一原片段检查后局部提交，使用冻结私有字典和只读查询函数，无游戏对象代理、克隆或全局渲染钩子。冲突按目标拒绝。本实验不是通用 AST 或对所有调用者的证明。
- 两条路线都让原 he、his 在原位置执行一次，只替换输出。persons 保留调用 person 和原始临时写入，改最后的打印。journalInventory 保留原始取值，只改提示文字。两项复数刻意加测试标记以检出单复分支颠倒，其余 168 项沿用原值。仅测试受控文本，未支持任意外来字符串。
- 第三方反例用独立 ArenaPrior 的 Twee 整段覆盖，先改同句中的一个词，再加载译包。未模拟只改变外层条件、同文多处、后加载再次覆盖或动态重定义。

## 业务验收

|游戏|原版对照|路线 1|路线 3|先改正文后分别加载 1、3|
|---|---|---|---|---|
|0.5.13.8|英文，405/405|中文，405/405|中文，405/405|两者均保留上游英文改动，另两处仍生效，均 405/405|
|0.5.14.8|英文，独立测得 405/405|中文，405/405|中文，405/405|两者均保留上游英文改动，另两处仍生效，均 405/405|

每版相同输入 98 个键的 405 个“键、英文分词”对。逐次比较 marketFilter 返回的完整 ID 列表和顺序，同版一致。两版求值各自的英文词，没有预填 .14.8 的查询结果。170 项库存测试 0、1、2、1000，实际 journalInventory 宏输出节点数量、tooltip、数量缩写符合预期。整个 setup.foodstuff 摘要同版一致，本次运行前后键对应对象身份保持不变。没有测试真实交易或中文搜索。

10 个业务场景均通过。正式场景从 Start 正常欢迎确认进入，取运行时真实正文和宏在独立容器中求值，并非玩到沏茶剧情。男→女→男切换为受控状态，逐步核对人物索引、原输出、中文、临时变量和 intro。另用原 He 连读证明初见从 1 到 0 且第二次仍为 0。6 个独立 CDP 调用断点观测（两版各空白及两出口）在一次沏茶片段和一次 persons 中依次命中 he、his、persons、person 各一次。断点只用于观察，未重写 handler，不作计时。临时值仍为英文。

路线 3 有逐目标 anchor 拒绝和两个 applied 回执。路线 1 经正文、输出回读确认没覆盖改句，未获得相同粒度的拒绝回执。**差异首先是可诊断性。** 两版同一目录重建都能复现，没发现必须引入额外运行时才能完成的显示需求。

## 新建测试档与撤回

四组（两版 × 两出口）均从一次性空环境正常点击 Start Game，经 Start2、Orphanage Intro 到 Bedroom。确认空槽及非铁人后用游戏 Save.slots API 保存测试档，关闭原文档，同一临时浏览器上下文换回不含译包的基线页面，读回同一槽。4/4 回到 Bedroom，存档归属、食物名称与数量一致，原包列表不再含测试译包，额外查询函数不存在，沏茶句和红玫瑰复数恢复英文。没有删除或修改用户档。验证的是本地装配移除后重开，不是管理器热卸载、跨版本存档或所有物品完整性。

## 首败、噪声及范围

- 最初沿用宿主 p0 的包单与 M2C 不同，改为核对 23 个种子逐包摘要。初次 GE 调用缺少 version 被拒。用 Story.get 查两个已注册的 Widget 得到错误占位，改查 tw-passagedata、Macro.has 和真实行为，未放宽正文检查。存档初测等待函数漏传目标段名，超时发生在写档前。保留这些首次失败。
- GE 匹配注册和相对顺序，本地嵌入包的安装存储状态 unknown，ModI18N 版本在该探针亦可能 unknown。另核输入包 SHA、getModAndFromInfo 版本和实际显示。没有借此宣称 IndexedDB 安装成功。
- 每组业务均有一个未定位的 Event，隔离载体未提供全部图片，控制台有天气和绘制错误。.13.8 各业务组均出现 3 次 ResizeObserver 通知，.14.8 无该提示。TypeB 组另见两条 ModZipReader zip was released，原因未定。保留错误，不宣称无故障。未进行性能 A/B，不据包大小或启动单样本作速度判断。未测 CE、Next、The Hand、MapleBirch、枯木实装及 Android。
- 同题中的 TypeB 表达式是研究编译器生成的可执行代码，不能直接送入现有人工译文回收，也不能据此放宽正式审核。正式接入前须验证语法边界、消息转义、同文和外层变化并补充交付后回读。只在共享数据重复或新的动态消费者出现可复现障碍时再讨论独立运行时。

## 复核

私有材料留在忽略目录。Windows 本机使用 Python、已有 Playwright、Chrome 与 GE RC.6。实验参数为脚本路径和受信任的固定输入，禁止从不明目录装载脚本。以下为复现示意，先设好 LAB514（固定实验宿主目录）、GE_HOME 和 ARENA_PLAYWRIGHT（已安装模块绝对路径），选择全新输出目录。每批结果目录独立。

~~~powershell
$root = 'work/arena-new'
python -B tools/arena/build.py work/next138/pair.json $env:LAB514 work/m1p/full-cases.json work/m2c/after-guard.json $root
node tools/arena/drive.mjs $root business 13:base 13:typeb 13:hybrid 13:typeb-prior 13:hybrid-prior 14:base 14:typeb 14:hybrid 14:typeb-prior 14:hybrid-prior
python -B tools/arena/compare.py $root business
$env:ARENA_CALLS='1'
node tools/arena/drive.mjs $root calls 13:base 13:typeb 13:hybrid 14:base 14:typeb 14:hybrid
$env:ARENA_CALLS=$null
$env:ARENA_SAVE='1'
node tools/arena/drive.mjs $root save 13:typeb 13:hybrid 14:typeb 14:hybrid
$env:ARENA_SAVE=$null
~~~

本次实际记录在 work/arena。a、b、c、g 是早期诊断，d 和 e 用 compare.py 联合回读，f 为独立调用，h 为存档与恢复。复核应检查每批文件齐全、无 failure 和具体断言。不要跨版本复用首屏缓存或混用输入。没有进入常规 CLI、正式审核或发布。
