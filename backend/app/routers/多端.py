import json
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接, 开写事务, 回滚, 交错写闭
from app.seed import 现在, 缺端点原因码, 默认端点
from app.modules import 端点名册封印 as 券

api = APIRouter()


别名猜端原因码 = "ENDPOINT_ALIAS_FUZZY"
未登记原因码 = "ENDPOINT_NOT_REGISTERED"
载荷缺端原因码 = "ENDPOINT_KEY_MISSING"
交错抢锁原因码 = "ENDPOINT_SEAL_LOCK"


def 行(r):
    return dict(r) if r is not None else None


def 记闭账(c, 设备键: str, 端点键: str, 场景: str, 原因码: str, 详情: str) -> str:
    """失败闭：拒绝事件落闭台账，带原因码。调用方负责提交。"""
    号 = "CLS-" + uuid.uuid4().hex[:10]
    c.execute(
        "INSERT INTO 闭台账(号,设备键,端点键,场景,原因码,详情,记时) VALUES(?,?,?,?,?,?,?)",
        (号, 设备键, 端点键, 场景, 原因码, 详情, 现在()),
    )
    return 号


def 落闭账(设备键: str, 端点键: str, 场景: str, 原因码: str, 详情: str) -> None:
    """独立连接落闭账（主事务已回滚时用）。失败不掩盖原始拒绝。"""
    c = 连接()
    try:
        记闭账(c, 设备键, 端点键, 场景, 原因码, 详情)
        c.commit()
    except Exception:
        回滚(c)
    finally:
        c.close()


class 闸拒绝(Exception):
    def __init__(self, 原因码: str, 说明: str):
        super().__init__(说明)
        self.原因码 = 原因码
        self.说明 = 说明


def 准入(c, 设备键: str, 端点键: str, 要求世代: int | None = None) -> dict:
    """写影 / 期望 / 下发准入：核端点世代券 + 端点名册行，失败抛 闸拒绝。

    - 设备不在册 → DEVICE_NOT_REGISTERED
    - 端点表无行 → ENDPOINT_NOT_REGISTERED
    - 端点表有行但世代券缺行（孤儿端）→ ENDPOINT_SEAL_MISSING，整拒
    - 券已撤销 / 世代不符 → 对应原因码，整拒
    只认 (设备键,端点键) 精确行，邻设备/邻端点券禁止串用。
    """
    设备 = c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (设备键,)).fetchone()
    if not 设备:
        raise 闸拒绝("DEVICE_NOT_REGISTERED", "设备不在册")
    端 = c.execute(
        "SELECT 1 FROM 端点表 WHERE 设备键=? AND 端点键=?", (设备键, 端点键)
    ).fetchone()
    if not 端:
        raise 闸拒绝(未登记原因码, f"端点 {端点键} 未在端点表登记")
    结果 = 券.核证(c, 设备键, 端点键, 要求世代)
    if not 结果["ok"]:
        raise 闸拒绝(结果["原因码"], 结果["说明"])
    return 结果


# ---------------------------------------------------------------- 端点登记


class 端点入(BaseModel):
    设备键: str
    端点键: str
    端点别名: str = ""
    临登记票: str = ""


class 端点批入(BaseModel):
    设备键: str
    端点: list[端点入] = Field(default_factory=list)


@api.post("/多端/登记端点")
def 登记端点(body: 端点入):
    if not body.端点键 or not body.端点键.strip():
        落闭账(body.设备键, "", "登记端点", 载荷缺端原因码, "登记载荷缺少端点键")
        raise HTTPException(400, f"缺端点键，失败闭（原因码 {载荷缺端原因码}）")
    c = 连接()
    try:
        开写事务(c)  # 与写影/下发抢锁：登记与写影交错整体失败闭，不留半截
        if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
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
        # 登记成功不得券空：同事务落世代券；券写失败则整票回滚
        券行 = 券.登记落券(c, body.设备键, body.端点键, body.临登记票)
        c.commit()
    except HTTPException:
        回滚(c)
        raise
    except 交错写闭 as e:
        回滚(c)
        落闭账(body.设备键, body.端点键, "登记端点", 交错抢锁原因码, str(e))
        raise HTTPException(409, "登记与写影抢锁交错，整体失败闭（未落券、未落影）")
    except Exception:
        回滚(c)
        raise
    finally:
        c.close()
    return {
        "ok": True,
        "设备键": body.设备键,
        "端点键": body.端点键,
        "名册世代": 券行["名册世代"],
        "世代券": 券行["券状态"],
        "临登记票": 券行["临登记票"],
    }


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


