import json
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接
from app.seed import 现在, 缺端点原因码, 默认端点

api = APIRouter()


别名猜端原因码 = "ENDPOINT_ALIAS_FUZZY"
未登记原因码 = "ENDPOINT_NOT_REGISTERED"
载荷缺端原因码 = "ENDPOINT_KEY_MISSING"


def 行(r):
    return dict(r) if r is not None else None


def 记闭账(c, 设备键: str, 端点键: str, 场景: str, 原因码: str, 详情: str) -> str:
    """失败闭：拒绝事件落闭台账，带原因码。"""
    号 = "CLS-" + uuid.uuid4().hex[:10]
    c.execute(
        "INSERT INTO 闭台账(号,设备键,端点键,场景,原因码,详情,记时) VALUES(?,?,?,?,?,?,?)",
        (号, 设备键, 端点键, 场景, 原因码, 详情, 现在()),
    )
    return 号


def 校验端点(c, 设备键: str, 端点键: str, 场景: str):
    """硬隔离：只认端点键精确匹配，禁止别名字符串模糊匹配；未登记即失败闭。"""
    设备 = c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (设备键,)).fetchone()
    if not 设备:
        号 = 记闭账(c, 设备键, 端点键, 场景, "DEVICE_NOT_REGISTERED", "设备不在册")
        c.commit()
        raise HTTPException(400, f"设备不在册（闭台账 {号}）")
    端 = c.execute(
        "SELECT 1 FROM 端点表 WHERE 设备键=? AND 端点键=?", (设备键, 端点键)
    ).fetchone()
    if not 端:
        号 = 记闭账(c, 设备键, 端点键, 场景, 未登记原因码, f"端点 {端点键} 未在端点表登记")
        c.commit()
        raise HTTPException(
            400,
            f"端点未登记，失败闭（原因码 {未登记原因码}，闭台账 {号}）",
        )
    return 端




class 端点入(BaseModel):
    设备键: str
    端点键: str
    端点别名: str = ""


class 端点批入(BaseModel):
    设备键: str
    端点: list[端点入] = Field(default_factory=list)


@api.post("/多端/登记端点")
def 登记端点(body: 端点入):
    if not body.端点键 or not body.端点键.strip():
        
        c = 连接()
        号 = 记闭账(c, body.设备键, "", "登记端点", 载荷缺端原因码, "登记载荷缺少端点键")
        c.commit()
        c.close()
        raise HTTPException(400, f"缺端点键，失败闭（原因码 {载荷缺端原因码}，闭台账 {号}）")
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册，请先登记设备")
    ts = 现在()
    c.execute(
        "INSERT INTO 端点表(设备键,端点键,端点别名,入册时,更新时) VALUES(?,?,?,?,?) "
        "ON CONFLICT(设备键,端点键) DO UPDATE SET 端点别名=excluded.端点别名,更新时=excluded.更新时",
        (body.设备键, body.端点键, body.端点别名, ts, ts),
    )
    
    c.execute(
        "INSERT INTO 影子台(设备键,端点键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时) "
        "VALUES(?,?,'{}','{}','未齐',0,0,?) "
        "ON CONFLICT(设备键,端点键) DO UPDATE SET 更新时=影子台.更新时",
        (body.设备键, body.端点键, ts),
    )
    c.commit()
    c.close()
    return {"ok": True, "设备键": body.设备键, "端点键": body.端点键}


@api.post("/多端/登记两端点")
def 登记两端点(body: 端点批入):
    """预置：一次登记网关下挂的两个端点，同设备键、不同端点键。"""
    if not body.端点:
        raise HTTPException(400, "端点列表为空")
    结果 = []
    for 端 in body.端点:
        if 端.设备键 != body.设备键:
            端.设备键 = body.设备键
        结果.append(登记端点(端))
    return {"ok": True, "登记数": len(结果), "端点": 结果}




@api.get("/多端/名册")
def 名册(设备键: str | None = None):
    """名册口：返回设备键、端点列表、影子行数、valid（端点与影子一一对应才算有效）。"""
    c = 连接()
    if 设备键:
        设备们 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (设备键,)).fetchall()
    else:
        设备们 = c.execute("SELECT * FROM 设备册 ORDER BY 设备键").fetchall()
    out = []
    for d in 设备们:
        键 = d["设备键"]
        端们 = [
            行(r)
            for r in c.execute(
                "SELECT 设备键,端点键,端点别名,入册时,更新时 FROM 端点表 WHERE 设备键=? ORDER BY 端点键",
                (键,),
            ).fetchall()
        ]
        影数 = c.execute(
            "SELECT COUNT(*) n FROM 影子台 WHERE 设备键=?", (键,)
        ).fetchone()["n"]
        令数 = c.execute(
            "SELECT COUNT(*) n FROM 指令廊 WHERE 设备键=?", (键,)
        ).fetchone()["n"]
        
        影端数 = c.execute(
            "SELECT COUNT(DISTINCT 端点键) n FROM 影子台 WHERE 设备键=?", (键,)
        ).fetchone()["n"]
        valid = len(端们) > 0 and len(端们) == 影数 == 影端数
        out.append(
            {
                "设备键": 键,
                "别名": d["别名"],
                "在线": d["在线"],
                "端点列表": 端们,
                "端点数": len(端们),
                "影子行数": 影数,
                "指令数": 令数,
                "valid": valid,
            }
        )
    c.close()
    return out




