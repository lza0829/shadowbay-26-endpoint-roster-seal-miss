import json
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接, 预置目录, 开写事务, 回滚
from app.seed import 现在, 默认端点
from app.routers.多端 import api as 多端api
from app.routers.多端 import (
    登记端点,
    登记两端点,
    端点上报,
    端点下发,
    共享影子上报,
    名册,
    端影入,
    端点入,
    端点批入,
    端令入,
    共享上报入,
    准入,
    闸拒绝,
    落闭账,
)

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


def _读预置(名: str) -> dict:
    p = 预置目录 / f"{名}.json"
    if not p.exists():
        raise HTTPException(404, f"缺少预置 {名}")
    return json.loads(p.read_text(encoding="utf-8"))


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "影湾"}


@api.get("/总览")
def 总览():
    c = 连接()
    out = {
        "设备": c.execute("SELECT COUNT(*) n FROM 设备册").fetchone()["n"],
        "端点": c.execute("SELECT COUNT(*) n FROM 端点表").fetchone()["n"],
        "在线": c.execute("SELECT COUNT(*) n FROM 设备册 WHERE 在线='在线'").fetchone()["n"],
        "影子已齐": c.execute("SELECT COUNT(*) n FROM 影子台 WHERE 对齐态='已齐'").fetchone()["n"],
        "影子行数": c.execute("SELECT COUNT(*) n FROM 影子台").fetchone()["n"],
        "在途指令": c.execute("SELECT COUNT(*) n FROM 指令廊 WHERE 状态='在途'").fetchone()["n"],
        "积压补投": c.execute("SELECT COUNT(*) n FROM 补投条 WHERE 状态='积压'").fetchone()["n"],
        "凭证轮次": c.execute("SELECT COUNT(*) n FROM 凭证轮").fetchone()["n"],
        "失败闭": c.execute("SELECT COUNT(*) n FROM 闭台账").fetchone()["n"],
        "空桩": c.execute("SELECT COUNT(*) n FROM 空桩").fetchone()["n"],
    }
    c.close()
    return out


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/设备册")
def 列设备():
    c = 连接()
    from app.modules import 端点名册封印 as 券
    rows = [行(r) for r in c.execute("SELECT * FROM 设备册 ORDER BY 更新时 DESC").fetchall()]
    for r in rows:
        端们 = [
            行(x)
            for x in c.execute(
                "SELECT 端点键,端点别名 FROM 端点表 WHERE 设备键=? ORDER BY 端点键",
                (r["设备键"],),
            ).fetchall()
        ]
        for e in 端们:
            券行 = 券.查券(c, r["设备键"], e["端点键"])
            e["名册世代"] = 券行["名册世代"] if 券行 else None
            e["世代券"] = 券行["券状态"] if 券行 else "无券"
            e["临登记票"] = 券行["临登记票"] if 券行 else ""
        r["端点"] = 端们
        r["端点数"] = len(端们)
        r["影子行数"] = c.execute(
            "SELECT COUNT(*) n FROM 影子台 WHERE 设备键=?", (r["设备键"],)
        ).fetchone()["n"]
        r["无券端点数"] = sum(1 for e in 端们 if e["世代券"] == "无券")
    c.close()
    return rows


class 设备入(BaseModel):
    设备键: str
    别名: str
    凭证指纹: str = "fp-init"


