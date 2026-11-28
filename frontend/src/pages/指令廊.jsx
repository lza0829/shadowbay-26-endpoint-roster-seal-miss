import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 指令廊() {
  const [rows, setRows] = useState([]);
  const [last, setLast] = useState(null);
  const [msg, setMsg] = useState("");
  const [form, setForm] = useState({ 设备键: "gw-bay-08", 端点键: "ep-sensor", 动作: "读传感" });
  const 刷 = () => get("/指令廊").then(setRows);
  useEffect(() => {
    刷();
  }, []);

  const 下发 = async (body) => {
    try {
      const x = await post("/多端/下发", body);
      setLast(x);
      setMsg(`已定位端点 ${x.端点键} · ${x.状态} · 名册世代 ${x.名册世代 ?? "—"}`);
    } catch (e) {
      setMsg("失败闭：" + String(e.message ?? e));
    }
    刷();
  };

  return (
    <div>
      <h2 className="题">指令廊</h2>
      <p className="述">下发必选端点键：按（设备键+端点键）定位，缺端点键/别名模糊匹配/未登记一律失败闭并写原因码。</p>
      <div className="行">
        <button
          className="主钮"
          onClick={() =>
            post("/演示/下发").then((x) => {
              setLast(x);
              刷();
            })
          }
        >
          推演示令
        </button>
        <button onClick={刷}>刷新</button>
        {last && (
          <span className="讯">
            最近 {last.令号} · {last.状态} · {last.端点键} · 世{last.名册世代 ?? "—"}
          </span>
        )}
      </div>

      <div className="卡片">
        <div className="卡题">端点定位下发（端点键必填）</div>
        <div className="行">
          <input
            placeholder="设备键"
            value={form.设备键}
            onChange={(e) => setForm({ ...form, 设备键: e.target.value })}
          />
          <input
            placeholder="端点键（必选）"
            value={form.端点键}
            onChange={(e) => setForm({ ...form, 端点键: e.target.value })}
          />
          <input
            placeholder="动作"
            value={form.动作}
            onChange={(e) => setForm({ ...form, 动作: e.target.value })}
          />
          <button
            className="主钮"
            onClick={() =>
              下发({ 设备键: form.设备键, 端点键: form.端点键, 动作: form.动作, 载荷: {} })
            }
          >
            选定端点下发
          </button>
          <button
            onClick={() => 下发({ 设备键: form.设备键, 动作: form.动作 })}
            title="不带端点键，验证失败闭与原因码"
          >
            缺端点下发（应失败闭）
          </button>
        </div>
        {msg && <div className="讯">{msg}</div>}
      </div>

      <table>
        <thead>
          <tr>
            <th>令号</th>
            <th>设备</th>
            <th>端点键</th>
            <th>动作</th>
            <th>状态</th>
            <th>指纹</th>
            <th>说明</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.令号}>
              <td>{r.令号}</td>
              <td>{r.设备键}</td>
              <td>
                <span className="端签">{r.端点键}</span>
              </td>
              <td>{r.动作}</td>
              <td className={r.状态 === "拒令" ? "坏" : r.状态 === "送达" ? "好" : "淡"}>{r.状态}</td>
              <td className="淡">{r.凭证指纹}</td>
              <td className="淡">{r.说明}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