class 端影入(BaseModel):
    设备键: str
    端点键: str
    载荷: dict = Field(default_factory=dict)


@api.post("/多端/上报")
def 端点上报(body: 端影入):
    """分立影子上报：按 (设备键,端点键) 落各自影子行；跨端点并发写各落各行，失败闭而不是互踩。"""
    c = 连接()
    校验端点(c, body.设备键, body.端点键, "端点上报")
    ts = 现在()
    上报文 = json.dumps(body.载荷, ensure_ascii=False, sort_keys=True)
    影 = c.execute(
        "SELECT * FROM 影子台 WHERE 设备键=? AND 端点键=?",
        (body.设备键, body.端点键),
    ).fetchone()
    期望文 = 影["期望载荷"] if 影 else "{}"
    对齐 = "已齐" if 期望文 == 上报文 else "未齐"
    版 = (影["上报版"] + 1) if 影 else 1
    c.execute(
        "INSERT INTO 影子台(设备键,端点键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时) "
        "VALUES(?,?,?,?,?,?,?,?) "
        "ON CONFLICT(设备键,端点键) DO UPDATE SET 上报载荷=excluded.上报载荷,对齐态=excluded.对齐态,"
        "上报版=excluded.上报版,更新时=excluded.更新时",
        (body.设备键, body.端点键, 期望文, 上报文, 对齐,
         影["期望版"] if 影 else 0, 版, ts),
    )
    c.execute("UPDATE 设备册 SET 在线='在线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
    c.commit()
    c.close()
    return {
        "ok": True,
        "设备键": body.设备键,
        "端点键": body.端点键,
        "对齐态": 对齐,
        "上报版": 版,
    }


@api.post("/多端/期望")
def 端点期望(body: 端影入):
    c = 连接()
    校验端点(c, body.设备键, body.端点键, "端点期望")
    ts = 现在()
    期望文 = json.dumps(body.载荷, ensure_ascii=False, sort_keys=True)
    影 = c.execute(
        "SELECT * FROM 影子台 WHERE 设备键=? AND 端点键=?",
        (body.设备键, body.端点键),
    ).fetchone()
    上报文 = 影["上报载荷"] if 影 else "{}"
    对齐 = "已齐" if 期望文 == 上报文 else "未齐"
    版 = (影["期望版"] + 1) if 影 else 1
    c.execute(
        "INSERT INTO 影子台(设备键,端点键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时) "
        "VALUES(?,?,?,?,?,?,?,?) "
        "ON CONFLICT(设备键,端点键) DO UPDATE SET 期望载荷=excluded.期望载荷,对齐态=excluded.对齐态,"
        "期望版=excluded.期望版,更新时=excluded.更新时",
        (body.设备键, body.端点键, 期望文, 上报文, 对齐,
         版, 影["上报版"] if 影 else 0, ts),
    )
    c.commit()
    c.close()
    return {
        "ok": True,
        "设备键": body.设备键,
        "端点键": body.端点键,
        "对齐态": 对齐,
        "期望版": 版,
    }




class 端令入(BaseModel):
    设备键: str
    端点键: str | None = None
    端点别名: str | None = None  
    动作: str
    载荷: dict = Field(default_factory=dict)
    凭证指纹: str | None = None


@api.post("/多端/下发")
def 端点下发(body: 端令入):
    """下发必须能定位端点：缺端点键/别名猜端点/未登记端点一律失败闭并写原因码。"""
    c = 连接()
    ts = 现在()

    
    if not body.端点键 or not body.端点键.strip():
        号 = 记闭账(
            c, body.设备键, "", "端点下发", 缺端点原因码,
            f"下发动作 {body.动作} 未带端点键，无法定位端点",
        )
        c.commit()
        c.close()
        raise HTTPException(
            400, f"缺端点键下发失败闭（原因码 {缺端点原因码}，闭台账 {号}）"
        )

    
    if body.端点别名 and body.端点别名.strip() and body.端点别名.strip() != body.端点键:
        号 = 记闭账(
            c, body.设备键, body.端点键, "端点下发", 别名猜端原因码,
            f"试图以别名 {body.端点别名} 模糊定位端点，只认端点键 {body.端点键}",
        )
        c.commit()
        c.close()
        raise HTTPException(
            400, f"禁止别名模糊匹配端点（原因码 {别名猜端原因码}，闭台账 {号}）"
        )

    
    校验端点(c, body.设备键, body.端点键, "端点下发")

    设备 = c.execute(
        "SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)
    ).fetchone()
    指纹 = body.凭证指纹 or 设备["凭证指纹"]
    令号 = "CMD-" + uuid.uuid4().hex[:10]

    if 指纹 != 设备["凭证指纹"]:
        c.execute(
            "INSERT INTO 指令廊(令号,设备键,端点键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明) "
            "VALUES(?,?,?,?,?,'拒令',?,?,?,'凭证指纹与在册不符')",
            (令号, body.设备键, body.端点键, body.动作,
             json.dumps(body.载荷, ensure_ascii=False), 指纹, ts, ts),
        )
        c.commit()
        c.close()
        return {"令号": 令号, "状态": "拒令", "端点键": body.端点键, "说明": "凭证指纹与在册不符"}

    if 设备["在线"] == "离线":
        c.execute(
            "INSERT INTO 指令廊(令号,设备键,端点键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明) "
            "VALUES(?,?,?,?,?,'在途',?,?,'','离线积压')",
            (令号, body.设备键, body.端点键, body.动作,
             json.dumps(body.载荷, ensure_ascii=False), 指纹, ts),
        )
        序 = c.execute(
            "SELECT COALESCE(MAX(序),0)+1 n FROM 补投条 WHERE 设备键=? AND 端点键=? AND 状态='积压'",
            (body.设备键, body.端点键),
        ).fetchone()["n"]
        条号 = "Q-" + uuid.uuid4().hex[:10]
        c.execute(
            "INSERT INTO 补投条(条号,设备键,端点键,令号,序,状态,入条时) VALUES(?,?,?,?,?,'积压',?)",
            (条号, body.设备键, body.端点键, 令号, 序, ts),
        )
        c.commit()
        c.close()
        return {"令号": 令号, "状态": "在途", "端点键": body.端点键, "说明": "离线积压", "条号": 条号}

    c.execute(
        "INSERT INTO 指令廊(令号,设备键,端点键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明) "
        "VALUES(?,?,?,?,?,'送达',?,?,?,'在线直达')",
        (令号, body.设备键, body.端点键, body.动作,
         json.dumps(body.载荷, ensure_ascii=False), 指纹, ts, ts),
    )
    c.commit()
    c.close()
    return {"令号": 令号, "状态": "送达", "端点键": body.端点键, "说明": "在线直达"}




class 共享上报入(BaseModel):
    设备键: str
    端点键: str
    载荷: dict = Field(default_factory=dict)


@api.post("/多端/共享影子/上报")
def 共享影子上报(body: 共享上报入):
    """对照夹具：设备级共享影子——同设备键只有一行，多端点上报互相覆盖，只留末次端点。"""
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    上报文 = json.dumps(body.载荷, ensure_ascii=False, sort_keys=True)
    旧 = c.execute("SELECT * FROM 共享影子 WHERE 设备键=?", (body.设备键,)).fetchone()
    期望文 = 旧["期望载荷"] if 旧 else "{}"
    对齐 = "已齐" if 期望文 == 上报文 else "未齐"
    版 = (旧["上报版"] + 1) if 旧 else 1
    c.execute(
        "INSERT INTO 共享影子(设备键,末次端点键,期望载荷,上报载荷,对齐态,上报版,更新时) "
        "VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(设备键) DO UPDATE SET 末次端点键=excluded.末次端点键,"
        "上报载荷=excluded.上报载荷,对齐态=excluded.对齐态,上报版=excluded.上报版,更新时=excluded.更新时",
        (body.设备键, body.端点键, 期望文, 上报文, 对齐, 版, ts),
    )
    c.commit()
    行数 = c.execute(
        "SELECT COUNT(*) n FROM 共享影子 WHERE 设备键=?", (body.设备键,)
    ).fetchone()["n"]
    c.close()
    return {
        "ok": True,
        "模式": "设备级共享影子",
        "设备键": body.设备键,
        "末次端点键": body.端点键,
        "影子行数": 行数,
        "上报版": 版,
        "对齐态": 对齐,
    }


@api.get("/多端/共享影子")
def 列共享影子():
    c = 连接()
    rows = [行(r) for r in c.execute(
        "SELECT * FROM 共享影子 ORDER BY 更新时 DESC"
    ).fetchall()]
    c.close()
    return rows




@api.get("/多端/闭台账")
def 列闭账():
    c = 连接()
    rows = [行(r) for r in c.execute(
        "SELECT * FROM 闭台账 ORDER BY 记时 DESC"
    ).fetchall()]
    c.close()
    return rows
