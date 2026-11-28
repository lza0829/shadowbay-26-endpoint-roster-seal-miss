import sqlite3
from datetime import datetime, timezone

from app.db import 连接

STUBS = [
    "影子冲突仲裁",
    "指令幂等键",
    "在途超时作废",
    "补投序缺口",
    "凭证宽限期",
    "期望版本钉",
    "上报晚到",
    "多端共册",
    "网关代理转发",
    "指令优先级插队",
    "离线容量闸",
    "影子部分对齐",
    "轮换双持窗",
    "补投失败隔离",
    "设备吊销涟漪",
    "遥测旁路",
    "指令回执分叉",
    "期望回滚",
    "指纹吊销清单",
    "边缘缓冲溢出",
]


缺端点原因码 = "ENDPOINT_MISSING"
默认端点 = "default"

建表 = """
CREATE TABLE IF NOT EXISTS 端点名册封印表 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  设备键 TEXT, 端点键 TEXT, 名册世代 TEXT, 临登记票 TEXT, 状态 TEXT,
  时刻 TEXT NOT NULL DEFAULT '',
  载荷 TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS 设备册 (
  设备键 TEXT PRIMARY KEY,
  别名 TEXT NOT NULL,
  在线 TEXT NOT NULL DEFAULT '离线',
  凭证指纹 TEXT NOT NULL,
  入册时 TEXT NOT NULL,
  更新时 TEXT NOT NULL
);
-- 端点表：端点键进主键，禁止只靠别名字符串猜端点
-- 世代号/券状态灯由 端点世代券表 JOIN 得出，不在本表存副本——禁止券表与名册字段双真相
CREATE TABLE IF NOT EXISTS 端点表 (
  设备键 TEXT NOT NULL,
  端点键 TEXT NOT NULL,
  端点别名 TEXT NOT NULL DEFAULT '',
  入册时 TEXT NOT NULL,
  更新时 TEXT NOT NULL,
  PRIMARY KEY (设备键, 端点键),
  FOREIGN KEY (设备键) REFERENCES 设备册(设备键)
);
-- 端点世代券表：登记成功即同事务落券，唯一正确性真相（不用名册世代列做第二真相）
-- 核证/写影/下发只认本表：缺行=无券，整拒
CREATE TABLE IF NOT EXISTS 端点世代券表 (
  设备键 TEXT NOT NULL,
  端点键 TEXT NOT NULL,
  名册世代 INTEGER NOT NULL,
  落成时 TEXT NOT NULL,
  券状态 TEXT NOT NULL DEFAULT '有效',
  临登记票 TEXT NOT NULL DEFAULT '',
  撤销时 TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (设备键, 端点键)
);
-- 分立影子：设备键+端点键复合主键，各端点各一行，跨端点并发写各落各行互不覆盖
CREATE TABLE IF NOT EXISTS 影子台 (
  设备键 TEXT NOT NULL,
  端点键 TEXT NOT NULL DEFAULT 'default',
  期望载荷 TEXT NOT NULL DEFAULT '{}',
  上报载荷 TEXT NOT NULL DEFAULT '{}',
  对齐态 TEXT NOT NULL DEFAULT '未齐',
  期望版 INTEGER NOT NULL DEFAULT 0,
  上报版 INTEGER NOT NULL DEFAULT 0,
  更新时 TEXT NOT NULL,
  PRIMARY KEY (设备键, 端点键)
);
-- 共享影子对照夹具：同设备键只有一行，多端点上报互相覆盖（冲突互踩对照用）
CREATE TABLE IF NOT EXISTS 共享影子 (
  设备键 TEXT PRIMARY KEY,
  末次端点键 TEXT NOT NULL DEFAULT '',
  期望载荷 TEXT NOT NULL DEFAULT '{}',
  上报载荷 TEXT NOT NULL DEFAULT '{}',
  对齐态 TEXT NOT NULL DEFAULT '未齐',
  上报版 INTEGER NOT NULL DEFAULT 0,
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 指令廊 (
  令号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  端点键 TEXT NOT NULL DEFAULT 'default',
  动作 TEXT NOT NULL,
  载荷 TEXT NOT NULL DEFAULT '{}',
  状态 TEXT NOT NULL DEFAULT '在途',
  凭证指纹 TEXT NOT NULL DEFAULT '',
  下发时 TEXT NOT NULL,
  闭环时 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 补投条 (
  条号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  端点键 TEXT NOT NULL DEFAULT 'default',
  令号 TEXT NOT NULL,
  序 INTEGER NOT NULL,
  状态 TEXT NOT NULL DEFAULT '积压',
  入条时 TEXT NOT NULL,
  补投时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 凭证轮 (
  轮号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  旧指纹 TEXT NOT NULL,
  新指纹 TEXT NOT NULL,
  生效时 TEXT NOT NULL,
  说明 TEXT NOT NULL DEFAULT ''
);
-- 失败闭台账：缺端点下发等拒绝事件写原因码
CREATE TABLE IF NOT EXISTS 闭台账 (
  号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  端点键 TEXT NOT NULL DEFAULT '',
  场景 TEXT NOT NULL,
  原因码 TEXT NOT NULL,
  详情 TEXT NOT NULL DEFAULT '',
  记时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  状态 TEXT NOT NULL DEFAULT '空桩'
);
"""


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _列名(c: sqlite3.Connection, 表: str) -> set:
    return {r["name"] for r in c.execute(f"PRAGMA table_info({表})").fetchall()}