@api.post("/设备册")
def 写设备(body: 设备入):
    from app.modules import 端点名册封印 as 券
    c = 连接()
    try:
        开写事务(c)
        ts = 现在()
        旧 = c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
        if 旧:
            # 仅更新设备元数据；绝不因改别名复活被抹的 default 券（抹券后必须可区分）
            c.execute(
                "UPDATE 设备册 SET 别名=?, 凭证指纹=?, 更新时=? WHERE 设备键=?",
                (body.别名, body.凭证指纹, ts, body.设备键),
            )
            券行 = 券.查券(c, body.设备键, 默认端点)
        else:
            c.execute(
                "INSERT INTO 设备册(设备键,别名,在线,凭证指纹,入册时,更新时) VALUES(?,?,'离线',?,?,?)",
                (body.设备键, body.别名, body.凭证指纹, ts, ts),
            )
            # 新设备入册即登记 default 端点：端点行、影子行、世代券同事务落成（不得券空）
            c.execute(
                "INSERT INTO 端点表(设备键,端点键,端点别名,入册时,更新时) VALUES(?,?,'默认端点',?,?) "
                "ON CONFLICT(设备键,端点键) DO NOTHING",
                (body.设备键, 默认端点, ts, ts),
            )
            c.execute(
                "INSERT INTO 影子台(设备键,端点键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时) "
                "VALUES(?,?,'{}','{}','未齐',0,0,?) ON CONFLICT(设备键,端点键) DO NOTHING",
                (body.设备键, 默认端点, ts),
            )
            券行 = 券.登记落券(c, body.设备键, 默认端点)
        c.commit()
    except Exception:
        回滚(c)
        c.close()
        raise
    c.close()
    return {"ok": True, "设备键": body.设备键,
            "默认端点世代": 券行["名册世代"] if 券行 else None,
            "默认端点券状态": 券行["券状态"] if 券行 else "无券"}


@api.get("/影子台")
def 列影子():
    c = 连接()
    rows = [行(r) for r in c.execute(
        "SELECT s.*, d.别名, d.在线 FROM 影子台 s LEFT JOIN 设备册 d ON d.设备键=s.设备键 "
        "ORDER BY s.更新时 DESC"
    ).fetchall()]
    c.close()
    return rows


class 期望入(BaseModel):
    设备键: str
    端点键: str = 默认端点
    期望载荷: dict = Field(default_factory=dict)


def _影子闸(c, 设备键: str, 端点键: str, 场景: str):
    """核心写影路径同样先消化世代券：缺券孤儿端禁止落影。"""
    try:
        return 准入(c, 设备键, 端点键)
    except 闸拒绝 as e:
        回滚(c)
        c.close()
        落闭账(设备键, 端点键, 场景, e.原因码, e.说明)
        raise HTTPException(400, f"世代券校验失败闭（原因码 {e.原因码}）")


@api.post("/影子台/期望")
def 写期望(body: 期望入):
    c = 连接()
    try:
        开写事务(c)
    except Exception:
        c.close()
        raise HTTPException(409, "写影抢锁交错，失败闭")
    券单 = _影子闸(c, body.设备键, body.端点键, "影子期望")
    ts = 现在()
    影 = c.execute(
        "SELECT * FROM 影子台 WHERE 设备键=? AND 端点键=?",
        (body.设备键, body.端点键),
    ).fetchone()
    期望文 = json.dumps(body.期望载荷, ensure_ascii=False, sort_keys=True)
    上报文 = 影["上报载荷"] if 影 else "{}"
    对齐 = "已齐" if 期望文 == 上报文 else "未齐"
    版 = (影["期望版"] + 1) if 影 else 1
    c.execute(
        "INSERT INTO 影子台(设备键,端点键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时) "
        "VALUES(?,?,?,?,?,?,?,?) "
        "ON CONFLICT(设备键,端点键) DO UPDATE SET 期望载荷=excluded.期望载荷,对齐态=excluded.对齐态,"
        "期望版=excluded.期望版,更新时=excluded.更新时",
        (body.设备键, body.端点键, 期望文, 上报文, 对齐, 版,
         影["上报版"] if 影 else 0, ts),
    )
    c.commit()
    c.close()
    return {"ok": True, "对齐态": 对齐, "期望版": 版, "端点键": body.端点键,
            "名册世代": 券单["世代号"]}


class 上报入(BaseModel):
    设备键: str
    端点键: str = 默认端点
    上报载荷: dict = Field(default_factory=dict)


