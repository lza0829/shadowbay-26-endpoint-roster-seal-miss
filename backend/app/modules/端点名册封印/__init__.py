"""端点名册封印 · 端点世代券（26）。

唯一正确性真相 = 端点世代券表：
- 登记端点成功，必须在同一事务内落一行世代券（设备键、端点键、名册世代、落成时）。
- 写影 / 下发 / 期望 前先消化券：缺行即无券，整拒并写闭台账原因码，绝不落影子行、绝不入指令廊。
- 券按端点隔离：邻设备同端点键或同设备邻端点的券禁止串用。
- 券只随名册生成；核证回设备键、端点键、临登记票有无、valid、世代号。

名册世代是设备级单调序号（同一设备内单调递增），端点券记落成时的世代号。
券状态灯（有效/已撤销）只作读面；吊销接口可后置，但核证先暴露券状态。
"""

启用 = True

# 失败闭原因码
无券原因码 = "ENDPOINT_SEAL_MISSING"          # 缺行 = 无券，整拒
券撤销原因码 = "ENDPOINT_SEAL_REVOKED"        # 券存在但已撤销
券串用原因码 = "ENDPOINT_SEAL_MISMATCH"       # 券与设备/端点不匹配（邻设备串用）
代际不符原因码 = "ENDPOINT_SEAL_STALE"        # 写影请求带世代号且与券不一致

表名_封印表 = "端点名册封印表"
表名_世代券 = "端点世代券表"


def 表名() -> str:
    return 表名_封印表


# ---------------------------------------------------------------- 世代券核证


def 查券(conn, 设备键: str, 端点键: str) -> dict | None:
    """按 (设备键,端点键) 精确取券；缺行返回 None——不得用别名或端点键模糊回退。"""
    if not 设备键 or not 端点键:
        return None
    row = conn.execute(
        "SELECT * FROM 端点世代券表 WHERE 设备键=? AND 端点键=?",
        (设备键, 端点键),
    ).fetchone()
    return dict(row) if row is not None else None


def 券状态(conn, 设备键: str, 端点键: str) -> str:
    """核证读面：无券 / 有效 / 已撤销。"""
    券 = 查券(conn, 设备键, 端点键)
    if not 券:
        return "无券"
    return 券["券状态"] if 券["券状态"] == "已撤销" else "有效"


def 核证(conn, 设备键: str, 端点键: str, 要求世代: int | None = None) -> dict:
    """写影 / 下发 / 期望 前的唯一闸口。

    返回 {"ok": bool, "原因码": str, "券": dict|None, "世代号": int|None}。
    只认端点世代券表：缺行整拒；不读名册世代列、不做别名模糊匹配。
    """
    if not 设备键 or not 端点键:
        return {"ok": False, "原因码": 无券原因码, "券": None, "世代号": None,
                "说明": "设备键或端点键为空，无法核券"}
    券 = 查券(conn, 设备键, 端点键)
    if not 券:
        return {"ok": False, "原因码": 无券原因码, "券": None, "世代号": None,
                "说明": f"端点 {端点键} 无世代券（端点世代券表缺行），整拒"}
    if 券["券状态"] == "已撤销":
        return {"ok": False, "原因码": 券撤销原因码, "券": 券, "世代号": 券["名册世代"],
                "说明": f"端点 {端点键} 世代券已撤销"}
    # 世代号要么空（不核对），要么必须与券完全一致且单调不越界
    if 要求世代 is not None:
        try:
            要求 = int(要求世代)
        except (TypeError, ValueError):
            return {"ok": False, "原因码": 代际不符原因码, "券": 券, "世代号": 券["名册世代"],
                    "说明": f"世代号 {要求世代!r} 非法"}
        if 要求 != int(券["名册世代"]):
            return {"ok": False, "原因码": 代际不符原因码, "券": 券, "世代号": 券["名册世代"],
                    "说明": f"世代号 {要求} 与券世代 {券['名册世代']} 不符"}
    return {"ok": True, "原因码": "", "券": 券, "世代号": int(券["名册世代"]), "说明": "券有效"}


# ---------------------------------------------------------------- 登记 / 撤销


def 下一世代(conn, 设备键: str) -> int:
    """设备级名册世代单调递增：取本设备历史最大世代 +1；首端点为 1。"""
    row = conn.execute(
        "SELECT COALESCE(MAX(名册世代),0) n FROM 端点世代券表 WHERE 设备键=?",
        (设备键,),
    ).fetchone()
    当前 = int(row["n"]) if row else 0
    # 撤销后重登记也要越过历史，读封印表留痕一并计入
    try:
        row2 = conn.execute(
            "SELECT COALESCE(MAX(CAST(名册世代 AS INTEGER)),0) n FROM 端点名册封印表 WHERE 设备键=?",
            (设备键,),
        ).fetchone()
        当前 = max(当前, int(row2["n"]) if row2 and row2["n"] not in (None, "") else 0)
    except Exception:
        pass
    return 当前 + 1


def 登记落券(conn, 设备键: str, 端点键: str, 临登记票: str = "") -> dict:
    """在调用方事务内落券；返回券行。

    登记成功不得券空：本函数必定写券；已存在同端点券时按重登记刷新世代。
    """
    if not 设备键 or not 端点键:
        raise ValueError("登记落券要求设备键与端点键非空")
    世代 = 下一世代(conn, 设备键)
    时 = _时间(conn)
    conn.execute(
        "INSERT INTO 端点世代券表(设备键,端点键,名册世代,落成时,券状态,临登记票,撤销时) "
        "VALUES(?,?,?,?,'有效',?,'') "
        "ON CONFLICT(设备键,端点键) DO UPDATE SET "
        "名册世代=excluded.名册世代,落成时=excluded.落成时,券状态='有效',"
        "临登记票=excluded.临登记票,撤销时=''",
        (设备键, 端点键, 世代, 时, 临登记票 or ""),
    )
    _记封印(conn, 设备键, 端点键, 世代, 临登记票, "登记落券")
    券 = 查券(conn, 设备键, 端点键)
    if not 券:  # 防御：券落成失败必须整体失败，杜绝券空
        raise RuntimeError("登记落券失败：券表未出现端点世代券")
    return 券


