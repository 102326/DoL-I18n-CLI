# CLI 数据约定与 P0 验收

工具只在本机处理给定材料。通用参数 `--json`、`--events`、`--config` 可以放在子命令前后。其他参数放在子命令后。`init` 生成 JSON 配置，Python 3.11+ 也可以读取同名字段组成的 TOML 顶层表。

## 局部样本与完整输入

`sample` 完成局部分析并保存项目。也可以直接给首次 `prepare` 传 `--file`，或同时指定 `--old-file`、`--new-file`，命令见 [Windows 指南](WINDOWS.md)。下方是同时指定共用脚本与迁移文件的配置示例。

```json
{
  "old": "../v1",
  "new": "../v2",
  "sample": {
    "old": ["a/menu.twee", "shared/status.js"],
    "new": ["b/menu.twee", "shared/status.js"]
  }
}
```

- 两侧清单均不能为空。相对路径可用正斜杠或反斜杠，排序后计入批次。保留完整文件、原行号和 JS 上下文。目录直接查找指定文件，源码 ZIP 检查成员目录，只读取选中的内容和版本。多根有歧义时请改用目录。范围外源码内容变化不会使缓存失效。
- 分文件词典按旧侧清单查找对应路径。可给词典根目录、常规 CSV ZIP 或单份文件。单个 JSON、旧包中的 i18n.json 和显式提供的编译 HTML 仍需读取整个容器。仅选定的旧侧路径或 TypeB 目标参与对账。HTML 只保留需要的正文，检查选中键的重复和位置。完整宿主需由使用者提供，局部 HTML 无法证明其他位置没有冲突。
- `summary.sample.excluded_refs` 是从已打开的词典内排除的旧记录数，不包含没打开的文件。未采集旧项不进入审核。旧侧已选、新侧无对应的记录继续列作未解释，禁止在样本中退役。结果不能代表全库复用率。
- 缺少相应的宿主证据时旧译需人工确认。样本构建必须有 `new_host`，只允许试验模式。编译页面的重名、缺失或正文差异会阻止相关目标入包。试验版号带 `-sample-` 标记，使用原 Mod 标识。未知壳扩展行为仍需实测。
- `groups.jsonl` 以路径、类型、名称分组，保存每组待审 ID、变动统计和差异。存档中的 `differences.txt` 可直接阅读。大段落、长行可能标记截断，缺少旧段或同键重复时不猜测配对。预览不参与授权，不会批量批准译文。

## 输入与定位

- `old`、`new` 接受源码目录、源码 ZIP 或单个文件。优先查找一份包含 Twee 源码的 game 目录。路径统一相对该根目录记录。识别 .twee、.tw、.js 和 .css。仅 Passage 与可精确定位的 JS 进入本版输出。特殊段、无标题内容、脚本与样式专用段另列，CSS 不自动进入构建。
- 目录按相对路径和原始字节 SHA-256 计算批次。单个文件或 ZIP 按完整文件摘要计算。配置提供的版本与源 version 文件相矛盾时停止。路径只影响相应文件的匹配语义，不应把两个不同的子目录展平。
- 支持 UTF-8、UTF-8 BOM、带 BOM 的 UTF-16 源文本。源码分析时 CRLF 和 CR 统一为 LF，警告会记录发生转换的文件。`position` 是规范化源码的 Unicode 码点位置，`pos` 是当前回放正文中的 UTF-16 位置。存在非 BMP 字符时两者可能不同。提交给 TypeB 的是 `pos`。
- `old_host`、`new_host` 只读取静态 tw-passagedata，以及 tw-storydata 内按 twine-user-script 边界分隔的脚本正文。缺少脚本边界或同一文件名重复时不猜测位置。能解释的首尾空白差异会重算位置。段落缺失或有其他差异时转审核。真实运行前置修改只能在宿主里验证。
- `dictionary` 可以是单份 TypeB JSON、JSON 数组、JSONL、按原相对路径组织的 CSV 或其 ZIP。ParaTranz 导出含多种编码时只读 utf8 子树。列为 `key,original[,translation]`，可有同名表头。`a/file.twee` 对应 `a/file.csv`，`a/file.js` 对应 `a/file.js.csv`。单份无路径的 CSV 只适用于根层同名源文件。
- `snapshot` 是与 CSV 同批的旧提取 JSON，按 `filepath + key` 唯一对齐并核对原文。支持每文件 JSON 数组或合并 JSONL。典型字段为 `filepath`、`passage`、`key`、`original`、`translation`、`pos`。外部旧提取 JSON 中的 pos 按上游码点约定解读。缺键、重键或原文不一致不会按行号猜测。
- `mod` 为根目录带严格 JSON 的 ModI18N ZIP。只读用户已有包，不调用其中的脚本。要求 data 与 boot 声明匹配。ZIP 只支持 Store/Deflate、单成员最多 512 MiB、合计最多 2 GiB。多层包装、链接、重名、加密、路径穿越和未支持的容器会报错。若原包不可用，先做 `run --sources-only`。