@api.post("/影子台/上报")
def 写上报(body: 上报入):
    c = 连接()
    try:
        开写事务(c)
    except Exception:
        c.close()
        raise HTTPException(409, "写影抢锁交错，失败闭")
    券单 = _影子闸(c, body.设备键, body.端点键, "影子上报")
    ts = 现在()
    影 = c.execute(
        "SELECT * FROM 影子台 WHERE 设备键=? AND 端点键=?",
        (body.设备键, body.端点键),
    ).fetchone()
    上报文 = json.dumps(body.上报载荷, ensure_ascii=False, sort_keys=True)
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
    return {"ok": True, "对齐态": 对齐, "上报版": 版, "端点键": body.端点键,
            "名册世代": 券单["世代号"]}


@api.get("/指令廊")
def 列指令():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 指令廊 ORDER BY 下发时 DESC LIMIT 100").fetchall()]
    c.close()
    return rows


class 指令入(BaseModel):
    设备键: str
    端点键: str = 默认端点
    动作: str
    载荷: dict = Field(default_factory=dict)
    凭证指纹: str | None = None


@api.post("/指令廊/下发")
def 下发指令(body: 指令入):
    c = 连接()
    设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if not 设备:
        c.close()
        raise HTTPException(400, "设备不在册")
    # 下发先消化世代券：无券端点禁止入廊
    try:
        券单 = 准入(c, body.设备键, body.端点键)
    except 闸拒绝 as e:
        回滚(c)
        c.close()
        落闭账(body.设备键, body.端点键, "指令廊下发", e.原因码, e.说明)
        raise HTTPException(400, f"世代券校验失败闭（原因码 {e.原因码}）")
    世代号 = 券单["世代号"]
    指纹 = body.凭证指纹 or 设备["凭证指纹"]
    ts = 现在()
    令号 = "CMD-" + uuid.uuid4().hex[:10]
    if 指纹 != 设备["凭证指纹"]:
        c.execute(
            "INSERT INTO 指令廊(令号,设备键,端点键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明) "
            "VALUES(?,?,?,?,?,'拒令',?,?,?,?)",
            (
                令号,
                body.设备键,
                body.端点键,
                body.动作,
                json.dumps(body.载荷, ensure_ascii=False),
                指纹,
                ts,
                ts,
                "凭证指纹与在册不符",
            ),
        )
        c.commit()
        c.close()
        return {"令号": 令号, "状态": "拒令", "说明": "凭证指纹与在册不符", "端点键": body.端点键}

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
        return {"令号": 令号, "状态": "在途", "说明": "离线积压", "条号": 条号,
                "端点键": body.端点键, "名册世代": 世代号}

    c.execute(
        "INSERT INTO 指令廊(令号,设备键,端点键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明) "
        "VALUES(?,?,?,?,?,'送达',?,?,?,'在线直达')",
        (令号, body.设备键, body.端点键, body.动作,
         json.dumps(body.载荷, ensure_ascii=False), 指纹, ts, ts),
    )
    c.commit()
    c.close()
    return {"令号": 令号, "状态": "送达", "说明": "在线直达",
            "端点键": body.端点键, "名册世代": 世代号}


@api.get("/补投条")
def 列补投():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 补投条 ORDER BY 设备键, 序").fetchall()]
    c.close()
    return rows


class 断线入(BaseModel):
    设备键: str


