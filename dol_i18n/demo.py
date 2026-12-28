"""Entirely synthetic fixtures. No game, translation database or loader required."""
from __future__ import annotations

import html
import zipfile
from pathlib import Path
from types import SimpleNamespace

from .common import OUTPUT, STORY, dumps, read_lines, require, write_json, write_lines
from .config import Project
from .pack import build
from .pipeline import execute

pairs = """FileAction|Open|打开
ShopStatus|Open|营业中
Save|Save file|保存文件
Close|Close window|关闭窗口
Copy|Copy address|复制地址
Paste|Paste here|在此粘贴
Find|Search catalog|搜索目录
View|View details|查看详情
Zoom|Zoom in|放大
Print|Print preview|打印预览
Undo|Undo changes|撤销更改
Redo|Redo changes|重做更改
Start|Start timer|启动计时器
Stop|Stop timer|停止计时器
Pause|Pause timer|暂停计时器
Resume|Resume timer|继续计时
Mail|Check mail|查看邮件
Send|Send later|稍后发送
Draft|Save draft|保存草稿
Sort|Sort by date|按日期排序
Count|<b>Total</b>|<b>总计</b>
Next|[[Next->Help]]|[[下一步->Help]]
Hint|<<button "Show">><</button>>|<<button "显示">><</button>>
User|Hello, $name!|你好，$name！
Stock|In stock|有库存
Weather|Light rain|小雨
North|North gate|北门
South|South gate|南门
Train|Train station|火车站
Bus|Bus stop|公交站
East|East exit|东出口
West|West exit|西出口
Desk|Information desk|服务台
Date|Select date|选择日期
Time|Select time|选择时间
Lang|Language settings|语言设置
Home|Go home|返回主页
Help|Help center|帮助中心
Index|Page index|页面索引
Note|Read "notes", please|请阅读“笔记”
Theme|Dark theme|深色主题
Light|Light theme|浅色主题
Info|More information|更多信息
Reset|Reset filters|重置筛选
Cost|Unit price|单价
Sum|Total price|总价
MoveA|Lost and found|失物招领
MoveB|Visitor map|导览图
AddA|Bike parking|自行车停放处
AddB|Water station|饮水处"""

def sample(v):
    data = [x.split("|") for x in pairs.splitlines()]
    if v == 1:
        data[44:46] = [["Cost","Price","价格"], ["Sum","Subtotal","小计"]]
        data[-2:] = [["Removed","Old sign","旧标识"], ["Closed","Old counter","旧柜台"]]
    result = {}
    for i, (pn, en, zh) in enumerate(data):
        folder = "a" if i < 28 or (v == 1 and i in (46, 47)) else "b"
        result[(folder+"/menu.twee", pn, en)] = zh
    return result


def fixture(root):
    for v in (1, 2):
        folder = root / ("v"+str(v))
        truth = sample(v)
        passages = []
        for path in sorted({p for p, _, _ in truth}):
            file = folder/"game"/path
            file.parent.mkdir(parents=True, exist_ok=True)
            items = [(pn, en) for p, pn, en in truth if path == p]
            if v == 2:
                items = items[3:] + items[:3]
            content = "".join(f":: {pn}\n  {en}\n<!-- neutral -->\n" for pn, en in items)
            file.write_bytes(content.encode("utf-8"))
            for pn, en in items:
                body = html.escape(f"  {en}\n<!-- neutral -->\n")
                passages.append(f'<tw-passagedata name="{pn}">{body}</tw-passagedata>')
        page = "<tw-storydata>" + "".join(passages) + "</tw-storydata>"
        (root/f"v{v}.html").write_bytes(page.encode())
        (folder/"version").write_bytes(f"{v}.0.0".encode())
    old = [dict(f=en, t=zh, pos=2, pN=pn, fileName="menu.twee")
           for (_,pn,en),zh in sample(1).items()]
    # This is a neutral shell with an inert script. Do not install it as a game mod.
    boot = dict(name="ModI18N", version="v1.0.0-demo", styleFileList=[], scriptFileList=[],
                imgFileList=[], tweeFileList=[], scriptFileList_earlyload=["neutral.js"],
                additionFile=["i18n.json"], dependenceInfo=[dict(modName="GameVersion", version="=1.0.0")])
    with zipfile.ZipFile(root/"old.mod.zip", "w") as z:
        for name, data in [("boot.json", dumps(boot)), ("neutral.js", "(async()=>{})()"),
                           ("i18n.json", dumps({"typeB":{STORY:old, OUTPUT:[]}}))]:
            z.writestr(zipfile.ZipInfo(name), data.encode(), compress_type=zipfile.ZIP_DEFLATED)
    write_json(root/"dol-i18n.json", dict(old="v1", new="v2", mod="old.mod.zip", output="output"))
    return Project(old=root/"v1", new=root/"v2", mod=root/"old.mod.zip", output=root/"output")


def demo(directory, event):
    root = directory.resolve()
    require(not root.exists(), "EXISTS", f"示例需要未占用的目录: {root}")
    root.mkdir(parents=True)
    cfg = fixture(root)
    opts = SimpleNamespace(dry_run=False, no_cache=False, trial=False, probe=True,
                           review=root/"approved.jsonl")
    result, data = execute(cfg, opts, event, ("rows", "refs", "units"))
    expected = sample(2)
    require(result["summary"]["decisions"] == {"auto":44, "review":6}
            and result["summary"]["primary"] == {"old":50, "new":50},
            "DEMO_COUNT", "样例提取或继承数量异常", 4)
    form = list(read_lines(Path(result["folder"])/"review.jsonl"))
    for item in form:
        if item["id"].startswith("ref-"):
            item.update(action="retire")
        else:
            item.update(action="approve", translation=expected[item["path"], item["name"], item["original"]])
    write_lines(opts.review, form)
    result["build"] = build(cfg, opts, result, data)
    require(len(data["rows"]) == 50 and all(
        expected[r["path"], r["name"], r["original"]] == r["translation"] for r in data["rows"]
    ), "DEMO_MISMATCH", "出现中性样本错配", 4)
    result.update(config=str(root/"dol-i18n.json"), approved=str(opts.review), exact=50)
    return result
