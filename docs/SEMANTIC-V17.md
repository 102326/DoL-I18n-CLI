# V0.17 连续审核与宿主资源复核

## 连续审核

Windows Chrome 159 离线工作台可选“处理后跳到下一待审”。Alt+A 确认当前组跟组部分，Alt+D 暂缓，Alt+J 找下一待审。文本框、筛选输入、多选和输入法组合期间停用快捷键。组内尚有待审例外时不自动跳走。全批剩余按位置计数，含暂缓，筛选不会改小总数。正式审核仍走 CLI，页面只做隔离模拟。

0.5.12.13 → 0.5.13.8，复用 V0.16 固定输入。取 exact/trimmed 的 Passage 单一引用、单一候选，按英文外形分层、每层按位置 ID 加 v17/ 前缀哈希排序取前 100，随机文本只有 66。未按新版译文挑选，包含原本已继承的位置。不是全库或待审池的随机样本。

|外形|抽取|可进工作台|留下的原因|
|---|---:|---:|---|
|普通正文|100|85|显示限制 14、正文含结构 1|
|选项|100|85|绑定 6、显示 5、未分出独立值 4|
|链接|100|28|72 不符合简单完整链接，含嵌套或点击时执行部分|
|随机|66|21|外形 29、显示 13、结构复核 3|
|动态变量|100|24|控制部分 43、正文 19、变量数 8、显示 6|

首次遇到引用没有 new_id 导致 KeyError，已改为拒收。初筛可编辑 235/466。变量贴在句首或标点旁会留下空格位或纯标点，旧规则强求每格有汉字。允许原样保留该侧，仍禁止删掉原有中文或改动变量。救回 8 处，达到 243/466（52.15%）。另有括号、性别字等保守限制。223 处留出都与同版社区包逐字相同，包括 name 变 cn_name_cap 等运行依赖变化，不可据此判为误拒。放行中 241 处与参照逐字相同，2 处仅随机参数间空格不同。未做独立逐条语义裁决。

浏览器按组连续确认 235 次覆盖 243 处，7 个重复组少填 8 次。相对逐组确认再手动前进的 469 次操作，本批少 234 次导航。检查输入焦点、筛选跳转、单处暂缓不被组确认覆盖、撤销、重载和中途恢复。按键自动化往返中位 12.77 ms、P95 15.64 ms，仅本次驱动数据，不是人时。53 项 semantic 单测通过。重放模拟日志后普通 merged 构建 243 处、待审 0，包 SHA-256 c23a7a08f746bc29cbb366522aa90c1a9b86d5d2f087a3190c200549e2156401。未实载这份扩样包。

复现需已有冻结缓存和 ARENA_PLAYWRIGHT，使用未占用目录。

```powershell
python -B -X utf8 tools/semantic_display.py --series work/series
node tools/semantic_series_check.mjs work/series/index.html work/series-check
python -B -X utf8 tools/semantic_display.py --series work/series-build work/series-check/complete.json
```

本机保留 work/v17-first、v17-b、v17-c、v17-ui1、v17-build 各阶段，原件不入库。

## V0.16 共同错误归因

沿用 0.5.13.8 Thalia、Loader 2.102.0、GE 9.0.0-rc.6 与 V0.16 原包 d3307a65… 。原测试路由只送脚本和 HTML。诊断模式记录到 Weather.Renderer.Sky 监听 #canvasBanner，并在回调修改画布尺寸。缺失 thalia-game-styles.css 中的横幅布局时出现 ResizeObserver 循环提示。另一个 Event 为未处理的图片加载拒绝，目标 img/ui/weather/thermometer.png。

|work/arena 记录|额外资源|尺寸提示|页面错误|
|---|---|---:|---:|
|trace17 无包|无|3|1|
|css17 无包|仅游戏 CSS|0|1|
|png17 无包|仅本地 PNG|3|0|
|both17 无包|两者|0|0|
|desk17 加原包|两者|0|0|

前 3 次保留原断言失败。两类资源齐备时均到达 Orphanage Intro，原包 6 段 11 处复核通过。未屏蔽错误或改游戏。仍有 style.css、usettings.js、wolfharmony.png 等未命中，非完整资源验收。加包组还有两条 ZIP 已释放控制台信息，与 [V0.1](SEMANTIC-V01.md) 的 GE 读取记录相符，本轮未重新追栈。

按 [V0.16](SEMANTIC-V16.md) 启动，设置 ARENA_DISPLAY_TRACE=1，ARENA_DISPLAY_ASSETS 依次为 thin、css、png、both。只影响 desk 和 plain，默认 both。固定 CSS 摘要，记录实际送出的 PNG 摘要。本批未用设备、正式存档或模型。
