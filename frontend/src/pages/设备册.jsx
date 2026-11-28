import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 设备册() {
  const [rows, setRows] = useState([]);
  const 刷 = () => get("/设备册").then(setRows);
  useEffect(() => {
    刷();
  }, []);
  return (
    <div>
      <h2 className="题">设备册</h2>
      <p className="述">入册后才有影子台与指令廊；网关可下挂多个端点，端点键进主键、禁止别名模糊匹配。端点树并排显示名册世代号与世代券状态灯，无券孤儿端禁止落影/下发。</p>
      <div className="行">
        <button className="主钮" onClick={() => post("/演示/入册").then(刷)}>
          登记演示设备
        </button>
        <button className="铜钮" onClick={() => post("/演示/多端共册").then(刷)}>
          多端共册演练
        </button>
        <button onClick={刷}>刷新</button>
      </div>
      <table>
        <thead>
          <tr>
            <th>设备键</th>
            <th>别名</th>
            <th>端点（键 · 别名 · 世代号 / 券灯）</th>
            <th>影子行数</th>
            <th>无券端点数</th>
            <th>在线</th>
            <th>凭证指纹</th>
            <th>更新时</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.设备键}>
              <td>{r.设备键}</td>
              <td>{r.别名}</td>
              <td>
                {r.端点?.length ? (
                  <div className="端簇">
                    {r.端点.map((e) => (
                      <span className="端签" key={e.端点键} title="端点键进主键，不靠别名猜；世代号与券状态来自端点世代券表">
                        {e.端点键}
                        {e.端点别名 ? <em className="淡"> · {e.端点别名}</em> : null}
                        <em className="淡"> · 世{e.名册世代 ?? "—"}</em>
                        <em className={e.世代券 === "有效" ? "好" : "坏"}>
                          {" "}· {e.世代券 === "有效" ? "●券有效" : e.世代券 === "已撤销" ? "○券已撤销" : "✕无券"}
                        </em>
                      </span>
                    ))}
                  </div>
                ) : (
                  <span className="淡">无端点</span>
                )}
              </td>
              <td>{r.影子行数 ?? 0}</td>
              <td className={r.无券端点数 ? "坏" : "淡"}>{r.无券端点数 ?? 0}</td>
              <td className={r.在线 === "在线" ? "好" : "淡"}>{r.在线}</td>
              <td className="淡">{r.凭证指纹}</td>
              <td className="淡">{r.更新时}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