# ---------------------------------------------------------------- 名册口


@api.get("/多端/名册")
def 名册(设备键: str | None = None):
    """名册口：设备键、端点列表（世代号+券状态灯）、影子行数、孤儿失败原因码、valid。

    valid 要求：端点与影子一一对应，且每行影子都有世代券（无券孤儿影不算有效）。
    """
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
        # 世代号与券状态灯：从端点世代券表 JOIN 读出（唯一真相，不在端点表存副本）
        孤儿端 = []
        for e in 端们:
            券行 = 券.查券(c, 键, e["端点键"])
            e["名册世代"] = 券行["名册世代"] if 券行 else None
            e["世代券"] = (券行["券状态"] if 券行 else "无券")
            e["临登记票"] = 券行["临登记票"] if 券行 else ""
            e["券落成时"] = 券行["落成时"] if 券行 else ""
            if not 券行:
                e["孤儿"] = True
                e["原因码"] = 券.无券原因码
                孤儿端.append({"端点键": e["端点键"], "原因码": 券.无券原因码,
                              "说明": "名册有端点但端点世代券表缺行"})
        ############ 影子统计 ############
        影数 = c.execute(
            "SELECT COUNT(*) n FROM 影子台 WHERE 设备键=?", (键,)
        ).fetchone()["n"]
        令数 = c.execute(
            "SELECT COUNT(*) n FROM 指令廊 WHERE 设备键=?", (键,)
        ).fetchone()["n"]
        影端数 = c.execute(
            "SELECT COUNT(DISTINCT 端点键) n FROM 影子台 WHERE 设备键=?", (键,)
        ).fetchone()["n"]
        孤儿影 = c.execute(
            "SELECT COUNT(*) n FROM 影子台 s WHERE s.设备键=? AND NOT EXISTS ("
            "SELECT 1 FROM 端点世代券表 q WHERE q.设备键=s.设备键 AND q.端点键=s.端点键)",
            (键,),
        ).fetchone()["n"]
        valid = (
            len(端们) > 0
            and len(端们) == 影数 == 影端数
            and 孤儿影 == 0
            and not 孤儿端
        )
        out.append(
            {
                "设备键": 键,
                "别名": d["别名"],
                "在线": d["在线"],
                "端点列表": 端们,
                "端点数": len(端们),
                "影子行数": 影数,
                "指令数": 令数,
                "孤儿影行数": 孤儿影,
                "孤儿端": 孤儿端,
                "valid": valid,
            }
        )
    c.close()
    return out


# ---------------------------------------------------------------- 写影


class 端影入(BaseModel):
    设备键: str
    端点键: str
    载荷: dict = Field(default_factory=dict)
    名册世代: int | None = None  # 可选：带世代号则必须与世代券一致（防陈旧写入）


def _拒绝(场景: str, 设备键: str, 端点键: str, e: 闸拒绝):
    """回滚后的拒绝出口：独立落闭账，再抛 HTTPException。"""
    落闭账(设备键, 端点键, 场景, e.原因码, e.说明)
    raise HTTPException(400, f"世代券校验失败闭（原因码 {e.原因码}）")


@api.post("/多端/上报")
def 端点上报(body: 端影入):
    """分立影子上报：按 (设备键,端点键) 落各自影子行；写影前先消化世代券，缺券整拒。"""
    c = 连接()
    try:
        开写事务(c)  # 核券与落影同一写事务，杜绝券被撤销/替换的窗口
    except 交错写闭 as e:
        c.close()
        落闭账(body.设备键, body.端点键, "端点上报", 交错抢锁原因码, str(e))
        raise HTTPException(409, "登记与写影抢锁交错，失败闭（未落影）")
    try:
        券单 = 准入(c, body.设备键, body.端点键, body.名册世代)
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
    except 闸拒绝 as e:
        回滚(c)
        c.close()
        _拒绝("端点上报", body.设备键, body.端点键, e)
    except Exception:
        回滚(c)
        c.close()
        raise
    c.close()
    return {
        "ok": True,
        "设备键": body.设备键,
        "端点键": body.端点键,
        "对齐态": 对齐,
        "上报版": 版,
        "名册世代": 券单["世代号"],
        "世代券": "有效",
    }


