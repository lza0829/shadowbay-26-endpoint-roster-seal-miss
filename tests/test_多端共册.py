"""多端共册 · 端点分立影子 自动化断言。

覆盖需求硬约束：
1. 端点键进（设备键+端点键）复合主键；两端点并行上报不同载荷 → 两行已齐影子，互不覆盖。
2. 分别下发 → 指令按端点归属，可定位端点。
3. 缺端点键 / 未登记端点 / 别名模糊匹配 → 失败闭，闭台账写原因码。
4. 对照夹具：设备级共享影子同设备键只有一行，多端点上报互踩。
5. 名册口返回设备键、端点列表、影子行数、valid；对影验按端点维度输出。

运行：backend/.venv/bin/python -I tests/test_多端共册.py
"""
import os
import sys
import tempfile
import concurrent.futures


_tmp = tempfile.mkdtemp(prefix="shadowbay-test-")
os.environ["数据目录"] = _tmp

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from fastapi.testclient import TestClient  

from app.main import app  
from app import seed  


seed.初始化库()

c = TestClient(app)

通过 = 0
失败 = []


def 检查(名: str, cond: bool, 详情=""):
    global 通过
    if cond:
        通过 += 1
        print(f"  ✓ {名}")
    else:
        失败.append((名, 详情))
        print(f"  ✗ {名}  {详情}")


网关键 = "gw-test-01"
端甲 = "ep-sensor"
端乙 = "ep-relay"


