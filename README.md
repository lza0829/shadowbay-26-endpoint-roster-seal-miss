# 影湾 Shadowbay

系统与底层 · IoT 开发底座。

- 前端 http://127.0.0.1:7100
- 接口 http://127.0.0.1:12100

```powershell
docker compose up -d --build
```

本机开发：

```powershell
# 后端
cd backend
pip install -r requirements.txt
$env:预置目录 = (Resolve-Path ..\fixtures)
uvicorn app.main:app --reload --port 12100

# 前端
cd frontend
npm install
npm run dev
```

## 多端共册（08）

网关下挂多个端点共用设备键前缀时，采用 **端点分立影子**：端点键进复合主键，不靠别名字符串猜端点。

- 表：`端点表`、`影子台`、`指令廊`、`补投条` 均以 `(设备键, 端点键)` 为隔离键；另设 `闭台账` 记失败闭原因码、`共享影子` 作设备级共享影子互踩对照夹具。
- **端点世代券** `端点世代券表` 是唯一正确性真相：登记成功须同事务落券（设备键、端点键、名册世代、落成时、券状态、临登记票）。写影 / 期望 / 下发先消化券，缺券孤儿端禁止落影、禁止入廊，整拒写 `ENDPOINT_SEAL_MISSING`；券撤销 `ENDPOINT_SEAL_REVOKED`、世代不符 `ENDPOINT_SEAL_STALE`、邻设备/邻端点不串用。名册世代设备内单调递增；端点表不存世代副本，禁止双真相。
- 端点登记与影子台、指令廊同票：登记端点即建独立影子行并落券；下发必选端点，按 `(设备键,端点键)` 精确定位，回执带回名册世代号。
- 失败闭原因码：`ENDPOINT_MISSING`（缺端点键下发）、`ENDPOINT_NOT_REGISTERED`（未登记端点）、`ENDPOINT_ALIAS_FUZZY`（别名模糊匹配）、`ENDPOINT_KEY_MISSING`（缺端点键登记）、`ENDPOINT_SEAL_MISSING`（无券孤儿端）、`ENDPOINT_SEAL_REVOKED`（券已撤销）、`ENDPOINT_SEAL_STALE`（世代不符）、`ENDPOINT_SEAL_LOCK`（登记与写影抢锁交错）。
- 名册口 `GET /多端/名册`：返回设备键、端点列表（名册世代 + 券状态灯）、影子行数、孤儿端与原因码、`valid`；`GET /对影验` 按端点维度输出。
- 读面：`GET /多端/世代券`、`GET /核证/端点封印`；吊销 `POST /多端/世代券/吊销`（只改券状态不删行，核证仍暴露）。
- 整票演示 `POST /演示/多端共册`；孤儿端夹具 `fixtures/roster_orphan/`；自动化 `backend/.venv/bin/python -I tests/test_多端共册.py`（99 项断言）。
