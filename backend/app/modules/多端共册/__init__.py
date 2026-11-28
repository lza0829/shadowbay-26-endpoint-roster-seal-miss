

网关下挂多个端点共用设备键前缀时，按 **端点分立影子** 隔离：

- 端点表 `端点表` 复合主键 `(设备键, 端点键)`；影子台 `影子台` 同复合主键，每端点各一行，跨端点并发写互不覆盖。
- 指令廊 `指令廊`、补投条 `补投条` 均带端点键，下发必选端点，按 `(设备键,端点键)` 精确定位。
- 失败闭：缺端点键 / 未登记端点 / 别名模糊匹配一律拒绝，原因码写入 `闭台账`
  （`ENDPOINT_MISSING` / `ENDPOINT_NOT_REGISTERED` / `ENDPOINT_ALIAS_FUZZY` / `ENDPOINT_KEY_MISSING`）。
- 名册口 `GET /多端/名册` 返回设备键、端点列表、影子行数、valid。
- 对照夹具 `共享影子`：设备级共享影子同设备键只一行，多端点上报互踩，与分立方案分夹具对照。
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