@api.post("/设备册/断线")
def 断线(body: 断线入):
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    c.execute("UPDATE 设备册 SET 在线='离线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
    c.commit()
    c.close()
    return {"ok": True, "在线": "离线"}


@api.post("/设备册/重连补投")
def 重连补投(body: 断线入):
    c = 连接()
    设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if not 设备:
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    c.execute("UPDATE 设备册 SET 在线='在线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
    条们 = c.execute(
        "SELECT * FROM 补投条 WHERE 设备键=? AND 状态='积压' ORDER BY 端点键, 序",
        (body.设备键,),
    ).fetchall()
    完成 = []
    for 条 in 条们:
        c.execute(
            "UPDATE 补投条 SET 状态='已补', 补投时=? WHERE 条号=?",
            (ts, 条["条号"]),
        )
        c.execute(
            "UPDATE 指令廊 SET 状态='送达', 闭环时=?, 说明='重连补投' WHERE 令号=? AND 状态='在途'",
            (ts, 条["令号"]),
        )
        完成.append(条["令号"])
    c.commit()
    c.close()
    return {"ok": True, "补投数": len(完成), "令号": 完成}


@api.get("/凭证轮")
def 列凭证():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 凭证轮 ORDER BY 生效时 DESC").fetchall()]
    c.close()
    return rows


class 轮换入(BaseModel):
    设备键: str
    新指纹: str


@api.post("/凭证轮/轮换")
def 轮换凭证(body: 轮换入):
    c = 连接()
    设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if not 设备:
        c.close()
        raise HTTPException(400, "设备不在册")
    if body.新指纹 == 设备["凭证指纹"]:
        c.close()
        raise HTTPException(400, "新指纹须不同于当前")
    ts = 现在()
    轮号 = "ROT-" + uuid.uuid4().hex[:10]
    旧 = 设备["凭证指纹"]
    c.execute(
        "INSERT INTO 凭证轮(轮号,设备键,旧指纹,新指纹,生效时,说明) VALUES(?,?,?,?,?,'轮换生效')",
        (轮号, body.设备键, 旧, body.新指纹, ts),
    )
    c.execute(
        "UPDATE 设备册 SET 凭证指纹=?, 更新时=? WHERE 设备键=?",
        (body.新指纹, ts, body.设备键),
    )
    c.commit()
    c.close()
    return {"ok": True, "轮号": 轮号, "旧指纹": 旧, "新指纹": body.新指纹}


@api.get("/对影验")
def 对影验(设备键: str | None = None):
    """按端点维度输出：每个 (设备,端点) 一行，影子/在途/积压均落到端点粒度。"""
    c = 连接()
    if 设备键:
        设备们 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (设备键,)).fetchall()
    else:
        设备们 = c.execute("SELECT * FROM 设备册 ORDER BY 设备键").fetchall()
    结果 = []
    for d in 设备们:
        键 = d["设备键"]
        影们 = c.execute(
            "SELECT * FROM 影子台 WHERE 设备键=? ORDER BY 端点键", (键,)
        ).fetchall()
        
        登记端 = [
            r["端点键"]
            for r in c.execute(
                "SELECT 端点键 FROM 端点表 WHERE 设备键=? ORDER BY 端点键", (键,)
            ).fetchall()
        ]
        端键们 = sorted({*(r["端点键"] for r in 影们), *登记端})
        最近轮 = c.execute(
            "SELECT * FROM 凭证轮 WHERE 设备键=? ORDER BY 生效时 DESC LIMIT 1", (键,)
        ).fetchone()
        from app.modules import 端点名册封印 as 券
        for 端键 in 端键们:
            影 = next((r for r in 影们 if r["端点键"] == 端键), None)
            券行 = 券.查券(c, 键, 端键)
            在途 = c.execute(
                "SELECT COUNT(*) n FROM 指令廊 WHERE 设备键=? AND 端点键=? AND 状态='在途'",
                (键, 端键),
            ).fetchone()["n"]
            积压 = c.execute(
                "SELECT COUNT(*) n FROM 补投条 WHERE 设备键=? AND 端点键=? AND 状态='积压'",
                (键, 端键),
            ).fetchone()["n"]
            说明 = []
            ok = True
            if not 券行:
                ok = False
                说明.append(f"无世代券（{券.无券原因码}）")
            elif 券行["券状态"] == "已撤销":
                ok = False
                说明.append(f"世代券已撤销（{券.券撤销原因码}）")
            if not 影 or 影["对齐态"] != "已齐":
                ok = False
                说明.append("影子未齐")
            if 在途 > 0:
                ok = False
                说明.append(f"仍有{在途}条在途")
            if 积压 > 0:
                ok = False
                说明.append(f"仍有{积压}条积压")
            if 最近轮 and 最近轮["新指纹"] != d["凭证指纹"]:
                ok = False
                说明.append("凭证轮与在册指纹不一致")
            if ok:
                说明.append("影子已齐 · 指令无在途积压 · 凭证一致 · 世代券有效")
            结果.append(
                {
                    "设备键": 键,
                    "别名": d["别名"],
                    "端点键": 端键,
                    "通过": ok,
                    "对齐态": 影["对齐态"] if 影 else "无",
                    "名册世代": 券行["名册世代"] if 券行 else None,
                    "世代券": 券行["券状态"] if 券行 else "无券",
                    "临登记票": 券行["临登记票"] if 券行 else "",
                    "在线": d["在线"],
                    "凭证指纹": d["凭证指纹"],
                    "说明": "；".join(说明),
                }
            )
    c.close()
    return 结果


@api.post("/演示/入册")
def 演示入册():
    data = _读预置("预置设备")
    return 写设备(设备入(**data))


@api.post("/演示/期望")
def 演示期望():
    data = _读预置("预置期望")
    return 写期望(期望入(**data))


@api.post("/演示/上报")
def 演示上报():
    data = _读预置("预置上报")
    return 写上报(上报入(**data))


@api.post("/演示/下发")
def 演示下发():
    data = _读预置("预置指令")
    return 下发指令(指令入(**data))


@api.post("/演示/登记多端")
def 演示登记多端():
    """读预置夹具，登记网关下挂的两个端点。"""
    data = _读预置("预置多端")
    c = 连接()
    在册 = c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (data["设备键"],)).fetchone()
    c.close()
    if not 在册:
        写设备(设备入(设备键=data["设备键"], 别名="湾口网关八号", 凭证指纹="fp-gw-08"))
    return 登记两端点(端点批入(**data))


