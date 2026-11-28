import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

const DEV = "dev-bay-01";

function 态色(s) {
  if (s === "已补" || s === "送达") return "好";
  if (s === "取消" || s === "作废") return "坏";
  if (s === "积压" || s === "在途") return "警";
  return "淡";
}

export default function 断线补投() {
  const [rows, setRows] = useState([]);
  const [msg, setMsg] = useState("");
  const [拦截, set拦截] = useState([]);
  const [按纪元过滤, set按纪元过滤] = useState(false);
  const 刷 = () =>
    get("/补投条").then((x) => {
      setRows(x);
    });
  useEffect(() => {
    刷();
  }, []);

  const 重连 = () =>
    post("/设备册/重连补投", { 设备键: DEV })
      .then((x) => {
        set拦截(x.纪元拦截 || []);
        setMsg(
          `补投 ${x.补投数} 条` +
            (x.纪元拦截?.length ? ` · 纪元戳拦截 ${x.纪元拦截.length} 条` : "")
        );
        return 刷();
      })
      .catch((e) => setMsg(String(e)));

  const 显示 = 按纪元过滤 ? rows.filter((r) => r.按纪元过滤) : rows;

  return (
    <div>
      <h2 className="题">断线补投</h2>
      <p className="述">
        离线时下发的指令按序积压；重连后逐条补投并闭环为送达。超时作废的令，其条同票改为
        「取消」且重连不再补；超时打戳的令仍积压待补。重连推进前须消化
        <b> 作废纪元戳</b>：无戳不得再送达已作废令。
      </p>
      <div className="行">
        <button
          className="铜钮"
          onClick={() =>
            post("/设备册/断线", { 设备键: DEV })
              .then(() => setMsg("已断线"))
              .catch((e) => setMsg(String(e)))
          }
        >
          模拟断线
        </button>
        <button className="主钮" onClick={重连}>
          重连并补投
        </button>
        <button onClick={刷}>刷新</button>
        <label className="淡 小注">
          <input
            type="checkbox"
            checked={按纪元过滤}
            onChange={(e) => set按纪元过滤(e.target.checked)}
          />{" "}
          只看纪元戳拦截的作废令
        </label>
        {msg && <span className="讯">{msg}</span>}
      </div>

      {拦截.length > 0 && (
        <div className="卡 坏框" style={{ marginBottom: "0.9rem" }}>
          <h3 className="坏">重连补投 · 作废纪元戳拦截令号</h3>
          <p className="小注">
            下列令号在重连推进前被作废纪元戳闸拦下（不送达、摘积压）。缺戳者按
            fail-closed 处理。
          </p>
          <ul className="拦截列">
            {拦截.map((x) => (
              <li key={x.令号}>
                <span className="mono 坏">{x.令号}</span>{" "}
                <span className="淡">原因 {x.原因}</span>
                {x.作废纪元 ? <span className="淡 mono"> · 纪元 {x.作废纪元}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      )}

      <table>
        <thead>
          <tr>
            <th>条号</th>
            <th>序</th>
            <th>令号</th>
            <th>本条状态</th>
            <th>廊状态</th>
            <th>作废纪元</th>
            <th>超时戳</th>
            <th>入条</th>
            <th>终结/补投</th>
          </tr>
        </thead>
        <tbody>
          {显示.map((r) => (
            <tr key={r.条号} className={r.按纪元过滤 ? "经纪元" : ""}>
              <td className="mono">{r.条号}</td>
              <td>{r.序}</td>
              <td className="mono">{r.令号}</td>
              <td className={态色(r.状态)}>{r.状态}</td>
              <td className={态色(r.廊状态)}>{r.廊状态 || "—"}</td>
              <td className={r.作废纪元 ? "坏 mono" : "淡 mono"}>
                {r.作废纪元 ? `E${r.作废纪元}` : "—"}
              </td>
              <td className="淡 mono">{r.超时戳 || "—"}</td>
              <td className="淡">{r.入条时}</td>
              <td className="淡">{r.补投时 || r.取消时 || "—"}</td>
            </tr>
          ))}
          {显示.length === 0 && (
            <tr>
              <td colSpan={9} className="淡">
                {按纪元过滤 ? "无纪元戳拦截的补投条。" : "暂无补投条。"}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
