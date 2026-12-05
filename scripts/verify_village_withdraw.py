#!/usr/bin/env python3
"""村组撤回办理 —— 场景验收脚本（仅用标准库）。

完整复现任务描述中的验收剧本：
  1. 种子情境：解除令 2026-12-05 15:00 生效；东村 14:00 旧签照片迟到（待核实）；
     林守东是东村旧令原送达外勤，苏明达持有东村解除告知任务；西村解除前未送达。
  2. 并发提交两位外勤的跟进请求（补证 / 告知）。
  3. 重新打开各自关联的宣传待办，核对谁持有哪条可办理待办、谁能补原送达凭条。
  4. 苏明达越权补凭条必须被拒；林守东补原凭条成功且不替换原签据。
  5. 西村解除后首次送出旧令必须被时间闸门驳回，不生成历史签收。
  6. 西村办理撤回回单且重复回传幂等；东村已送达不能出未送达回单。
  7. 两条链路分别可追查；执行席按最后有效交接给出仍需联系村组。
  8. 通用 /api/{module}/{id}/actions（含 values）同样遵守规则。

用法：
    /workspace/backend/.venv/bin/python /workspace/scripts/verify_village_withdraw.py
脚本会自行启动一个使用临时 SQLite 的 uvicorn，结束后清理进程与临时库。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

BACKEND_DIR = Path("/workspace/backend")
VENV_PY = BACKEND_DIR / ".venv" / "bin" / "python"
PORT = int(os.environ.get("VW_VERIFY_PORT", "18091"))
BASE = f"http://127.0.0.1:{PORT}"

failures: list[str] = []
checks = 0


def check(cond: bool, label: str, detail: object = "") -> None:
    global checks
    checks += 1
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" —— {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(f"{label} :: {detail}")


def call(method: str, path: str, body: dict | None = None, timeout: int = 15) -> dict:
    url = quote(f"{BASE}{path}", safe=":/?&=%@+")
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"ok": False, "http_status": exc.code, "message": raw[:300]}


def wait_health(proc: subprocess.Popen, timeout: int = 60) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            print("server exited early, rc=", proc.returncode)
            return False
        try:
            data = call("GET", "/api/health", timeout=3)
            if data.get("ok"):
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def main() -> int:
    db_fd, db_path = tempfile.mkstemp(prefix="vw_accept_", suffix=".sqlite3", dir="/tmp")
    os.close(db_fd)
    os.unlink(db_path)
    env = dict(os.environ)
    env["WORKBENCH_DB"] = db_path
    py = str(VENV_PY if VENV_PY.exists() else sys.executable)
    proc = subprocess.Popen(
        [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(BACKEND_DIR), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    log_lines: list[str] = []
    log_lock = threading.Lock()

    def pump_log() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            with log_lock:
                log_lines.append(line.rstrip())

    threading.Thread(target=pump_log, daemon=True).start()
    try:
        if not wait_health(proc):
            print("\n".join(log_lines[-40:]))
            print("FATAL: backend did not become healthy")
            return 2
        print(f"server ready at {BASE}, db={db_path}\n")

        # ---------------------------------------------------------- 0. 种子
        health = call("GET", "/api/health")
        check(health.get("modules") == 19, "健康检查登记 19 个模块（含 village_withdraw）", health)

        sit = call("GET", "/api/village_withdraw/situation")
        check(sit.get("ok") is True, "情境看板可读取")
        release = sit["release"]
        check(release["解除令号"] == "解除令-2026-1205-01", "解除令号正确", release.get("解除令号"))
        check(release["解除生效时间"] == "2026-12-05 15:00", "解除生效时间=15:00（村组可见）", release.get("解除生效时间"))

        cases = {c["签收村组"]: c for c in sit["cases"]}
        dong = cases["东村"]
        xi = cases["西村"]
        dsig = dong.get("历史签收") or {}
        check(dsig.get("旧令号") == "禁火令-2026-1205", "东村旧签保存旧令号", dsig.get("旧令号"))
        check(dsig.get("送达时刻") == "2026-12-05 14:00", "东村旧签送达时刻=14:00", dsig.get("送达时刻"))
        check(dsig.get("签收村组") == "东村", "东村旧签保存签收村组", dsig.get("签收村组"))
        check(dsig.get("核实状态") == "待核实", "迟到照片旧签初始为待核实", dsig.get("核实状态"))
        check(not xi.get("历史签收"), "西村解除前无历史签收", xi.get("历史签收"))

        workers = {(w["village"], w["worker"]): w for w in sit["workers"]}
        lin = workers.get(("东村", "林守东"))
        su = workers.get(("东村", "苏明达"))
        check(bool(lin and lin["todo_kind"] == "补证" and lin["todo_code"] == "XCTD-20261205-DC-BZ"),
              "林守东持有东村补证待办", lin)
        check(bool(lin and lin["actionable"] and lin["can_supplement_original_receipt"]),
              "林守东可办理补证且能补原送达凭条", lin)
        check(bool(su and su["todo_kind"] == "告知" and su["todo_code"] == "XCTD-20261205-DC-GZ"),
              "苏明达持有东村告知待办", su)
        check(bool(su and su["actionable"] and not su["can_supplement_original_receipt"]),
              "苏明达可办理告知但不能补原村组送达凭条", su)

        desk0 = call("GET", "/api/village_withdraw/desk")
        check(desk0["仍需联系村组"] == ["东村", "西村"], "剧本起点执行席仍需联系东村、西村", desk0["仍需联系村组"])

        # --------------------------------------- 1. 并发提交两位外勤跟进请求
        req_bz = {"village": "东村", "kind": "补证", "worker": "林守东",
                  "note": "14时旧签照片迟到无法立即核实，申请核对旧令到达并补原凭条", "time": "2026-12-05 17:05"}
        req_gz = {"village": "东村", "kind": "告知", "worker": "苏明达",
                  "note": "已领到东村解除传达任务，申请办理解除告知并交新回执", "time": "2026-12-05 17:06"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(call, "POST", "/api/village_withdraw/follow-ups", req_bz)
            f2 = pool.submit(call, "POST", "/api/village_withdraw/follow-ups", req_gz)
            r_bz, r_gz = f1.result(), f2.result()
        check(r_bz.get("ok") and r_bz.get("kind") == "补证" and r_bz.get("worker") == "林守东",
              "并发请求①：林守东补证跟进受理", r_bz)
        check(r_gz.get("ok") and r_gz.get("kind") == "告知" and r_gz.get("worker") == "苏明达",
              "并发请求②：苏明达告知跟进受理", r_gz)
        check(r_bz.get("todo_code") == "XCTD-20261205-DC-BZ"
              and r_gz.get("todo_code") == "XCTD-20261205-DC-GZ"
              and r_bz["todo_code"] != r_gz["todo_code"],
              "两条线落到各自独立待办", (r_bz.get("todo_code"), r_gz.get("todo_code")))

        # 批量重复提交应幂等，不产生第二套待办/跟进
        batch = call("POST", "/api/village_withdraw/follow-ups",
                     {"requests": [req_bz, req_gz]})
        check(batch.get("ok") and all(r.get("idempotent") for r in batch.get("results", [])),
              "重复批量提交幂等（不重复建单）", batch)

        # --------------------------------------------- 2. 重新打开宣传待办
        with ThreadPoolExecutor(max_workers=2) as pool:
            t1 = pool.submit(call, "POST", "/api/village_withdraw/todos/XCTD-20261205-DC-BZ/reopen", {})
            t2 = pool.submit(call, "POST", "/api/village_withdraw/todos/XCTD-20261205-DC-GZ/reopen", {})
            ro_bz, ro_gz = t1.result(), t2.result()
        check(ro_bz.get("ok") and ro_bz["todo"]["办理状态"] == "待办理"
              and ro_bz["todo"]["可办理"] is True and ro_bz["reopen_count"] >= 1,
              "重新打开林守东关联的补证宣传待办", ro_bz)
        check(ro_gz.get("ok") and ro_gz["todo"]["办理状态"] == "待办理"
              and ro_gz["todo"]["可办理"] is True and ro_gz["reopen_count"] >= 1,
              "重新打开苏明达关联的告知宣传待办", ro_gz)

        sit2 = call("GET", "/api/village_withdraw/situation")
        w2 = {(w["village"], w["worker"]): w for w in sit2["workers"]}
        bz_holders = [w["worker"] for w in sit2["workers"] if w["village"] == "东村" and w["todo_kind"] == "补证" and w["actionable"]]
        gz_holders = [w["worker"] for w in sit2["workers"] if w["village"] == "东村" and w["todo_kind"] == "告知" and w["actionable"]]
        check(bz_holders == ["林守东"], "核对：东村可办理补证待办持有人唯一为林守东", bz_holders)
        check(gz_holders == ["苏明达"], "核对：东村可办理告知待办持有人唯一为苏明达", gz_holders)

        # ----------------------------- 3. 谁能补原村组送达凭条（越权必须拒）
        wrong = call("POST", "/api/village_withdraw/todos/XCTD-20261205-DC-BZ/complete",
                     {"values": {"worker": "苏明达", "凭条编号": "XH-SUMINGDA-NEW", "time": "2026-12-05 17:15"}})
        check(wrong.get("ok") is False and wrong.get("reason") == "WRONG_HOLDER",
              "苏明达不能补东村原村组送达凭条", wrong)
        check("林守东" in wrong.get("message", "") and "不能代替原签据" in wrong.get("message", ""),
              "驳回说明点明原送达外勤且新文书不能替代原签据", wrong.get("message"))
        sit3 = call("GET", "/api/village_withdraw/situation")
        dong3 = next(c for c in sit3["cases"] if c["签收村组"] == "东村")
        check(dong3["历史签收"]["核实状态"] == "待核实"
              and dong3["历史签收"].get("补证凭条编号") is None
              and not dong3.get("notices"),
              "越权办理后原签据未被新文书覆盖", dong3.get("历史签收"))

        ok_bz = call("POST", "/api/village_withdraw/todos/XCTD-20261205-DC-BZ/complete",
                     {"values": {"worker": "林守东", "凭条编号": "YSPT-DONG-1400-01",
                                 "凭条照片": "YSPT-DONG-1400-PHOTO.jpg", "time": "2026-12-05 17:20"}})
        check(ok_bz.get("ok") and ok_bz.get("signature", {}).get("核实状态") == "已补证确认"
              and ok_bz["signature"].get("补证凭条编号") == "YSPT-DONG-1400-01",
              "林守东补交原村组送达凭条，14时旧签确认有效", ok_bz)
        check(ok_bz["signature"]["送达时刻"] == "2026-12-05 14:00"
              and ok_bz["signature"]["旧令号"] == "禁火令-2026-1205"
              and ok_bz["signature"]["签收村组"] == "东村",
              "补证后旧令号/送达时刻/签收村组原样保存", ok_bz["signature"])
        bz_again = call("POST", "/api/village_withdraw/todos/XCTD-20261205-DC-BZ/complete",
                         {"values": {"worker": "林守东"}})
        check(bz_again.get("ok") and bz_again.get("idempotent"), "补证完成重复提交幂等", bz_again)

        # --------------------------------------- 4. 西村解除后首次送旧令被拒
        xc_attempt = call("POST", "/api/village_withdraw/returns", {
            "village": "西村", "return_type": "旧签",
            "sign_time": "2026-12-05 16:00", "signer": "西村村委会值班人",
            "worker": "韩登山", "voucher_no": "XC-LATE-ATTEMPT-01", "time": "2026-12-05 17:30"})
        check(xc_attempt.get("ok") is False and xc_attempt.get("reason") == "AFTER_RELEASE",
              "西村解除后16时首次送出旧令被时间闸门驳回", xc_attempt)
        check("15:00" in xc_attempt.get("message", ""), "驳回信息包含解除生效时间", xc_attempt.get("message"))
        sit4 = call("GET", "/api/village_withdraw/situation")
        xi4 = next(c for c in sit4["cases"] if c["签收村组"] == "西村")
        check(xi4["signatures"] == [] and not xi4.get("历史签收"),
              "驳回后西村不存在任何有效历史签收", xi4.get("signatures"))
        check(len(xi4.get("rejected_attempts", [])) == 1 and xi4.get("abnormal") is True,
              "驳回尝试留痕且标记异常", xi4.get("rejected_attempts"))
        xc_attempt2 = call("POST", "/api/village_withdraw/returns", {
            "village": "西村", "sign_time": "2026-12-05 16:30", "worker": "韩登山", "time": "2026-12-05 17:31"})
        check(xc_attempt2.get("ok") is False and xc_attempt2.get("reason") == "AFTER_RELEASE",
              "重复违规首签仍被时间闸门驳回", xc_attempt2)
        sit4b = call("GET", "/api/village_withdraw/situation")
        xi4b = next(c for c in sit4b["cases"] if c["签收村组"] == "西村")
        check(len(xi4b.get("rejected_attempts", [])) == 2 and xi4b["signatures"] == [],
              "多次驳回只增审计尝试，始终不产生签收", (len(xi4b.get("rejected_attempts", [])), xi4b["signatures"]))

        # --------------------------------------- 5. 西村撤回回单与幂等
        rc = call("POST", "/api/village_withdraw/receipts",
                  {"village": "西村", "worker": "韩登山", "copies": 1, "time": "2026-12-05 17:40"})
        check(rc.get("ok") and rc.get("receipt", {}).get("撤回单号", "").startswith("CHE-20261205-XC"),
              "西村办理有效撤回回单", rc.get("receipt"))
        rc_no = rc["receipt"]["撤回单号"]
        check(rc["receipt"].get("解除生效时间") == "2026-12-05 15:00"
              and rc["receipt"].get("对应旧令号") == "禁火令-2026-1205"
              and rc["receipt"].get("签收村组") == "西村",
              "回单关联解除令生效时间与旧令号/村组", rc["receipt"])
        check(bool(rc.get("todo") or any(t["待办类型"] == "告知" and t["村组"] == "西村"
                                        for t in call("GET", "/api/village_withdraw/situation")["todos"])),
              "撤回回单驱动宣传行动开立西村告知待办", rc)
        rc2 = call("POST", "/api/village_withdraw/receipts",
                   {"village": "西村", "worker": "韩登山", "time": "2026-12-05 17:41"})
        check(rc2.get("ok") and rc2.get("idempotent") and rc2["receipt"]["撤回单号"] == rc_no,
              "西村重复办理回单只保留一份有效撤回回单", rc2)
        ret_rc = call("POST", "/api/village_withdraw/returns",
                      {"village": "西村", "return_type": "撤回回单", "worker": "韩登山"})
        check(ret_rc.get("ok") and ret_rc.get("idempotent") and ret_rc["receipt"]["撤回单号"] == rc_no,
              "西村撤回回单重复回传幂等", ret_rc)
        rc_dong = call("POST", "/api/village_withdraw/receipts", {"village": "东村", "worker": "林守东"})
        check(rc_dong.get("ok") is False and rc_dong.get("reason") == "ALREADY_DELIVERED",
              "东村已送达，不能出具未送达撤回回单（已送到/待收回分清）", rc_dong)
        dong_return = call("POST", "/api/village_withdraw/returns",
                           {"village": "东村", "sign_time": "2026-12-05 14:00", "worker": "林守东",
                            "voucher_no": "PHOTO-DONG-OLD-1400"})
        check(dong_return.get("ok") and dong_return.get("idempotent"),
              "东村同一版本旧签重复回传只保留一次历史签收", dong_return)
        sit5 = call("GET", "/api/village_withdraw/situation")
        dong5 = next(c for c in sit5["cases"] if c["签收村组"] == "东村")
        xi5 = next(c for c in sit5["cases"] if c["签收村组"] == "西村")
        check(len(dong5["signatures"]) == 1, "东村历史签收始终只有一条", len(dong5["signatures"]))
        check(len(xi5["receipts"]) == 1, "西村有效撤回回单始终只有一份", len(xi5["receipts"]))

        # ----------------------------- 6. 东村解除告知完成 + 执行席中间态
        desk_mid = call("GET", "/api/village_withdraw/desk")
        check(desk_mid["仍需联系村组"] == ["东村", "西村"],
              "告知未完成前执行席仍追踪东村、西村", desk_mid["仍需联系村组"])
        gz_dong = call("POST", "/api/village_withdraw/todos/XCTD-20261205-DC-GZ/complete",
                       {"values": {"worker": "苏明达", "新回执编号": "XH-DC-JF-1500-01",
                                    "送达时刻": "2026-12-05 17:50", "time": "2026-12-05 17:50"}})
        check(gz_dong.get("ok") and gz_dong.get("notice", {}).get("新回执编号") == "XH-DC-JF-1500-01",
              "苏明达完成东村解除告知并登记新回执", gz_dong)
        check(gz_dong["notice"].get("解除生效时间") == "2026-12-05 15:00",
              "告知记录保存解除生效时间（村组可见）", gz_dong.get("notice"))
        sit6 = call("GET", "/api/village_withdraw/situation")
        dong6 = next(c for c in sit6["cases"] if c["签收村组"] == "东村")
        check(dong6["告知状态"] == "已告知" and dong6["历史签收"]["核实状态"] == "已补证确认",
              "东村补证线与告知线各自闭环且原签据仍在", (dong6["告知状态"], dong6["历史签收"]["核实状态"]))
        desk_after_dong = call("GET", "/api/village_withdraw/desk")
        check(desk_after_dong["仍需联系村组"] == ["西村"],
              "东村告知完成后执行席据最后有效交接只剩西村待联系", desk_after_dong["仍需联系村组"])
        # 西村告知待办持有人越权测试
        xc_todo = next(t for t in call("GET", "/api/village_withdraw/situation")["todos"]
                       if t["村组"] == "西村" and t["待办类型"] == "告知")
        wrong_xc = call("POST", f"/api/village_withdraw/todos/{xc_todo['待办编号']}/complete",
                        {"values": {"worker": "苏明达"}})
        check(wrong_xc.get("ok") is False and wrong_xc.get("reason") == "WRONG_HOLDER",
              "苏明达不能办理西村告知（持有人为韩登山）", wrong_xc)
        gz_xc = call("POST", f"/api/village_withdraw/todos/{xc_todo['待办编号']}/complete",
                     {"values": {"worker": "韩登山", "新回执编号": "XH-XC-JF-1500-01",
                                 "送达时刻": "2026-12-05 18:00"}})
        check(gz_xc.get("ok"), "韩登山完成西村解除告知", gz_xc)
        desk_end = call("GET", "/api/village_withdraw/desk")
        check(desk_end["仍需联系村组"] == [], "全部告知完成后执行席仍需联系清单为空", desk_end["仍需联系村组"])
        for v in desk_end["villages"]:
            check(v["最后有效交接"] is not None and v["最后有效交接"].get("valid") is True,
                  f"{v['村组']}最后一次有效交接可追查", v["最后有效交接"])

        # --------------------------------------- 7. 两条链路分别可追查
        tr_bz = call("GET", "/api/village_withdraw/traces?chain=补证")
        tr_gz = call("GET", "/api/village_withdraw/traces?chain=告知")
        bz_actions = " | ".join(e["action"] for e in tr_bz["events"])
        gz_actions = " | ".join(e["action"] for e in tr_gz["events"])
        check(any("提交补证跟进" in e["action"] for e in tr_bz["events"])
              and any("补交原村组送达凭条" in e["action"] for e in tr_bz["events"])
              and all(e["chain"] == "补证" for e in tr_bz["events"]),
              "补证链独立包含提交/补凭条事件且无串链", bz_actions)
        check(any("提交" in e["action"] and "告知跟进" in e["action"] for e in tr_gz["events"])
              and any("完成解除告知" in e["action"] for e in tr_gz["events"])
              and all(e["chain"] == "告知" for e in tr_gz["events"]),
              "告知链独立包含提交/完成事件且无串链", gz_actions)
        check(not any(e["chain"] == "告知" for e in tr_bz["events"])
              and not any(e["chain"] == "补证" for e in tr_gz["events"]),
              "补证与告知两条追查链互不混杂")
        tr_dong_lin = call("GET", "/api/village_withdraw/traces?village=东村&worker=林守东")
        check(len(tr_dong_lin["events"]) >= 3 and all("林守东" in e["actor"] for e in tr_dong_lin["events"]),
              "按东村+林守东过滤事件流可追查", tr_dong_lin.get("total"))

        # ----------------------------- 8. 通用资源接口 / 动作 values 契约
        created = call("POST", "/api/village_withdraw",
                       {"values": {"签收村组": "南村", "旧令号": "禁火令-2026-1205",
                                   "解除令号": "解除令-2026-1205-01", "旧令版本": "v1"}})
        check(created.get("ok") and created.get("entry", {}).get("id") is not None,
              "通用登记接口可新建村组撤回案件", created)
        nan_id = created["entry"]["id"]
        act_ok = call("POST", f"/api/village_withdraw/{nan_id}/actions",
                      {"action": "首次签收旧令",
                       "values": {"送达时刻": "2026-12-05 14:30", "worker": "王南村", "signer": "南村支书"}})
        check(act_ok.get("ok") is True and len(act_ok.get("entry", {}).get("signatures", [])) == 1
              and act_ok["entry"]["signatures"][0]["送达时刻"] == "2026-12-05 14:30",
              "通用动作接口携带 values 可办理解除前首签", act_ok.get("message"))
        created2 = call("POST", "/api/village_withdraw",
                        {"values": {"签收村组": "北村", "旧令号": "禁火令-2026-1205",
                                    "解除令号": "解除令-2026-1205-01"}})
        bei_id = created2["entry"]["id"]
        act_bad = call("POST", f"/api/village_withdraw/{bei_id}/actions",
                       {"action": "首次签收旧令",
                        "values": {"送达时刻": "2026-12-05 16:30", "worker": "赵北村"}})
        check(act_bad.get("ok") is False and "15:00" in act_bad.get("message", ""),
              "通用动作接口同样拦截解除后首次签收", act_bad)
        todo_get = call("GET", "/api/village_withdraw/10")
        check(todo_get.get("待办编号") == "XCTD-20261205-DC-BZ", "通用详情接口可读取宣传待办行", todo_get.get("待办编号"))
        fb = call("GET", "/api/fireban_issue?size=200")
        pc = call("GET", "/api/propaganda_camp?size=200")
        check(fb.get("total", 0) >= 4 and any(r["令号"] == "禁火令-2026-1205" for r in fb["items"]),
              "禁火令模块含场景旧令", fb.get("total"))
        check(pc.get("total", 0) >= 4 and any(r["活动主题"] == "禁火令解除·东村西村撤回传达" for r in pc["items"]),
              "宣传行动模块含关联活动#4", pc.get("total"))
        ov = call("GET", "/api/overview")
        check(any(m["name"] == "village_withdraw" for m in ov["modules"]), "运营概览收录新模块",
              [m["name"] for m in ov["modules"]])

        # 模块 key 别名走同一领域服务与同一份数据
        alias_list = call("GET", "/api/village_recall?size=200")
        check(alias_list.get("total", 0) >= 5
              and any(r.get("签收村组") == "东村" for r in alias_list.get("items", [])),
              "别名 /api/village_recall 可读取同一村组撤回数据", alias_list.get("total"))
        alias_action = call("POST", "/api/withdraw_receipt/3/actions",
                           {"action": "办理撤回回单", "values": {"worker": "韩登山"}})
        check(alias_action.get("ok") is True and alias_action.get("message", "").find("CHE-20261205-XC") >= 0,
              "别名模块的通用动作分派到同一撤回服务且回单幂等", alias_action.get("message"))
        dup_create = call("POST", "/api/village_withdraw",
                          {"values": {"签收村组": "东村", "旧令号": "禁火令-2026-1205",
                                      "解除令号": "解除令-2026-1205-01"}})
        check(dup_create.get("ok") and dup_create.get("entry", {}).get("id") == 2,
              "同村组同版本重复登记收敛到既有案件（id=2）", dup_create.get("entry", {}).get("id"))

        print(f"\n{'='*64}\n验收检查 {checks} 项，失败 {len(failures)} 项。")
        if failures:
            print("失败项：")
            for f in failures:
                print(" -", f)
            print("\n--- server log tail ---")
            print("\n".join(log_lines[-30:]))
            return 1
        print("全部场景断言通过 ✅")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        try:
            os.unlink(db_path)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