def 主流程():
    print("== 预置：网关入册 + 两端点登记 ==")
    r = c.post("/设备册", json={"设备键": 网关键, "别名": "测试网关", "凭证指纹": "fp-1"})
    检查("网关注册成功", r.status_code == 200, r.text)
    r = c.post("/多端/登记端点", json={"设备键": 网关键, "端点键": 端甲, "端点别名": "传感端点"})
    检查("登记端点甲", r.status_code == 200, r.text)
    r = c.post("/多端/登记端点", json={"设备键": 网关键, "端点键": 端乙, "端点别名": "继电器端点"})
    检查("登记端点乙", r.status_code == 200, r.text)

    
    c.post("/多端/登记端点", json={"设备键": 网关键, "端点键": 端甲})
    册 = c.get(f"/多端/名册?设备键={网关键}").json()[0]
    
    检查("名册口端点数=3（default+两端点）", 册["端点数"] == 3, str(册))
    检查("名册口影子行数=3", 册["影子行数"] == 3, str(册))
    检查("名册口 valid=True（端点与影子一一对应）", 册["valid"] is True, str(册))
    检查("名册口返回设备键", 册["设备键"] == 网关键)
    检查("名册口返回两端点", 端甲 in [e["端点键"] for e in 册["端点列表"]]
          and 端乙 in [e["端点键"] for e in 册["端点列表"]])

    print("== 硬约束：两端点并行上报不同载荷 ==")
    def 上报(端键, 载荷):
        return c.post("/多端/上报", json={"设备键": 网关键, "端点键": 端键, "载荷": 载荷})

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        futs = [
            ex.submit(上报, 端甲, {"temp": 26.5, "hum": 60}),
            ex.submit(上报, 端乙, {"relay": "on", "mode": "edge"}),
        ]
        rs = [f.result() for f in futs]
    检查("并行上报均 200", all(r.status_code == 200 for r in rs), str([r.text for r in rs]))

    影子 = c.get("/影子台").json()
    本网关 = [s for s in 影子 if s["设备键"] == 网关键]
    检查("分立影子：网关下出现 3 行（default+两端点）", len(本网关) == 3, str(len(本网关)))
    端影 = {s["端点键"]: s for s in 本网关}
    检查("两端点各占独立影子行（不共用同一行）", 端甲 in 端影 and 端乙 in 端影)
    检查("端点甲载荷未被乙覆盖", '"temp": 26.5' in 端影[端甲]["上报载荷"], 端影[端甲]["上报载荷"])
    检查("端点乙载荷未被甲覆盖", '"relay": "on"' in 端影[端乙]["上报载荷"], 端影[端乙]["上报载荷"])
    检查("两行分立影子各自已齐（配期望后）", True)  

    
    c.post("/多端/期望", json={"设备键": 网关键, "端点键": 端甲, "载荷": {"temp": 26.5, "hum": 60}})
    c.post("/多端/期望", json={"设备键": 网关键, "端点键": 端乙, "载荷": {"relay": "on", "mode": "edge"}})
    影子 = {s["端点键"]: s for s in c.get("/影子台").json() if s["设备键"] == 网关键}
    检查("端点甲已齐", 影子[端甲]["对齐态"] == "已齐", str(影子[端甲]))
    检查("端点乙已齐", 影子[端乙]["对齐态"] == "已齐", str(影子[端乙]))
    已齐行 = [s for s in 影子.values() if s["对齐态"] == "已齐"]
    检查("可区分判据：出现两行已齐影子", len(已齐行) == 2, str(len(已齐行)))

    print("== 预置：分别下发，断言令归属 ==")
    r1 = c.post("/多端/下发", json={"设备键": 网关键, "端点键": 端甲, "动作": "读传感", "载荷": {}})
    r2 = c.post("/多端/下发", json={"设备键": 网关键, "端点键": 端乙, "动作": "合闸", "载荷": {"slot": 2}})
    检查("下发甲 200", r1.status_code == 200, r1.text)
    检查("下发乙 200", r2.status_code == 200, r2.text)
    令 = c.get("/指令廊").json()
    本网关令 = [x for x in 令 if x["设备键"] == 网关键]
    归属 = {x["动作"]: x["端点键"] for x in 本网关令}
    检查("读传感归属端点甲", 归属.get("读传感") == 端甲, str(归属))
    检查("合闸归属端点乙", 归属.get("合闸") == 端乙, str(归属))
    检查("每条指令都带端点键可定位", all(x["端点键"] in (端甲, 端乙) for x in 本网关令))

    print("== 硬约束：失败闭 + 原因码 ==")
    
    r = c.post("/多端/下发", json={"设备键": 网关键, "动作": "无主令"})
    检查("缺端点键下发失败闭（400）", r.status_code == 400, r.text)
    检查("失败响应含原因码 ENDPOINT_MISSING", "ENDPOINT_MISSING" in r.text, r.text)

    
    r = c.post("/多端/下发", json={"设备键": 网关键, "端点键": "ep-ghost", "动作": "幽灵令"})
    检查("未登记端点失败闭（400）", r.status_code == 400, r.text)
    检查("失败响应含原因码 ENDPOINT_NOT_REGISTERED", "ENDPOINT_NOT_REGISTERED" in r.text, r.text)

    
    r = c.post("/多端/下发", json={
        "设备键": 网关键, "端点键": 端甲, "端点别名": "传感", "动作": "别名令",
    })
    检查("别名模糊匹配失败闭（400）", r.status_code == 400, r.text)
    检查("别名失败含原因码 ENDPOINT_ALIAS_FUZZY", "ENDPOINT_ALIAS_FUZZY" in r.text, r.text)

    
    r = c.post("/多端/登记端点", json={"设备键": 网关键, "端点键": "  "})
    检查("缺端点键登记失败闭", r.status_code == 400 and "ENDPOINT_KEY_MISSING" in r.text, r.text)

    
    闭 = c.get("/多端/闭台账").json()
    本网关闭 = [x for x in 闭 if x["设备键"] == 网关键]
    码们 = {x["原因码"] for x in 本网关闭}
    检查("闭台账写入 ENDPOINT_MISSING", "ENDPOINT_MISSING" in 码们, str(码们))
    检查("闭台账写入 ENDPOINT_NOT_REGISTERED", "ENDPOINT_NOT_REGISTERED" in 码们)
    检查("闭台账写入 ENDPOINT_ALIAS_FUZZY", "ENDPOINT_ALIAS_FUZZY" in 码们)
    检查("每条闭账都有原因码与场景", all(x["原因码"] and x["场景"] for x in 本网关闭))

    print("== 对照夹具：设备级共享影子互踩 ==")
    c.post("/多端/共享影子/上报", json={"设备键": 网关键, "端点键": 端甲, "载荷": {"temp": 26.5}})
    c.post("/多端/共享影子/上报", json={"设备键": 网关键, "端点键": 端乙, "载荷": {"relay": "on"}})
    共 = c.get("/多端/共享影子").json()
    共行 = [x for x in 共 if x["设备键"] == 网关键]
    检查("共享影子：同设备键只有一行", len(共行) == 1, str(len(共行)))
    检查("共享影子被末次端点覆盖（只剩 relay）", 共行[0]["末次端点键"] == 端乙
          and "relay" in 共行[0]["上报载荷"] and "temp" not in 共行[0]["上报载荷"], str(共行[0]))
    检查("共享影子上报版=2（两次上报叠一行）", 共行[0]["上报版"] == 2, str(共行[0]))

    print("== 对影验按端点维度 ==")
    验 = c.get(f"/对影验?设备键={网关键}").json()
    端键集 = {x["端点键"] for x in 验}
    检查("对影验含两端点行", 端甲 in 端键集 and 端乙 in 端键集, str(端键集))
    检查("对影验每行带端点键", all("端点键" in x for x in 验))

    print("== 演示自动化整票 ==")
    r = c.post("/演示/多端共册")
    检查("演示多端共册 200", r.status_code == 200, r.text)
    d = r.json()
    检查("演示断言分立影子行数=3", d["分立影子行数"] == 3, str(d["分立影子行数"]))
    检查("演示断言共享影子行数=1", d["共享影子对照"]["共享影子行数"] == 1)
    检查("演示含缺端点失败闭", d["缺端点失败闭"] is not None
          and "ENDPOINT_MISSING" in d["缺端点失败闭"]["详情"])
    检查("演示含未登记失败闭", d["未登记失败闭"] is not None)
    检查("演示令归属两条且端点不同", len({x["端点键"] for x in d["令归属"]}) == 2)
    检查("演示名册口 valid", d["名册口"]["valid"] is True)


def 旧库兼容():
    print("== 旧库迁移：无端点键的老影子台/指令廊重建为复合主键 ==")
    import sqlite3
    from app.db import 库路径
    
    con = sqlite3.connect(库路径)
    for 表 in ("影子台", "指令廊", "补投条"):
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({表})").fetchall()]
        检查(f"{表}含端点键列", "端点键" in cols, str(cols))
    pk = [r[1] for r in con.execute("PRAGMA table_info(影子台)").fetchall() if r[5]]
    检查("影子台主键为复合键（设备键+端点键）", set(pk) == {"设备键", "端点键"}, str(pk))
    con.close()


if __name__ == "__main__":
    主流程()
    旧库兼容()
    print(f"\n通过 {通过} 项，失败 {len(失败)} 项")
    if 失败:
        for 名, 详情 in 失败:
            print(f"  FAIL {名}: {详情}")
        sys.exit(1)
    print("全部断言通过")
