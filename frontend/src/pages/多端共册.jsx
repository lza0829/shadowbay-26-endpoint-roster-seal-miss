import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

const 设备键 = "gw-bay-08";
const 端甲 = "ep-sensor";
const 端乙 = "ep-relay";

export default function 多端共册() {
  const [名册, 设名册] = useState([]);
  const [闭账, 设闭账] = useState([]);
  const [共享, 设共享] = useState([]);
  const [报, 设报] = useState(null);
  const [msg, setMsg] = useState("");

  const 刷 = async () => {
    const [m, c, s] = await Promise.all([
      get("/多端/名册"),
      get("/多端/闭台账"),
      get("/多端/共享影子"),
    ]);
    设名册(m);
    设闭账(c);
    设共享(s);
  };
  useEffect(() => {
    刷().catch((e) => setMsg(String(e)));
  }, []);

  const 并行上报 = async () => {
    const [甲, 乙] = await Promise.all([
      post("/多端/上报", { 设备键, 端点键: 端甲, 载荷: { temp: 26.5, hum: 60 } }),
      post("/多端/上报", { 设备键, 端点键: 端乙, 载荷: { relay: "on", mode: "edge" } }),
    ]);
    设报({ 甲, 乙 });
    setMsg("两端点并行上报完成：各落各行，互不覆盖");
    刷();
  };

  const 并行对照 = async () => {
    await Promise.all([
      post("/多端/共享影子/上报", { 设备键, 端点键: 端甲, 载荷: { temp: 26.5 } }),
      post("/多端/共享影子/上报", { 设备键, 端点键: 端乙, 载荷: { relay: "on" } }),
    ]);
    setMsg("共享影子对照：同设备键只剩一行，末次上报覆盖前者");
    刷();
  };

  const 失败闭 = async () => {
    try {
      await post("/多端/下发", { 设备键, 动作: "无主令" });
    } catch (e) {
      setMsg("缺端点下发已失败闭，原因码写入闭台账/名册口：" + String(e.message ?? e));
    }
    刷();
  };

  return (
    <div>
      <h2 className="题">多端共册 · 端点分立影子</h2>
      <p className="述">
        网关下挂两端点共用设备键前缀时，按（设备键+端点键）复合主键隔离：端点登记与影子台、指令廊同票；
        端点键进主键，不靠别名字符串猜端点。
      </p>

      <div className="行">
        <button
          className="主钮"
          onClick={() =>
            post("/演示/多端共册")
              .then((r) => {
                setMsg(`演练完成：分立影子行数=${r.分立影子行数}，共享影子行数=${r.共享影子对照.共享影子行数}`);
                return 刷();
              })
              .catch((e) => setMsg(String(e)))
          }
        >
          一键演练多端共册
        </button>
        <button className="铜钮" onClick={并行上报}>
          两端点并行上报
        </button>
        <button onClick={并行对照}>共享影子互踩对照</button>
        <button className="坏钮" onClick={失败闭}>
          缺端点下发（失败闭）
        </button>
        <button onClick={刷}>刷新</button>
      </div>
      {msg && <div className="讯">{msg}</div>}
      {报 && (
        <div className="卡片">
          <div className="卡题">并行上报回执（断言两行已齐影子）</div>
          <pre className="码块">{JSON.stringify(报, null, 2)}</pre>
        </div>
      )}

      <h3 className="小节">名册口（设备键 · 端点列表 · 影子行数 · valid）</h3>
      <table>
        <thead>
          <tr>
            <th>设备键</th>
            <th>别名</th>
            <th>端点列表</th>
            <th>端点数</th>
            <th>影子行数</th>
            <th>指令数</th>
            <th>valid</th>
          </tr>
        </thead>
        <tbody>
          {名册.map((r) => (
            <tr key={r.设备键}>
              <td>{r.设备键}</td>
              <td>{r.别名}</td>
              <td>
                <div className="端簇">
                  {r.端点列表.map((e) => (
                    <span className="端签" key={e.端点键}>
                      {e.端点键}
                      {e.端点别名 ? <em className="淡"> · {e.端点别名}</em> : null}
                    </span>
                  ))}
                </div>
              </td>
              <td>{r.端点数}</td>
              <td>{r.影子行数}</td>
              <td>{r.指令数}</td>
              <td className={r.valid ? "好" : "坏"}>{r.valid ? "valid" : "invalid"}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3 className="小节">设备级共享影子对照（同设备键一行 · 互踩）</h3>
      <table>
        <thead>
          <tr>
            <th>设备键</th>
            <th>末次端点键</th>
            <th>上报载荷</th>
            <th>上报版</th>
            <th>对齐</th>
          </tr>
        </thead>
        <tbody>
          {共享.map((r) => (
            <tr key={r.设备键}>
              <td>{r.设备键}</td>
              <td>
                <span className="端签">{r.末次端点键}</span>
              </td>
              <td className="淡">{r.上报载荷}</td>
              <td>{r.上报版}</td>
              <td className={r.对齐态 === "已齐" ? "好" : "坏"}>{r.对齐态}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3 className="小节">失败闭台账（原因码）</h3>
      <table>
        <thead>
          <tr>
            <th>号</th>
            <th>设备键</th>
            <th>端点键</th>
            <th>场景</th>
            <th>原因码</th>
            <th>详情</th>
            <th>记时</th>
          </tr>
        </thead>
        <tbody>
          {闭账.map((r) => (
            <tr key={r.号}>
              <td className="淡">{r.号}</td>
              <td>{r.设备键}</td>
              <td>{r.端点键 || <span className="坏">（空）</span>}</td>
              <td>{r.场景}</td>
              <td>
                <span className="因码">{r.原因码}</span>
              </td>
              <td className="淡">{r.详情}</td>
              <td className="淡">{r.记时}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
