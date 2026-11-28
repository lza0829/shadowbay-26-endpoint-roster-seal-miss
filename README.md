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
- 端点登记与影子台、指令廊同票：登记端点即建独立影子行；下发必选端点，按 `(设备键,端点键)` 精确定位。
- 失败闭原因码：`ENDPOINT_MISSING`（缺端点键下发）、`ENDPOINT_NOT_REGISTERED`（未登记端点）、`ENDPOINT_ALIAS_FUZZY`（别名模糊匹配）、`ENDPOINT_KEY_MISSING`（缺端点键登记）。
- 名册口 `GET /多端/名册`：返回设备键、端点列表、影子行数、指令数、`valid`；`GET /对影验` 按端点维度输出。
- 整票演示 `POST /演示/多端共册`；自动化 `backend/.venv/bin/python -I tests/test_多端共册.py`（49 项断言）。
