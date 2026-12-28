# 选样与审核验证记录

2026-12-28，开发版 `0.2.0.dev0`。全部输入为自造中性数据。没有打开游戏，没有使用社区译文、存档或真实版本源码。

## 可复跑的最小流程

在新的工作目录中完成以下操作。第一次 `demo` 会构造两版各 50 条的夹具和只用于本机静态测试的 HTML。已有演练目录不会被覆盖。

```powershell
$root = '.\work\neutral'
$c = '.\work\check\pair.json'
.\dol-i18n.cmd demo $root
.\dol-i18n.cmd sample -c $c --old "$root\v1" --new "$root\v2" --mod "$root\old.mod.zip" --old-host "$root\v1.html" --new-host "$root\v2.html" --file 'a/menu.twee'
.\dol-i18n.cmd prepare -c $c
.\dol-i18n.cmd verify -c $c --prepared
```

| 本次观测 | 结果 |
| --- | --- |
| 两版只选 a/menu.twee | 旧 30、新 28。范围外旧译 20 条 |
| 旧样本里另有两条未匹配 | 实际移到了未选文件，留在 unpaired，退役列表为空 |
| 编译 HTML 提供唯一依据 | 新版选中 28 条。FileAction 和 ShopStatus 分别保留“打开”和“营业中” |
| 未提供编译 HTML | 28 条转人工候选，不能生成可加载包 |
| 缺旧版 HTML、有新版 HTML | 人工确认一条后，仅此条进入试验包 |
| 构建完整包 | 样本项目拒绝，返回 SAMPLE_TRIAL_ONLY |
| 改未选源码，再改已选源码 | 前者复用缓存，后者拒绝旧包验收 |
| 同名脚本 | 重复或编译标记指向其他目录时阻止入包。标记只有文件名时转人工 |
| 旧 TypeB 文件名与路径不符 | 不进入候选 |
| 跨批次审核 | 同文不同译保留。重复项和改写项排除，段头改变标记上下文变化。建议表不能直接批准 |

`differences.txt` 对同一段落或脚本只展示一次差异，审核仍逐项进行。4,000 行中性脚本中只改一行可以定位到变化位置，1,200 行大段替换会显示截断标志。这里没有测算真实译文复用率或人工节省时间。

## 中性浏览器演练

单独在本地运行了 [P0 使用的通用加载器和 TypeB](P0.md) 与手写页面。新 CLI 显式选择 `widgets/labels.twee`、`widgets/status.js`。两处同文标签分别为文件操作和营业状态，另外两条脚本文本的 UTF-16 位置为 7 和 34。试验版号含 `-sample-`。浏览器使用全新临时配置。

| Chrome 159 / ModLoader 2.101.1 | 首次 | 刷新后 |
| --- | --- | --- |
| 来源 | Local | Local |
| 进入时的状态 | FileAction | ShopStatus |
| 点击后的文字 | 营业中 | 打开 |
| 页面核对 | 4/4 | 4/4 |
| 缓存 | miss | hit |

在两次加载中分别点击导出按钮，各得到一份诊断 JSON。CLI 用 `--pair` 和 `--captures` 分别核验，两次均确认 4 条精确替换与相同加载来源。浏览器和上游运行组件不随本项目分发。CI 另用 Node 模拟宿主检查 28 条样本和失效条件，不包含上述浏览器实测。

## 本地回归

Python 3.9.6、Node 26 下 65 项测试通过。随机种子 122850，50 条中性预期重复独立打乱 CSV 和 JSON 共 1,000 轮，50,000 次核对零错配。

```powershell
py -3 -B -m unittest discover -s tests -v
py -3 -B tools\check_shuffles.py
```

真实两版本的覆盖、目标索引、Mod 组合及实际交互仍需按 [Windows 指南](WINDOWS.md) 在具备授权的个人环境单独验证。