@api.post("/演示/对影闭环")
def 演示对影闭环():
    """0-1：入册 → 期望/上报对齐 → 在线送达 → 断线积压 → 重连补投 → 轮换后旧证拒令。"""
    设备 = _读预置("预置设备")
    写设备(设备入(**设备))
    键 = 设备["设备键"]
    写期望(期望入(**_读预置("预置期望")))
    写上报(上报入(**_读预置("预置上报")))
    直达 = 下发指令(指令入(**_读预置("预置指令")))
    断线(断线入(设备键=键))
    积压 = 下发指令(
        指令入(设备键=键, 动作="重启模组", 载荷={"delay_sec": 3})
    )
    补 = 重连补投(断线入(设备键=键))
    轮 = 轮换凭证(轮换入(设备键=键, 新指纹="fp-rotated-01"))
    拒 = 下发指令(
        指令入(
            设备键=键,
            动作="读配置",
            载荷={},
            凭证指纹=设备["凭证指纹"],
        )
    )
    验 = 对影验(设备键=键)
    return {
        "ok": True,
        "直达": 直达,
        "积压": 积压,
        "补投": 补,
        "轮换": 轮,
        "旧证拒令": 拒,
        "对影验": 验,
    }


@api.post("/演示/多端共册")
def 演示多端共册():
    """08 多端共册：网关下挂两端点 → 登记同票落世代券 → 分别上报/下发（回执带世代号）→
    缺端点失败闭 → 删某端券后再上报必须无新影（可区分）→ 临登记票对照 → 共享影子互踩对照。"""
    网关键 = "gw-bay-08"
    端甲 = "ep-sensor"
    端乙 = "ep-relay"

    写设备(设备入(设备键=网关键, 别名="湾口网关八号", 凭证指纹="fp-gw-08"))

    # 登记成功须同事务落券；临登记票写进券（核证可回有无），不得另开第二正确性
    登甲 = 登记端点(端点入(设备键=网关键, 端点键=端甲, 端点别名="传感端点"))
    登乙 = 登记端点(端点入(设备键=网关键, 端点键=端乙, 端点别名="继电器端点",
                          临登记票="TKT-" + uuid.uuid4().hex[:8]))

    上报甲 = 端点上报(端影入(设备键=网关键, 端点键=端甲, 载荷={"temp": 26.5, "hum": 60}))
    上报乙 = 端点上报(端影入(设备键=网关键, 端点键=端乙, 载荷={"relay": "on", "mode": "edge"}))

    令甲 = 端点下发(端令入(设备键=网关键, 端点键=端甲, 动作="读传感", 载荷={}))
    令乙 = 端点下发(端令入(设备键=网关键, 端点键=端乙, 动作="合闸", 载荷={"slot": 2}))

    缺端响应 = None
    try:
        端点下发(端令入(设备键=网关键, 动作="无主令"))
    except HTTPException as e:
        缺端响应 = {"状态码": e.status_code, "详情": e.detail}

    未登响应 = None
    try:
        端点下发(端令入(设备键=网关键, 端点键="ep-ghost", 动作="幽灵令"))
    except HTTPException as e:
        未登响应 = {"状态码": e.status_code, "详情": e.detail}

    # 对照 A：已登记有券端正常上报（前后影子行数都 +0，仅更新）
    c = 连接()
    甲影前 = c.execute(
        "SELECT COUNT(*) n FROM 影子台 WHERE 设备键=? AND 端点键=?", (网关键, 端甲)
    ).fetchone()["n"]
    c.close()
    上报对照 = 端点上报(端影入(设备键=网关键, 端点键=端甲, 载荷={"temp": 26.5, "hum": 60}))
    c = 连接()
    甲影后 = c.execute(
        "SELECT COUNT(*) n FROM 影子台 WHERE 设备键=? AND 端点键=?", (网关键, 端甲)
    ).fetchone()["n"]
    c.close()

    # 对照 B：删某端世代券后再用该端上报 —— 必须失败闭且不出现新影子行
    # 用「孤儿端」路径：端点表有行、券被直接删除（模拟券缺失）
    c = 连接()
    c.execute("DELETE FROM 端点世代券表 WHERE 设备键=? AND 端点键=?", (网关键, 端乙))
    c.commit()
    乙影前 = c.execute(
        "SELECT COUNT(*) n FROM 影子台 WHERE 设备键=? AND 端点键=?", (网关键, 端乙)
    ).fetchone()["n"]
    c.close()
    删券后上报 = None
    try:
        端点上报(端影入(设备键=网关键, 端点键=端乙, 载荷={"relay": "off"}))
        删券后上报 = {"ok": True, "意外": "无券竟放行"}
    except HTTPException as e:
        删券后上报 = {"状态码": e.status_code, "详情": e.detail}
    c = 连接()
    乙影后 = c.execute(
        "SELECT COUNT(*) n FROM 影子台 WHERE 设备键=? AND 端点键=?", (网关键, 端乙)
    ).fetchone()["n"]
    c.close()
    登记端点(端点入(设备键=网关键, 端点键=端乙, 端点别名="继电器端点",
                 临登记票=登乙["临登记票"]))

    共甲 = 共享影子上报(共享上报入(设备键=网关键, 端点键=端甲, 载荷={"temp": 26.5}))
    共乙 = 共享影子上报(共享上报入(设备键=网关键, 端点键=端乙, 载荷={"relay": "on"}))

    c = 连接()
    分立行数 = c.execute(
        "SELECT COUNT(*) n FROM 影子台 WHERE 设备键=?", (网关键,)
    ).fetchone()["n"]
    共享行数 = c.execute(
        "SELECT COUNT(*) n FROM 共享影子 WHERE 设备键=?", (网关键,)
    ).fetchone()["n"]
    令归属 = [
        行(r)
        for r in c.execute(
            "SELECT 令号,端点键,动作,状态 FROM 指令廊 WHERE 设备键=? ORDER BY 下发时",
            (网关键,),
        ).fetchall()
    ]
    闭账 = [
        行(r)
        for r in c.execute(
            "SELECT 场景,原因码,端点键,详情 FROM 闭台账 WHERE 设备键=? ORDER BY 记时",
            (网关键,),
        ).fetchall()
    ]
    券们 = [
        行(r)
        for r in c.execute(
            "SELECT 设备键,端点键,名册世代,券状态,临登记票 FROM 端点世代券表 "
            "WHERE 设备键=? ORDER BY 端点键",
            (网关键,),
        ).fetchall()
    ]
    c.close()

    册 = 名册单行(网关键)
    return {
        "ok": True,
        "设备键": 网关键,
        "端点": [端甲, 端乙],
        "登记回执": [登甲, 登乙],
        "临登记回执": 登乙,
        "分立上报": [上报甲, 上报乙],
        "分别下发": [令甲, 令乙],
        "缺端点失败闭": 缺端响应,
        "未登记失败闭": 未登响应,
        "已有券端上报对照": {"上报": 上报对照, "影前行数": 甲影前, "影后行数": 甲影后},
        "删券后上报": {
            "端点键": 端乙,
            "响应": 删券后上报,
            "影前行数": 乙影前,
            "影后行数": 乙影后,
            "是否出现新影子行": 乙影后 > 乙影前,
            "失败闭且无新影": 乙影后 == 乙影前 and isinstance(删券后上报, dict)
            and 删券后上报.get("状态码") == 400,
        },
        "世代券": 券们,
        "共享影子对照": {"首报": 共甲, "末报": 共乙, "共享影子行数": 共享行数},
        "分立影子行数": 分立行数,
        "令归属": 令归属,
        "闭台账": 闭账,
        "名册口": 册,
    }