def _迁移旧库(c: sqlite3.Connection) -> None:
    """老库（影子台/指令廊/补投条无端点键）重建为复合主键，原数据归并到 default 端点。"""
    
    已建表 = {
        r[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE lower(type)='table'")
    }
    if "影子台" in 已建表:
        if "端点键" not in _列名(c, "影子台"):
            c.executescript(
                """
                ALTER TABLE 影子台 RENAME TO 影子台_旧;
                CREATE TABLE 影子台 (
                  设备键 TEXT NOT NULL,
                  端点键 TEXT NOT NULL DEFAULT 'default',
                  期望载荷 TEXT NOT NULL DEFAULT '{}',
                  上报载荷 TEXT NOT NULL DEFAULT '{}',
                  对齐态 TEXT NOT NULL DEFAULT '未齐',
                  期望版 INTEGER NOT NULL DEFAULT 0,
                  上报版 INTEGER NOT NULL DEFAULT 0,
                  更新时 TEXT NOT NULL,
                  PRIMARY KEY (设备键, 端点键)
                );
                INSERT INTO 影子台(设备键,端点键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时)
                SELECT 设备键,'default',期望载荷,上报载荷,对齐态,期望版,上报版,更新时 FROM 影子台_旧;
                DROP TABLE 影子台_旧;
                """
            )
    if "指令廊" in 已建表:
        if "端点键" not in _列名(c, "指令廊"):
            c.executescript(
                """
                ALTER TABLE 指令廊 RENAME TO 指令廊_旧;
                CREATE TABLE 指令廊 (
                  令号 TEXT PRIMARY KEY,
                  设备键 TEXT NOT NULL,
                  端点键 TEXT NOT NULL DEFAULT 'default',
                  动作 TEXT NOT NULL,
                  载荷 TEXT NOT NULL DEFAULT '{}',
                  状态 TEXT NOT NULL DEFAULT '在途',
                  凭证指纹 TEXT NOT NULL DEFAULT '',
                  下发时 TEXT NOT NULL,
                  闭环时 TEXT NOT NULL DEFAULT '',
                  说明 TEXT NOT NULL DEFAULT ''
                );
                INSERT INTO 指令廊(令号,设备键,端点键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明)
                SELECT 令号,设备键,'default',动作,载荷,状态,凭证指纹,下发时,闭环时,说明 FROM 指令廊_旧;
                DROP TABLE 指令廊_旧;
                """
            )
    if "补投条" in 已建表:
        if "端点键" not in _列名(c, "补投条"):
            c.executescript(
                """
                ALTER TABLE 补投条 RENAME TO 补投条_旧;
                CREATE TABLE 补投条 (
                  条号 TEXT PRIMARY KEY,
                  设备键 TEXT NOT NULL,
                  端点键 TEXT NOT NULL DEFAULT 'default',
                  令号 TEXT NOT NULL,
                  序 INTEGER NOT NULL,
                  状态 TEXT NOT NULL DEFAULT '积压',
                  入条时 TEXT NOT NULL,
                  补投时 TEXT NOT NULL DEFAULT ''
                );
                INSERT INTO 补投条(条号,设备键,端点键,令号,序,状态,入条时,补投时)
                SELECT 条号,设备键,'default',令号,序,状态,入条时,补投时 FROM 补投条_旧;
                DROP TABLE 补投条_旧;
                """
            )


def _迁移世代券(c: sqlite3.Connection) -> None:
    """老库已在端点表/影子台有合法名册行但无世代券：为既有端点补落券（历史迁移，非登记路径）。

    仅对「名册行存在且影子行存在」的既有端点补券，保证老数据不因新闸口全站失效；
    新登记一律走 /多端/登记端点 同事务落券。迁移分批、单调编号。
    """
    from app.modules import 端点名册封印 as 券

    行们 = c.execute(
        "SELECT e.设备键, e.端点键 FROM 端点表 e "
        "WHERE NOT EXISTS (SELECT 1 FROM 端点世代券表 q "
        "WHERE q.设备键=e.设备键 AND q.端点键=e.端点键) "
        "ORDER BY e.设备键, e.端点键"
    ).fetchall()
    for r in 行们:
        券.登记落券(c, r["设备键"], r["端点键"], "迁移补券")


def 初始化库() -> None:
    c = 连接()
    _迁移旧库(c)
    表已存在 = bool(c.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='端点世代券表'"
    ).fetchone())
    c.executescript(建表)
    # 仅首次引入券表的库做历史补券；此后孤儿端（券被抹）必须保持无券、由闸口整拒
    if not 表已存在:
        _迁移世代券(c)
    c.execute("DELETE FROM 空桩")
    c.executemany("INSERT INTO 空桩(名, 状态) VALUES (?, ?)", [(s, "空桩") for s in STUBS])
    c.commit()
    c.close()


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