## 如何判定继承

1. 先把旧译记录映射到旧提取结果。旧 Mod 要求 GameVersion 精确对应旧源码，TypeB 的 pN 或 JS basename 能唯一定位，原文位置准确。若同目标旧条目错位或重叠，该目标转审核。仅有 CSV 时，按旧版本生成键与原文校验，重复英文需要更多上下文。未匹配到旧源码的记录仍可能作为候选出现。
2. 跨版本按相对路径、目标类型、目标名、原文配对。只在双方唯一、段头与整段源码、回放正文和结构校验均一致时自动继承。JS 使用文件级上下文。路径变化、疑似改写、上下文变化、候选冲突或重复均需审核。迁移与改写是启发式提示，不能证明语义相同。
3. 同一文件不同 Passage 的 Open 可以分别对应打开与营业中。同一 Passage 两个 Open 即使旧位置精确，也不自动推断新版语义。不同脚本若 basename 相同，实际 JS 目标可能合并，拒绝直接批准。
4. 二次扫描独立于主提取器，查找普通文本、链接、可见 HTML 属性、宏和 JS 字符串。主提取漏掉的高置信行会加入审核，疑似纯逻辑和低置信候选另记。扫描按行提示，不能穷尽动态生成文本、嵌套模板、复杂宏或多行标签。`attribute_line` 只代表行已覆盖，属性译文须另查。
5. 结构校验关注变量、占位符、宏、链接目标、标签及脚本非字符串部分。保持原文结构仍可能翻译错误。必要时缩小试验范围再核对。对账摘要是工程匹配数，真实复用率需要补查遗漏、排除非文本并核验运行结果。
6. 旧译记录逐条计入 retained、replaced、retired、untranslated、unresolved。未解释项阻止常规包。`skip` 是明确拒绝新目标及其已关联旧译，`retire` 是明确退役无映射的旧记录。`--trial` 可省略待审项，会保留完整的差异记录。

## 输出及复跑

`run`、`extract`、`compare`、`audit`、`report` 共享同一静态分析，避免不同命令读到不同批次。默认不生成 Mod。仅 `build` 和 `run --build` 生成包。`--dry-run` 不写输出。`--resume` 默认按清单复用已完成的分析，未完成的分析重算。`--no-cache` 强制重算，不覆盖人工审核副本。批次由两版源码、版本、可选 HTML、旧包、词典、快照与分析规则指纹决定。

| 所在位置 | 内容 |
|---|---|
| current.json | 本次静态分析摘要与审核路径 |
| runs/批次/manifest.json | 输入和规则指纹、输出散列。用于检测意外变化，不是数字签名。 |
| runs/批次/old.jsonl、rows.jsonl | 旧提取和新目标，含位置、来源、候选、审核原因 |
| runs/批次/retired.jsonl | 未配对旧源码行，包含歧义行，不等同于确认删除 |
| runs/批次/refs.jsonl、ledger.jsonl | 每条旧记录与初步去向 |
| runs/批次/audit.jsonl、warnings.jsonl | 二次扫描差集和文件、宿主、碰撞提示 |
| runs/批次/units.jsonl | 本地回放正文，可能很大，必须保密 |
| runs/批次/review.jsonl、review.csv | 不可编辑的初始模板，供另存或自动化处理 |
| review/批次.csv、批次-pilot.csv | 供人编辑的完整表与抽样表，重复执行不会覆盖 |
| packages/批次/构建编号 | 测试包、build.json、targets.json、ledger.jsonl、omitted.jsonl |
| observations/批次 | 本地浏览器对照结果及失败目标 |

