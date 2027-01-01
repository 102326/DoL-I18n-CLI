# M3 第一轮｜真实开局模块的普通构建与回退

结论为独立模块通过。用 0.5.12.11 → 0.5.12.13 的真实开局文件、两版完整 HTML 和旧包中对应的 36 条旧译，完成审核接续、普通构建、Windows 实载和换回原始游戏。未调用翻译模型。CLI 产品代码为 525fe9b，验收起点 a61998c。

## 先分清交付范围

- 两版 game/01-config/start.twee 字节相同，SHA-256 为 accc50590c231a4cc66e5d67012b93fa8173dbc9173222d27b7d3d96d3d3c151。这验证了跨版本宿主上的原模块维护，未验证正文改版后新增目标。Start 与 Start2 为正文，StoryData 与 StoryTitle 保持特殊段处理。
- 采用 CLI 支持的完整单文件项目。准备阶段单独从旧版 auto-nightly（6abc7dfd1ae0…）派生模块词典，核对文件名 start.twee 与段名集合 Start、Start2 选出的记录完全相同，只保留这 36 项，JS 列表为空。原包含 198,095 条，范围外 198,059 条从一开始就不在模块输入内。复查旧整包摘要不变。没有把未决项批量跳过。
- 这是手工整理模块输入，CLI 还不能把整包直接按模块安全交付。sample 仍只允许 --trial。输出沿用 ModI18N 标识，不能与整包叠装或替代全量汉化。需要保留其他模块译文时，请保留原包并走完整项目，不能拿本例证明范围外译文会自动合并。

## 实际操作

以下从已备好的本地模块配置开始。配置中 old 和 new 指向各自的真实单文件，old_version 与 new_version 显式填写，两份宿主填入 old_host、new_host，mod 指向独立模块 ZIP，output 使用独立目录。不要把旧整包直接当模块输入。

~~~powershell
$c = 'work/m3/pair.json'
python -m dol_i18n review -c $c --focus start.twee
# 将输出 CSV 另存为 first.csv，保留 ID、原文和批次，填写第一段决定
python -m dol_i18n validate -c $c --review work/m3/first.csv
# 退出后，带回这份累计表
python -m dol_i18n review -c $c --resume --review work/m3/first.csv --focus start.twee
# 从 first.csv 继续填写，另存为 complete.csv
$build = python -m dol_i18n build -c $c --resume --review work/m3/complete.csv --json | ConvertFrom-Json
if (!$build.ok) { throw $build.error.message }
python -m dol_i18n verify -c $c --package $build.result.build.artifacts[0].path
~~~

实测另用 --json 保存回执。没有 --trial 或 --probe。

| 检查点 | 待审 | 未解释旧项 | 实际结果 |
|---|---:|---:|---|
| 首次审核 | 14 | 4 | 普通构建拒绝 REVIEW_REQUIRED |
| 首批 9 项 | 5 | 3 | validate 可解析，普通构建仍拒绝 |
| 新进程带累计表恢复 | 5 | 3 | 缓存命中，前 9 项在最终表中逐列不变 |
| 全部 14 项决定后 | 0 | 0 | merged，36 项，2 个目标，exact 回放，25 个壳成员核对通过 |

**单独使用 --resume 只恢复分析。** 对照实测不带 --review 仍显示 14 条待审、CSV preserved。原表未丢，容易误解为审核进度丢失。带累计表的 review 返回剩余量，本次没有另发 5 行的接续表。

## 人工负担与实际选择

46 个目标中 32 个自动继承，剩余 14 个逐项核对。执行代码占 9 个，其中 3 个独立赋值记 non_translatable，另外 6 个仅本批 skip。4 个 approve 均复用原有中文，1 处去除原文没有的附加声明，3 处去除多余换行并保留不同的 ampm 参数。第 139 行另有历史审核稿，用户明确本批保留英文，用 skip，不能标作永久非显示。最终旧包 36 条中 32 条逐字保留、4 条调整，无新增译文。

助手读源码及候选并按用户一次集中裁决填写 CSV，未由真人逐行独立计时。14 项决定不能折算成真人耗时或节时比例。首次查找标题时只查两份 ZIP，漏掉旧项目审核表，随后在 p3-start/approved.csv 找回。优先改善累计表接续提示，并区分原包无译和另有历史稿。

## 游戏与回退证据

Windows Chrome 159.0.8154.113，Gold Experience 9.0.0-rc.6，自有无头实例。使用 0.5.12.13 HTML（9ecc02d91e48…），离线装配时逐字节保留原有 23 个嵌入包并追加本次普通 ZIP，复查新增包字节。未走玩家安装器。构建 SHA-256 为 61898c9288d7d906a3bf8650f8557054cbbd42a9c6202d7685dbca381b4f03a4。

- 实装只选中一份 Local ModI18N，版本 v0.5.12.13-p0-91e28ae76083。欢迎窗初始未勾选，正常勾选后点击“进入游戏”，默认 → 自定义 → 默认成功。设置按钮仍为英文。采样点未见页面错误。
- 换回原始 HTML 并使用另一全新 Profile，ModI18N 数量为零，欢迎按钮恢复 Enter，同样的交互通过。再次核实原 HTML 摘要。两组都已关闭并核对进程与端口，清除自有纯缓存。
- 在两组运行时 Story 正文分别检查 36 处预期字符串存在，第 139 行英文均保留。Start2 未作为实际剧情进入，字符串存在不证明各条件分支渲染。未验同 Profile 缓存卸载、存档、完整剧情或其他平台。

本地证据仅存 work/m3 下，含 pair.json、review.json、early.json、first.csv、partial.json、blocked.json、resumed.json、no-sheet.json、complete.csv、build.json、verify.json、mergedA 与 backA 的 facts.json、check 记录及退出回执。原始材料和包不入库。
