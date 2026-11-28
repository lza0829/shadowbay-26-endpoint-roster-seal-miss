import React, { useEffect, useState } from "react";
import { get as 取 } from "../api.js";

export default function 页端点封印() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const reload = () => {
    取("/核证/端点封印").then(setRows).catch((e) => setErr(String(e.message || e)));
  };
  useEffect(() => { reload(); }, []);
  const 券们 = rows?.券 || [];
  const 孤儿端 = rows?.孤儿端 || [];
  return (
    <div>
      <h1 className="题">端点封印核证</h1>
      <p className="述">
        核证以端点世代券表为唯一真相：回设备键、端点键、名册世代、临登记票有无、券状态、valid。
        缺行即无券（孤儿端），禁止落影入廊。
      </p>
      <button className="次" onClick={reload}>刷新</button>

      {rows && (
        <>
          <h3 className="小节">
            世代券（有效 {rows.有效券数} · 已撤销 {rows.已撤销券数} · 真相={rows.真相}）
          </h3>
          <table>
            <thead>
              <tr>
                <th>设备键</th>
                <th>端点键</th>
                <th>名册世代</th>
                <th>临登记票</th>
                <th>落成时</th>
                <th>券状态</th>
              </tr>
            </thead>
            <tbody>
              {券们.map((q) => (
                <tr key={`${q.设备键}/${q.端点键}`}>
                  <td>{q.设备键}</td>
                  <td><span className="端签">{q.端点键}</span></td>
                  <td>世 {q.名册世代}</td>
                  <td className="淡">{q.临登记票 ? q.临登记票 : "（无）"}</td>
                  <td className="淡">{q.落成时}</td>
                  <td className={q.券状态 === "已撤销" ? "坏" : "好"}>
                    {q.券状态 === "已撤销" ? "○ 已撤销" : "● 有效"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3 className="小节">孤儿端（名册有行 · 世代券缺行 = 无券整拒）</h3>
          {孤儿端.length ? (
            <table>
              <thead>
                <tr>
                  <th>设备键</th>
                  <th>端点键</th>
                  <th>原因码</th>
                </tr>
              </thead>
              <tbody>
                {孤儿端.map((o) => (
                  <tr key={`${o.设备键}/${o.端点键}`}>
                    <td>{o.设备键}</td>
                    <td><span className="端签">{o.端点键}</span></td>
                    <td><span className="因码">{o.原因码}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="淡">无孤儿端。</p>
          )}
        </>
      )}

      {err && <pre className="码">{err}</pre>}
      <pre className="码">{rows ? JSON.stringify(rows, null, 2) : "（空）"}</pre>
    </div>
  );
}