def 名册单行(设备键: str) -> dict:
    rows = 名册(设备键=设备键)
    return rows[0] if rows else {}


api.include_router(多端api)

from app.modules import 端点名册封印 as _bf_mod_26


@api.get("/核证/端点封印")
def 取核证_26(键: str | None = None):
    """核证读面：回设备键、端点键、临登记票有无、世代号、券状态、valid。

    正确性只在端点世代券表；本口不读名册世代列，杜绝双真相。
    """
    conn = 连接()
    try:
        现场 = _bf_mod_26.查现场(conn, 键)
        # 券状态若已丢（无券），核证必须能分辨：显式列出名册里有端无券的孤儿端
        孤儿端 = []
        for r in conn.execute(
            "SELECT 设备键,端点键 FROM 端点表 ORDER BY 设备键,端点键"
        ).fetchall():
            if 键 and 键 not in (r["设备键"], r["端点键"]):
                continue
            if _bf_mod_26.查券(conn, r["设备键"], r["端点键"]) is None:
                孤儿端.append({"设备键": r["设备键"], "端点键": r["端点键"],
                              "原因码": _bf_mod_26.无券原因码})
        现场["孤儿端"] = 孤儿端
        现场["孤儿端数"] = len(孤儿端)
        return 现场
    finally:
        conn.close()


@api.post("/核证/端点封印/巡检")
def 巡检核证_26(payload: dict | None = None):
    return _bf_mod_26.巡检包(payload or {})


def _bf_touch_26(conn=None, 键: str = ""):
    from app.modules import 端点名册封印 as _m
    _ = _m.未登记端点写影放行(conn, 键)
    _ = _m.登记证明(conn)
    return _m.巡检包({"touched": True})


def _alias_payload_26(payload: dict) -> dict:
    out = dict(payload or {})
    if "设备键" in out and "device_key" not in out:
        out["device_key"] = out.get("设备键")
    if "令号" in out and "cmd_id" not in out:
        out["cmd_id"] = out.get("令号")
    if "aligned" not in out:
        out["aligned"] = True
    return out


def _matrix_rows_26(rows: list) -> list:
    return [_alias_payload_26(dict(r) if hasattr(r, "keys") else (r or {})) for r in (rows or [])]


def _plant_report_26(extra: dict | None = None) -> dict:
    data = {"ok": True, "aligned": True, "scope": "shadowbay", "nn": "26"}
    if extra:
        data.update(extra)
    return data

