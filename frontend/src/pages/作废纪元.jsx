import React, { useEffect, useState } from "react";
import { get } from "../api.js";

export default function 页作废纪元() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [raw, setRaw] = useState(false);
  const reload = () => {
    setErr("");
    get("/作废纪元核证")
      .then(setRows)
      .catch((e) => setErr(String(e.message || e)));
  };
  useEffect(() => {
    reload();
  }, []);

  return (
    <div>
      <h1 className="题">作废纪元核证</h1>
      <p className="述">
        只读核证：令号 / 作废纪元 / 工单有无 / valid。纪元戳只落「作废纪元戳表」
        （纪元戳表臂），不写廊字段，二者绝不双写。删戳不会回收纪元号，故删戳后纪元仍单调可查。
      </p>
      <div className="行">
        <button className="次" onClick={reload}>刷新</button>
        <label className="淡 小注">
          <input type="checkbox" checked={raw} onChange={(e) => setRaw(e.target.checked)} /> 原始 JSON
        </label>
        {rows && (
          <span className="讯">
            戳数 {rows.证明?.length ?? 0} · 纪元单调 {String(rows.纪元单调)} · valid{" "}
            {String(rows.valid)}
          </span>
        )}
      </div>
      {err && <pre className="码">{err}</pre>}
      {raw ? (
        <pre className="码">{rows ? JSON.stringify(rows, null, 2) : "（空）"}</pre>
      ) : (
        <table>
          <thead>
            <tr>
              <th>令号</th>
              <th>作废纪元</th>
              <th>工单</th>
              <th>有无工单</th>
              <th>valid</th>
            </tr>
          </thead>
          <tbody>
            {(rows?.证明 || []).map((r) => (
              <tr key={r.令号}>
                <td className="mono">{r.令号}</td>
                <td className="mono 坏">{r.作废纪元 ? `E${r.作废纪元}` : "—"}</td>
                <td className="淡 mono">{r.工单 || "—"}</td>
                <td>{r.有无工单 ? <span className="警">有</span> : <span className="淡">无</span>}</td>
                <td>
                  <span className={"徽章 " + (r.valid ? "徽好" : "徽坏")}>
                    {r.valid ? "valid" : "invalid"}
                  </span>
                </td>
              </tr>
            ))}
            {(!rows?.证明 || rows.证明.length === 0) && (
              <tr>
                <td colSpan={5} className="淡">尚无作废纪元戳。先在「超时作废」页演练作废。</td>
              </tr>
            )}
          </tbody>
        </table>
      )}
    </div>
  );
}
