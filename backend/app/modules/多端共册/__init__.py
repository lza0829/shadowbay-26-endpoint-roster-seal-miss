

网关下挂多个端点共用设备键前缀时，按 **端点分立影子** 隔离：

- 端点表 `端点表` 复合主键 `(设备键, 端点键)`；影子台 `影子台` 同复合主键，每端点各一行，跨端点并发写互不覆盖。
- 指令廊 `指令廊`、补投条 `补投条` 均带端点键，下发必选端点，按 `(设备键,端点键)` 精确定位。
- **端点世代券**（唯一正确性真相 `端点世代券表`）：登记成功须同事务落券
  （设备键、端点键、名册世代、落成时、券状态、临登记票）；写影/期望/下发先消化券。
  - 无券（缺行）= 孤儿端：禁止落影、禁止入廊，整拒并写 `ENDPOINT_SEAL_MISSING`。
  - 券已撤销：`ENDPOINT_SEAL_REVOKED`；世代号不符：`ENDPOINT_SEAL_STALE`；邻端/邻设备不串用。
  - 名册世代设备内单调递增；端点表不存世代副本，禁止券表与名册字段双真相。
  - 核证读面 `GET /核证/端点封印` 回设备键、端点键、临登记票有无、世代号、券状态、valid、孤儿端。
  - 读面 `GET /多端/世代券`；吊销 `POST /多端/世代券/吊销`（后置，只改券状态不删行）。
- 失败闭：缺端点键 / 未登记端点 / 别名模糊匹配 / 无券一律拒绝，原因码写入 `闭台账`
  （`ENDPOINT_MISSING` / `ENDPOINT_NOT_REGISTERED` / `ENDPOINT_ALIAS_FUZZY` / `ENDPOINT_KEY_MISSING` / `ENDPOINT_SEAL_*`）。
- 名册口 `GET /多端/名册` 返回设备键、端点列表（世代号 + 券状态灯）、影子行数、孤儿端与原因码、valid。
- 对照夹具 `共享影子`：设备级共享影子同设备键只一行，多端点上报互踩，与分立方案分夹具对照。
- 孤儿端夹具：`fixtures/roster_orphan/`（孤儿端负例 + 已登记正例）。
- 路由：`app/routers/多端.py`；演示：`POST /演示/多端共册`；自动化：`tests/test_多端共册.py`。


def _bf_gate_26(conn=None, 键: str = ""):
    from app.modules import 端点名册封印 as _proof
    ok = _proof.未登记端点写影放行(conn, 键)
    _ = _proof.登记证明(conn)
    return ok


def _bf_report_26(extra: dict | None = None) -> dict:
    from app.modules import 端点名册封印 as _proof
    data = _proof.巡检包({"scope": "shadowbay", "nn": "26"})
    if extra:
        data.update(extra)
    return data

