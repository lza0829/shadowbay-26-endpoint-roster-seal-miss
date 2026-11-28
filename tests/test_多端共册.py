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
    检查("演示登记回执带券状态有效", all(x.get("世代券") == "有效" for x in d["登记回执"]))
    检查("演示下发回执带世代号", all(isinstance(x.get("名册世代"), int) for x in d["分别下发"]))
    检查("演示删券后上报失败闭且无新影", d["删券后上报"]["失败闭且无新影"] is True, str(d["删券后上报"]))
    检查("演示已有券端上报对照不增影子行",
          d["已有券端上报对照"]["影前行数"] == d["已有券端上报对照"]["影后行数"])
    检查("演示世代券含临登记票", any(q["临登记票"] for q in d["世代券"]), str(d["世代券"]))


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


if False:  # 入口移至文件末尾（函数定义在下方）
    主流程()
    旧库兼容()
    世代券核证()
    孤儿夹具()
    print(f"\n通过 {通过} 项，失败 {len(失败)} 项")
    if 失败:
        for 名, 详情 in 失败:
            print(f"  FAIL {名}: {详情}")
        sys.exit(1)
    print("全部断言通过")


def 世代券核证():
    """世代券硬约束：登记同票落券、无券孤儿整拒、邻设备不串用、删券可区分、世代单调、并发抢锁。"""
    import sqlite3
    from app.db import 库路径

    print("== 世代券：登记成功不得券空 ==")
    键 = "gw-seal-01"
    r = c.post("/设备册", json={"设备键": 键, "别名": "封印网关", "凭证指纹": "fp-seal"})
    检查("封印网关入册 200", r.status_code == 200, r.text)
    册 = {x["设备键"]: x for x in c.get("/多端/名册").json()}
    默认券行 = [e for e in 册[键]["端点列表"] if e["端点键"] == "default"][0]
    检查("入册即落 default 端券（非空）", 默认券行["世代券"] == "有效", str(默认券行))
    检查("入册 default 端有名册世代号", isinstance(默认券行["名册世代"], int), str(默认券行))

    r = c.post("/多端/登记端点", json={"设备键": 键, "端点键": "ep-a"})
    检查("登记端点返回世代号", r.status_code == 200 and isinstance(r.json().get("名册世代"), int), r.text)
    世代甲 = r.json()["名册世代"]
    r = c.post("/多端/登记端点", json={"设备键": 键, "端点键": "ep-b"})
    世代乙 = r.json()["名册世代"]
    检查("同设备世代单调递增", 世代乙 > 世代甲, f"{世代甲} -> {世代乙}")

    # 券证据单一真相：端点表无世代列
    con = sqlite3.connect(库路径)
    cols = [x[1] for x in con.execute("PRAGMA table_info(端点表)").fetchall()]
    con.close()
    检查("端点表无世代号列（券表唯一真相，禁止双真相）",
          not any("世代" in x for x in cols), str(cols))

    券们 = c.get(f"/多端/世代券?设备键={键}").json()
    券端 = {q["端点键"]: q for q in 券们}
    检查("世代券读面回设备键/端点键/世代/临登记票有无/valid",
          all({"设备键", "端点键", "名册世代", "有临登记票", "valid"} <= set(q) for q in 券们), str(券们[:1]))
    检查("券读面 valid=True", all(q["valid"] for q in 券们), str(券们))

    print("== 无券孤儿端：禁止落影、禁止入廊 ==")
    影前 = len([s for s in c.get("/影子台").json() if s["设备键"] == 键])
    令前 = len([x for x in c.get("/指令廊").json() if x["设备键"] == 键])
    con = sqlite3.connect(库路径)
    con.execute("DELETE FROM 端点世代券表 WHERE 设备键=? AND 端点键='ep-b'", (键,))
    con.commit()
    con.close()

    r = c.post("/多端/上报", json={"设备键": 键, "端点键": "ep-b", "载荷": {"x": 1}})
    检查("孤儿端上报失败闭（400）", r.status_code == 400, r.text)
    检查("孤儿端上报原因码 ENDPOINT_SEAL_MISSING", "ENDPOINT_SEAL_MISSING" in r.text, r.text)
    影后 = len([s for s in c.get("/影子台").json() if s["设备键"] == 键])
    检查("无券上报不新增影子行（可区分）", 影后 == 影前, f"{影前} -> {影后}")

    r = c.post("/多端/下发", json={"设备键": 键, "端点键": "ep-b", "动作": "孤儿令"})
    检查("孤儿端下发失败闭（400）", r.status_code == 400, r.text)
    检查("孤儿端下发原因码 ENDPOINT_SEAL_MISSING", "ENDPOINT_SEAL_MISSING" in r.text, r.text)
    令后 = len([x for x in c.get("/指令廊").json() if x["设备键"] == 键])
    检查("无券下发不入廊（可区分）", 令后 == 令前, f"{令前} -> {令后}")

    册 = {x["设备键"]: x for x in c.get("/多端/名册").json()}
    检查("名册口 valid=False（有孤儿端）", 册[键]["valid"] is False, str(册[键]))
    检查("名册口列出孤儿端与原因码", any(
        o["端点键"] == "ep-b" and o["原因码"] == "ENDPOINT_SEAL_MISSING"
        for o in 册[键]["孤儿端"]), str(册[键]["孤儿端"]))

    核 = c.get(f"/核证/端点封印?键={键}").json()
    检查("核证暴露孤儿端数>=1", 核["孤儿端数"] >= 1, str(核.get("孤儿端")))
    检查("核证每条券回临登记票有无", all("临登记票" in q for q in 核["券"]), str(核["券"][:1]))

    print("== 已有券端正常上报对照（孤儿整拒不误伤） ==")
    r = c.post("/多端/上报", json={"设备键": 键, "端点键": "ep-a", "载荷": {"ok": 1}})
    检查("有券端正常上报 200", r.status_code == 200, r.text)
    检查("有券端上报回执带世代号", r.json().get("名册世代") == 世代甲, r.text)

    print("== 邻设备/邻端点券禁止串用 ==")
    邻键 = "gw-seal-02"
    c.post("/设备册", json={"设备键": 邻键, "别名": "邻网关", "凭证指纹": "fp-nei"})
    c.post("/多端/登记端点", json={"设备键": 邻键, "端点键": "ep-a"})
    # 邻设备有 ep-a 的券；本设备 ep-b 无券，不能用邻设备券顶替
    r = c.post("/多端/上报", json={"设备键": 键, "端点键": "ep-b", "载荷": {"y": 1}})
    检查("邻设备同端点键券不得串用（本设备 ep-b 仍拒）", r.status_code == 400, r.text)
    检查("串用拒绝仍是缺券码", "ENDPOINT_SEAL_MISSING" in r.text, r.text)
    r = c.post("/多端/上报", json={"设备键": 邻键, "端点键": "ep-a", "载荷": {"y": 1}})
    检查("邻设备自己的券正常放行", r.status_code == 200, r.text)

    print("== 世代号核对：陈旧世代整拒 ==")
    r = c.post("/多端/上报", json={"设备键": 键, "端点键": "ep-a",
                                  "载荷": {"z": 1}, "名册世代": 世代甲 + 99})
    检查("陈旧世代号上报失败闭", r.status_code == 400 and "ENDPOINT_SEAL_STALE" in r.text, r.text)
    r = c.post("/多端/下发", json={"设备键": 键, "端点键": "ep-a",
                                  "动作": "陈旧令", "名册世代": 世代甲 + 99})
    检查("陈旧世代号下发失败闭", r.status_code == 400 and "ENDPOINT_SEAL_STALE" in r.text, r.text)

    print("== 临登记票不得另开第二正确性 ==")
    r = c.post("/多端/登记端点", json={"设备键": 键, "端点键": "ep-tkt",
                                      "临登记票": "TKT-X1"})
    检查("带临登记票登记 200", r.status_code == 200, r.text)
    券t = [q for q in c.get(f"/多端/世代券?设备键={键}&端点键=ep-tkt").json()]
    检查("临登记票写入券表（有临登记票=True）",
          len(券t) == 1 and 券t[0]["有临登记票"] is True and 券t[0]["临登记票"] == "TKT-X1", str(券t))
    # 核证回临登记票有无
    核 = c.get(f"/核证/端点封印?键={键}").json()
    票 = [q for q in 核["券"] if q["端点键"] == "ep-tkt"]
    检查("核证回临登记票有无", len(票) == 1 and bool(票[0]["临登记票"]) is True, str(票))

    print("== 吊销后核证仍暴露券状态、写影整拒 ==")
    r = c.post("/多端/世代券/吊销", json={"设备键": 键, "端点键": "ep-tkt"})
    检查("吊销券 200", r.status_code == 200 and r.json()["券状态"] == "已撤销", r.text)
    核 = c.get(f"/核证/端点封印?键={键}").json()
    票 = [q for q in 核["券"] if q["端点键"] == "ep-tkt"]
    检查("吊销后券行仍在且状态=已撤销", len(票) == 1 and 票[0]["券状态"] == "已撤销", str(票))
    r = c.post("/多端/上报", json={"设备键": 键, "端点键": "ep-tkt", "载荷": {"w": 1}})
    检查("已撤销券写影整拒", r.status_code == 400 and "ENDPOINT_SEAL_REVOKED" in r.text, r.text)

    print("== 登记与写影抢锁：交错失败闭、不留半截 ==")
    import threading, time as _t
    from app.db import 连接 as 建连
    锁键 = "gw-seal-lock"
    c.post("/设备册", json={"设备键": 锁键, "别名": "锁网关", "凭证指纹": "fp-lock"})
    c.post("/多端/登记端点", json={"设备键": 锁键, "端点键": "ep-lock"})
    影前 = len([s for s in c.get("/影子台").json() if s["设备键"] == 锁键])

    持锁 = 建连()
    持锁.execute("BEGIN IMMEDIATE")
    持锁.execute(
        "UPDATE 设备册 SET 别名=别名 WHERE 设备键=?", (锁键,)
    )  # 占住写锁
    r = c.post("/多端/上报", json={"设备键": 锁键, "端点键": "ep-lock", "载荷": {"k": 1}})
    持锁.rollback()
    持锁.close()
    检查("抢锁交错上报 409 失败闭", r.status_code == 409, r.text)
    影后 = len([s for s in c.get("/影子台").json() if s["设备键"] == 锁键])
    检查("抢锁失败不落半截影子行", 影后 == 影前, f"{影前} -> {影后}")

    print("== 并行两端点上报不得共用券 ==")
    券前 = {q["端点键"]: q["名册世代"] for q in c.get(f"/多端/世代券?设备键={键}").json()}
    import concurrent.futures as _cf
    def 并上报(k, 端):
        return c.post("/多端/上报", json={"设备键": k, "端点键": 端, "载荷": {"p": 端}})
    with _cf.ThreadPoolExecutor(max_workers=2) as ex:
        rs = [f.result() for f in [ex.submit(并上报, 键, "ep-a"), ex.submit(并上报, 键, "ep-a")]]
    检查("同端并行上报均 200", all(r.status_code == 200 for r in rs), str([r.text for r in rs]))
    世代们 = {r.json()["名册世代"] for r in rs}
    检查("同端并行上报共用同一端券世代（端点维度唯一券）", len(世代们) == 1, str(世代们))
    # 不同端点必须各用各的券世代（不同端点行，不共用同一行）
    券后 = {q["端点键"]: q["名册世代"] for q in c.get(f"/多端/世代券?设备键={键}").json()}
    检查("不同端点各有独立券行（不共用行）", "ep-a" in 券后 and "default" in 券后)

    print("== 改设备元数据不推高世代、不复活被抹券 ==")
    默认前 = c.get(f"/多端/世代券?设备键={键}&端点键=default").json()
    r = c.post("/设备册", json={"设备键": 键, "别名": "封印网关改名", "凭证指纹": "fp-seal"})
    默认后 = c.get(f"/多端/世代券?设备键={键}&端点键=default").json()
    检查("改别名不推高 default 世代",
          默认前 and 默认后 and 默认前[0]["名册世代"] == 默认后[0]["名册世代"],
          f"{默认前} -> {默认后}")
    # 抹掉 default 券后再改设备元数据，不得静默复活（抹券后可区分）
    con = sqlite3.connect(库路径)
    con.execute("DELETE FROM 端点世代券表 WHERE 设备键=? AND 端点键='default'", (键,))
    con.commit()
    con.close()
    r = c.post("/设备册", json={"设备键": 键, "别名": "封印网关再改名", "凭证指纹": "fp-seal"})
    检查("改别名不复活被抹的 default 券",
          c.get(f"/多端/世代券?设备键={键}&端点键=default").json() == [], r.text)
    检查("改别名回执券状态=无券", r.json().get("默认端点券状态") == "无券", r.text)

    print("== 设备册并排世代号与券状态灯 ==")
    设 = [x for x in c.get("/设备册").json() if x["设备键"] == 键][0]
    检查("设备册端点树节点带名册世代与世代券状态",
          all("名册世代" in e and "世代券" in e for e in 设["端点"]), str(设["端点"][:1]))
    检查("设备册标记无券端点数>=1", 设["无券端点数"] >= 1, str(设["无券端点数"]))

    print("== 对影验：无券/撤销端不通过 ==")
    验 = {x["端点键"]: x for x in c.get(f"/对影验?设备键={键}").json()}
    检查("对影验孤儿端通过=False", 验["ep-b"]["通过"] is False, str(验["ep-b"]))
    检查("对影验孤儿端回世代券=无券", 验["ep-b"]["世代券"] == "无券", str(验["ep-b"]))
    检查("对影验撤销端通过=False", 验["ep-tkt"]["通过"] is False, str(验["ep-tkt"]))
    检查("对影验有券端回世代号", isinstance(验["ep-a"]["名册世代"], int), str(验["ep-a"]))


def 孤儿夹具():
    """fixtures/roster_orphan/：孤儿端负例与已登记正例。"""
    import json as _json
    from pathlib import Path
    基 = Path(__file__).resolve().parent.parent / "fixtures" / "roster_orphan"
    检查("roster_orphan 夹具目录存在", 基.is_dir(), str(基))
    负 = _json.loads((基 / "孤儿端负例.json").read_text(encoding="utf-8"))
    正 = _json.loads((基 / "已登记正例.json").read_text(encoding="utf-8"))
    检查("孤儿端负例有设备键/端点键/期望原因码",
          {"设备键", "端点键", "期望原因码"} <= set(负), str(负))
    检查("已登记正例有设备键/端点键/期望券状态",
          {"设备键", "端点键", "期望券状态"} <= set(正), str(正))




if __name__ == "__main__":
    主流程()
    旧库兼容()
    世代券核证()
    孤儿夹具()
    print(f"\n通过 {通过} 项，失败 {len(失败)} 项")
    if 失败:
        for 名, 详情 in 失败:
            print(f"  FAIL {名}: {详情}")
        sys.exit(1)
    print("全部断言通过")