审核支持只提交少量决定的 JSONL。每行需要当前完整 `run`、目标 `id`、`action`，以及 approve 时的 `translation`。不要把整列译文单独排序。重复 ID、旧批次或变动的原文会被拒绝。目录短编号用于查找文件，审核绑定的是完整批次值。

`verify --package FILE --standalone` 只检查结构。项目模式会回放每个输出目标，并在存在原包时核对所有非白名单成员的解压内容。包旁的 build.json 还会绑定批次和完整 ZIP 散列。若显示 untracked，则缺少该项证据。常规包只改 boot 版本、GameVersion 和完整 i18n.json。探针包另在 earlyload 的首位添加独立脚本。旧包自定义的 TypeB 根字段在合并时保留，但未知扩展行为、原壳依赖与派生资源仍需实际验证。

## 首次接入与复验

`prepare` 在首次分析成功后写入项目配置，执行与 `build --trial --probe` 相同的审核和打包规则，同时在试验目录生成 `next.txt` 和 `spot-check.csv`。无可用译文、版本缺失或不支持的早期加载阶段均不能产生可验收的试验包。明确提供 `--pilot` 使用当前批次的抽样审核副本，与 `--review` 互斥。

每次正式准备会先将输出根目录的 `prepared.json` 标为未完成。仅在两个包及清单全部写完后更新为就绪。`verify --prepared` 从当前批次和构建编号定位诊断副本，核对清单与 ZIP 散列。已有副本可继续用 `verify --package` 明确指定。`--pair COLD HOT` 等价于两次 `--runtime` 再加 `--check-cache`。`--captures DIR` 只查当前目录以词典散列前 12 位为前缀的原名下载，恰好两份时按文件名时间戳排序，再核对文件中的完整散列、时间和启动顺序。缓存核对需要确切游戏版本、恰好两份观测及一致的加载环境。仅做本地回放不证明运行时加载。

## 诊断证据

探针针对 [NOTICE 中固定的内部接口](../NOTICE.md) 设计。在 startReplace 调用内短暂观察 TypeB，返回和异常路径均恢复方法。记录实际目标分组、排序后的原文与译文签名、替换前后摘要、缓存命中或未知、页面协议、时间与 Mod 列表。诊断副本会在正文外添加可关闭的按钮。手动导出时读取加载器版本、ModI18N 来源并调用加载器的整组依赖检查。检查器有可能再次写入依赖错误日志。只有点击导出或手动调用 save 时才请求下载 JSON。若接入点被改名、加载器不兼容或 Web Crypto 不可用，应视为未验证。实际命中数按整组摘要精确匹配统计，不能反推失败组内每一行的运行情况。

观测格式为 `dol-i18n/probe-2`。仅在输入与输出、签名、数量、选包和阶段一致，且能确认加载器版本、选包来源与整组依赖检查成功时，才通过运行时对照。`--check-cache` 额外要求顺序、首次 miss 和再次 hit、采集时间及可见环境一致。诊断脚本没有读写真实存档或清缓存的功能。界面文本、游戏状态、重连与回退需要另行观察。

命令行记录可用 `--json` 读取。成功对象有 schema、ok、command 和 result，失败对象有 error.code、error.message 和 error.details。`--events` 的阶段事件独立写到 stderr。`validate` 成功表示审核表可解析，`pending` 与 `unexplained` 仍可能非零。运行示例与真实验收流程见 [Windows 指南](WINDOWS.md)。