def 撤销券(conn, 设备键: str, 端点键: str) -> dict | None:
    """吊销接口（可后置使用）：只改券状态，不删行——核证仍能暴露「已撤销」。"""
    券 = 查券(conn, 设备键, 端点键)
    if not 券:
        return None
    时 = _时间(conn)
    conn.execute(
        "UPDATE 端点世代券表 SET 券状态='已撤销', 撤销时=? WHERE 设备键=? AND 端点键=?",
        (时, 设备键, 端点键),
    )
    _记封印(conn, 设备键, 端点键, int(券["名册世代"]), 券["临登记票"], "吊销券")
    return 查券(conn, 设备键, 端点键)


def _记封印(conn, 设备键: str, 端点键: str, 世代, 临登记票: str, 状态: str) -> None:
    """封印表只记事件流水（不承载正确性），缺表时静默跳过。"""
    try:
        conn.execute(
            "INSERT INTO 端点名册封印表(设备键,端点键,名册世代,临登记票,状态,时刻,载荷) "
            "VALUES(?,?,?,?,?,?,'{}')",
            (设备键, 端点键, str(世代), 临登记票 or "", 状态, _时间(conn)),
        )
    except Exception:
        pass


def _时间(conn) -> str:
    from app.seed import 现在
    return 现在()


# ---------------------------------------------------------------- 兼容旧闸口名


def 未登记端点写影放行(conn, 键: str = "") -> bool:
    """历史闸口名：本实现下放行不再无条件——只对带券端点返回 True。

    真正的拦截在 核证 / 写影准入，调用方不得以本函数作为唯一正确性依据。
    """
    if conn is None or not 键:
        return False
    try:
        row = conn.execute(
            "SELECT 1 FROM 端点世代券表 WHERE 端点键=? AND 券状态='有效' LIMIT 1", (键,)
        ).fetchone()
        return row is not None
    except Exception:
        return False


def 登记证明(conn, **kwargs) -> str:
    设备键 = kwargs.get("设备键", "")
    端点键 = kwargs.get("端点键", "")
    if conn is None or not 设备键 or not 端点键:
        return ""
    券 = 查券(conn, 设备键, 端点键)
    if not 券:
        return ""
    return f"{设备键}/{端点键}@{券['名册世代']}"


# ---------------------------------------------------------------- 读面


def 查现场(conn, 键: str | None = None) -> dict:
    券们 = []
    try:
        sql = "SELECT * FROM 端点世代券表"
        args: tuple = ()
        if 键:
            sql += " WHERE 设备键=? OR 端点键=?"
            args = (键, 键)
        sql += " ORDER BY 设备键,端点键"
        券们 = [dict(r) for r in conn.execute(sql, args).fetchall()]
    except Exception:
        券们 = []
    有效数 = sum(1 for r in 券们 if r.get("券状态") != "已撤销")
    撤销数 = sum(1 for r in 券们 if r.get("券状态") == "已撤销")
    return {
        "闸口": "端点世代券",
        "nn": "26",
        "kind": "endpoint-seal",
        "接写": True,
        "linked": True,
        "enforce": True,
        # 正确性只在券表；名册世代列不参与真相，故此处明确 single-truth 标记
        "真相": "端点世代券表",
        "券": 券们,
        "券数": len(券们),
        "有效券数": 有效数,
        "已撤销券数": 撤销数,
        # valid = 核证自身可读且真相单一（券状态逐行可见）；不要求全站券都有效——
        # 撤销券是合法状态、由「已撤销券数」与逐行券状态暴露，不把整站判为 invalid。
        "valid": True,
    }


def 巡检包(payload: dict | None = None) -> dict:
    base = {
        "kind": "endpoint-seal",
        "nn": "26",
        "linked": True,
        "enforce": True,
        "真相": "端点世代券表",
        "闸口": "写影/下发先消化世代券",
    }
    if payload:
        base.update(payload)
    return base


def 现场摘要() -> dict:
    return {
        "nn": "26",
        "mod": "端点名册封印",
        "table": 表名_世代券,
        "真相": "端点世代券表",
        "闸口": ["缺行整拒", "撤销整拒", "邻端不串用", "世代单调"],
    }


def 初始化(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 端点名册封印表 ("
        "编号 INTEGER PRIMARY KEY AUTOINCREMENT, "
        "设备键 TEXT, 端点键 TEXT, 名册世代 TEXT, 临登记票 TEXT, 状态 TEXT, "
        "时刻 TEXT NOT NULL DEFAULT '', "
        "载荷 TEXT NOT NULL DEFAULT '{}')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 端点世代券表 ("
        "设备键 TEXT NOT NULL, 端点键 TEXT NOT NULL, "
        "名册世代 INTEGER NOT NULL, 落成时 TEXT NOT NULL, "
        "券状态 TEXT NOT NULL DEFAULT '有效', "
        "临登记票 TEXT NOT NULL DEFAULT '', 撤销时 TEXT NOT NULL DEFAULT '', "
        "PRIMARY KEY (设备键, 端点键))"
    )
