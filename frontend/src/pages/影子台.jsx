import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 影子台() {
  const [rows, setRows] = useState([]);
  const 刷 = () => get("/影子台").then(setRows);
  useEffect(() => {
    刷();
  }, []);
  return (
    <div>
      <h2 className="题">影子台</h2>
      <p className="述">复合主键（设备键+端点键）：每个端点各一行影子，跨端点上报互不覆盖；期望与上报全等才算已齐。</p>
      <div className="行">
        <button className="主钮" onClick={() => post("/演示/期望").then(刷)}>
          写入期望
        </button>
        <button className="铜钮" onClick={() => post("/演示/上报").then(刷)}>
          回声上报
        </button>
        <button onClick={刷}>刷新</button>
      </div>
      <table>
        <thead>
          <tr>
            <th>设备</th>
            <th>端点键</th>
            <th>对齐</th>
            <th>期望版</th>
            <th>上报版</th>
            <th>期望</th>
            <th>上报</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.设备键}/${r.端点键}`}>
              <td>
                {r.别名 || r.设备键}
                <div className="淡">{r.设备键}</div>
              </td>
              <td>
                <span className="端签">{r.端点键}</span>
              </td>
              <td className={r.对齐态 === "已齐" ? "好" : "坏"}>{r.对齐态}</td>
              <td>{r.期望版}</td>
              <td>{r.上报版}</td>
              <td className="淡">{r.期望载荷}</td>
              <td className="淡">{r.上报载荷}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