@api.post("/多端/期望")
def 端点期望(body: 端影入):
    c = 连接()
    try:
        开写事务(c)
    except 交错写闭 as e:
        c.close()
        落闭账(body.设备键, body.端点键, "端点期望", 交错抢锁原因码, str(e))
        raise HTTPException(409, "登记与写影抢锁交错，失败闭（未落影）")
    try:
        券单 = 准入(c, body.设备键, body.端点键, body.名册世代)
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
    except 闸拒绝 as e:
        回滚(c)
        c.close()
        _拒绝("端点期望", body.设备键, body.端点键, e)
    except Exception:
        回滚(c)
        c.close()
        raise
    c.close()
    return {
        "ok": True,
        "设备键": body.设备键,
        "端点键": body.端点键,
        "对齐态": 对齐,
        "期望版": 版,
        "名册世代": 券单["世代号"],
        "世代券": "有效",
    }


# ---------------------------------------------------------------- 下发


class 端令入(BaseModel):
    设备键: str
    端点键: str | None = None
    端点别名: str | None = None
    动作: str
    载荷: dict = Field(default_factory=dict)
    凭证指纹: str | None = None
    名册世代: int | None = None  # 可选：带世代号则必须与世代券一致


@api.post("/多端/下发")
def 端点下发(body: 端令入):
    """下发必须能定位端点：缺端点键/别名猜端点/未登记端点/无世代券一律失败闭并写原因码。"""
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

    try:
        开写事务(c)
    except 交错写闭 as e:
        c.close()
        落闭账(body.设备键, body.端点键, "端点下发", 交错抢锁原因码, str(e))
        raise HTTPException(409, "登记与下发抢锁交错，失败闭（未入廊）")
    try:
        券单 = 准入(c, body.设备键, body.端点键, body.名册世代)
        世代号 = 券单["世代号"]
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
            return {"令号": 令号, "状态": "拒令", "端点键": body.端点键,
                    "名册世代": 世代号, "说明": "凭证指纹与在册不符"}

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
            return {"令号": 令号, "状态": "在途", "端点键": body.端点键,
                    "名册世代": 世代号, "说明": "离线积压", "条号": 条号}

        c.execute(
            "INSERT INTO 指令廊(令号,设备键,端点键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明) "
            "VALUES(?,?,?,?,?,'送达',?,?,?,'在线直达')",
            (令号, body.设备键, body.端点键, body.动作,
             json.dumps(body.载荷, ensure_ascii=False), 指纹, ts, ts),
        )
        c.commit()
    except 闸拒绝 as e:
        回滚(c)
        c.close()
        _拒绝("端点下发", body.设备键, body.端点键, e)
    except Exception:
        回滚(c)
        c.close()
        raise
    c.close()
    return {"令号": 令号, "状态": "送达", "端点键": body.端点键,
            "名册世代": 世代号, "说明": "在线直达"}


# ---------------------------------------------------------------- 世代券读面 / 吊销


@api.get("/多端/世代券")
def 列世代券(设备键: str | None = None, 端点键: str | None = None):
    """核证读面：设备键、端点键、名册世代、临登记票有无、券状态、valid。"""
    c = 连接()
    sql = "SELECT * FROM 端点世代券表"
    条件, 参 = [], []
    if 设备键:
        条件.append("设备键=?")
        参.append(设备键)
    if 端点键:
        条件.append("端点键=?")
        参.append(端点键)
    if 条件:
        sql += " WHERE " + " AND ".join(条件)
    sql += " ORDER BY 设备键,端点键"
    rows = [dict(r) for r in c.execute(sql, tuple(参)).fetchall()]
    c.close()
    out = []
    for r in rows:
        有效 = r["券状态"] != "已撤销"
        out.append({
            "设备键": r["设备键"],
            "端点键": r["端点键"],
            "名册世代": r["名册世代"],
            "落成时": r["落成时"],
            "券状态": r["券状态"],
            "临登记票": r["临登记票"],
            "有临登记票": bool(r["临登记票"]),
            "撤销时": r["撤销时"],
            "valid": 有效,
        })
    return out


class 吊销入(BaseModel):
    设备键: str
    端点键: str


@api.post("/多端/世代券/吊销")
def 吊销世代券(body: 吊销入):
    """吊销接口（后置）：只改券状态、不删行，核证仍可暴露「已撤销」。"""
    c = 连接()
    try:
        开写事务(c)
        券行 = 券.撤销券(c, body.设备键, body.端点键)
        if not 券行:
            c.rollback()
            c.close()
            raise HTTPException(404, "端点无世代券，无可吊销对象")
        c.commit()
    except HTTPException:
        raise
    except Exception:
        回滚(c)
        c.close()
        raise
    c.close()
    return {"ok": True, "设备键": body.设备键, "端点键": body.端点键,
            "券状态": 券行["券状态"], "名册世代": 券行["名册世代"]}


# ---------------------------------------------------------------- 共享影子对照夹具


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
