# V0.16 五类显示字段审核

0.5.12.13 旧译 → 0.5.13.8。定向挑选 6 个 Passage 的 11 处真实文案，合成 10 组。只在隔离模拟中把两处已继承的同目标链接重新交给审核。入口见 `tools/semantic_display.py` 的 PICKS 和固定输入检查。没有更改正式账本或全库继承策略。

## 从编辑到构建

| 类型 | 位置 | 工作台允许改动 | 实载回读 |
| --- | ---: | --- | --- |
| 普通正文 | 2 | 中文显示句 | 两句由游戏 Wikifier 输出 |
| 选项 | 3 | 标签 | 测试列表逐项 change，值保留 sleep、swim、normal |
| 链接 | 3 | 标题 | 三个目标均保留，同组单处改为“返回卧室”，另一处保留“继续” |
| 随机文本 | 2 | 各四个独立显示字段 | 两组分别命中 4/1/2/2 和 7/1/3/3 次，不推断概率 |
| 动态变量 | 1 | 变量两侧正文 | $rng 分别为 7 和 23 时显示对应值 |

原文提供不可编辑的宏、分隔符、目标、变量和顺序。两条旧随机译文原先因逗号后空格触发 macro，现只取四段中文，用目标英文的分隔符重组。浏览器即时检查，导入时从冻结输入重算再校验。直接互换已有随机译文会被拒，新写的中文是否串义仍需看语境。当前只支持选定形态和中文字符、指定标点，英文专名、数字及更自由的语序仍受限。

浏览器脚本模拟编辑确认 6 处，单处暂缓在重载后仍生效。10/11 时普通构建拒绝并返回 REVIEW_REQUIRED，未生成 ZIP。补齐后 merged 普通构建通过，既未开 trial 也未开 probe。相比旧译 7 处变化、4 处保留，包含分隔符重组。仅限此模块，不能折算全库节省时间或算作人工签字。

“其他”只在显示编辑的人称筛查中排除，保留“尤其他”拦截。旧人物模块 164 组追加“其他”均通过，追加 他、她、尤其他、其他她、人物宏共 820 例全部拦截。新五类也检查空白、插入变量或执行宏、改目标和人称问题。52 项 semantic 测试通过。未发现这些反例被放行，词形规则无法证明意思正确。

## 实载证据与失败

Windows 独立 Chrome 159、GE 9.0.0-rc.6、0.5.13.8 Thalia / Loader 2.102.0。最终包与受测包 SHA-256 同为 `d3307a65beb6f3627477a850c3875ab54fcc58e87603aeeb509c0bfa76af971d`。GE 检出注册位置 25 和顺序，安装存储与版本未能由该观测确定。另由 modUtils 读回 v0.5.13.8-display-simulation-d5dab15702，6 个完整 Passage 摘要及 11 处运行文本吻合。

首次 deskA 只选 Basic，未点击 Start Game，等待链接超时。修正驱动后走 Start → Start2 → 点击“下一步” → Orphanage Intro。未加汉化包的对照点击 Next 到达同一页面。上表其余验证取自已加载的片段，在游戏内定向渲染，未自然游玩所有场景。

**两组无错误门槛均失败。** 两页错误节点为零，但两组各有 3 次 ResizeObserver 提示和 1 个 Event 页面错误。另有天空效果控制台信息，未验完整资源。共同复现不能定因，下一步先在完整资源对照中定位，保留原错误门槛。

本机记录见 `work/v16-denied`、`work/v16-final-build/receipt.json`、`work/arena/deskA`、`work/arena/deskB/0.5.13.8-desk.json` 和 `work/arena/deskControl/0.5.13.8-plain.json`。均不入库。

## 复现

需要本机冻结 work/v10/project.json 和对应缓存、arena 宿主、Chrome、GE_HOME 和 ARENA_PLAYWRIGHT。使用未占用的输出目录。最后两条各自回看 JSON，遇到上述错误会非零退出。

```powershell
python -B -X utf8 tools/semantic_display.py work/my16
node tools/semantic_display_check.mjs work/my16/index.html work/my16-browser
python -B -X utf8 tools/semantic_display.py work/my16-build work/my16-browser/complete.json
$env:DISPLAY_BUILD='work/my16-build'
node tools/arena/drive.mjs work/arena my16game 13:desk
node tools/arena/drive.mjs work/arena my16control 13:plain
```
