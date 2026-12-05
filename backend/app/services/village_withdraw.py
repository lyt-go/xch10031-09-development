"""村组撤回办理领域服务。

禁火令解除后，对解除令对应的旧令文书按村组办理撤回：

* 解除生效前已经实际送达并签收的旧令，保存「旧令号 / 送达时刻 / 签收村组」，
  形成不可被后送新文书替代的历史签收；线下照片迟到只影响「核实状态」，
  不改变送达时刻的效力。
* 解除生效之后，仍未送达的旧令不得被首次签为有效送达（时间闸门）。
* 同一村组 + 同一旧令版本的重复回传幂等：只能出现一份有效撤回回单或一次历史签收。
* 「核对旧令到达的补证」与「解除告知」是两条分别可追查的链路，各自有独立待办与事件流。
* 撤回回单驱动宣传行动办理村组后续传达；禁火令执行席按每个村组最后一次有效交接
  追查仍需联系的村组。

存储沿用通用仓库：本模块的 JSON 记录是一组带 ``record_type`` 的领域行
（``release_order`` / ``withdraw_case`` / ``propaganda_todo``），
案件行内嵌套 signatures / receipts / followups / notices / handovers / traces。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 链路种类（同时作为追查过滤维度）
CHAIN_SIGN = "签收"
CHAIN_WITHDRAW = "撤回"
CHAIN_BUZHENG = "补证"
CHAIN_GAOZHI = "告知"
CHAIN_HANDOVER = "交接"
CHAIN_SYSTEM = "系统"

KIND_BUZHENG = "补证"
KIND_GAOZHI = "告知"

TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
)

VILLAGE_CODES = {"东村": "DC", "西村": "XC", "南村": "NC", "北村": "BC"}


def village_code(village: str, case_id: int | str | None = None) -> str:
    """村组稳定短码，用于生成回单号/待办编号。"""
    code = VILLAGE_CODES.get(str(village or "").strip())
    if code:
        return code
    return f"V{case_id}" if case_id is not None else "V0"


def parse_time(value: Any, anchor: datetime | None = None) -> datetime | None:
    """宽松解析业务时间；纯 ``HH:MM`` 借助 anchor（通常是解除生效时间）补日期。"""
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip().replace("／", "/")
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        clock = datetime.strptime(text, "%H:%M")
    except ValueError as exc:
        raise ValueError(f"时间格式无法识别：{value}") from exc
    if anchor is not None:
        return anchor.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
    return clock.replace(year=1900, month=1, day=1)


def time_text(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d %H:%M") if dt else ""


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def normalize_kind(value: Any) -> str:
    text = str(value or "")
    if "补证" in text or "补凭" in text or "核对旧令" in text or text.lower() == "supplement":
        return KIND_BUZHENG
    if "告知" in text or "解除" in text or "通知" in text or "回执" in text or text.lower() == "notice":
        return KIND_GAOZHI
    return text.strip()


class VillageWithdrawService(BaseModuleService):
    MODULE = "village_withdraw"
    ENTITY = "村组撤回办理单"
    LIST_FIELDS = [
        "记录类型", "撤回单号", "解除令号", "解除生效时间", "对应旧令号",
        "旧令版本", "签收村组", "文书状态", "送达时刻", "签收人", "送达外勤",
        "签据状态", "撤回状态", "补证状态", "告知状态", "负责联络员",
        "关联宣传活动", "最后有效交接", "备注说明",
    ]
    REQUIRED_FIELDS = ["签收村组", "旧令号", "解除令号"]
    STATUS_ORDER = [
        "待核对", "补证办理中", "签据已确认", "待撤回", "撤回已出单",
        "告知办理中", "告知已完成", "已办结", "已暂停",
    ]
    # 本模块动作全部在 _dispatch_action 内做领域分派，基类的状态映射不适用。
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
    ACTION_HOLD = None

    # ------------------------------------------------------------------ 读取

    def _rows(self) -> list[dict[str, Any]]:
        return store.rows(self.MODULE)

    @staticmethod
    def _release(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        return next((r for r in rows if r.get("record_type") == "release_order"), None)

    @staticmethod
    def _cases(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [r for r in rows if r.get("record_type") == "withdraw_case"]

    @staticmethod
    def _todos(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [r for r in rows if r.get("record_type") == "propaganda_todo"]

    def _case(
        self,
        rows: list[dict[str, Any]],
        case_id: int | str | None = None,
        village: str | None = None,
    ) -> dict[str, Any] | None:
        cases = self._cases(rows)
        if case_id is not None:
            return next((c for c in cases if int(c["id"]) == int(case_id)), None)
        if village is not None:
            target = str(village).strip()
            return next(
                (c for c in cases if str(c.get("签收村组", "")).strip() == target), None
            )
        return None

    @staticmethod
    def _todo(
        rows: list[dict[str, Any]],
        code: str | None = None,
        todo_id: int | str | None = None,
    ) -> dict[str, Any] | None:
        todos = [r for r in rows if r.get("record_type") == "propaganda_todo"]
        if code:
            return next((t for t in todos if t.get("待办编号") == code), None)
        if todo_id is not None:
            return next((t for t in todos if int(t["id"]) == int(todo_id)), None)
        return None

    @staticmethod
    def _release_dt(release: dict[str, Any] | None) -> datetime | None:
        if not release:
            return None
        try:
            return parse_time(release.get("解除生效时间"))
        except ValueError:
            return None

    # ------------------------------------------------------------ 事件/交接

    def _event(
        self,
        case: dict[str, Any],
        chain: str,
        action: str,
        actor: str,
        detail: str,
        *,
        time: str | None = None,
        ref: str = "",
        valid: bool = True,
        todo: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        traces = case.setdefault("traces", [])
        event = {
            "event_id": f"EV-{case['id']}-{len(traces) + 1:03d}",
            "time": time or now_text(),
            "chain": chain,
            "action": action,
            "actor": actor or "",
            "village": case.get("签收村组", ""),
            "ref": ref or "",
            "detail": detail,
            "valid": bool(valid),
        }
        traces.append(event)
        if todo is not None:
            todo.setdefault("trace", []).append(dict(event))
        return event

    def _handover(
        self,
        case: dict[str, Any],
        htype: str,
        actor: str,
        detail: str,
        *,
        time: str | None = None,
        ref: str = "",
        valid: bool = True,
    ) -> dict[str, Any]:
        handovers = case.setdefault("handovers", [])
        handover = {
            "handover_id": f"HO-{case['id']}-{len(handovers) + 1:03d}",
            "time": time or now_text(),
            "type": htype,
            "actor": actor or "",
            "village": case.get("签收村组", ""),
            "ref": ref or "",
            "detail": detail,
            "valid": bool(valid),
        }
        handovers.append(handover)
        if valid:
            case["最后有效交接"] = f"{handover['time']} {htype}：{detail}"
        return handover

    @staticmethod
    def _last_valid_handover(case: dict[str, Any]) -> dict[str, Any] | None:
        valid = [h for h in case.get("handovers", []) if h.get("valid")]
        if not valid:
            return None

        def sort_key(h: dict[str, Any]) -> datetime:
            try:
                return parse_time(h.get("time")) or datetime.min
            except ValueError:
                return datetime.min

        return max(valid, key=sort_key)

    # ------------------------------------------------------------ 产物查找

    @staticmethod
    def _signature(case: dict[str, Any], old_no: str | None = None, version: str | None = None) -> dict[str, Any] | None:
        """同一村组同一版本的历史签收（任一有效记录；重复回传收敛到第一条）。"""
        sigs = [s for s in case.get("signatures", []) if s.get("有效", True)]
        if old_no:
            sigs = [s for s in sigs if str(s.get("旧令号", "")) == str(old_no)]
        if version:
            sigs = [s for s in sigs if str(s.get("旧令版本", "v1")) == str(version or "v1")]
        return sigs[0] if sigs else None

    @staticmethod
    def _receipt(case: dict[str, Any]) -> dict[str, Any] | None:
        receipts = [r for r in case.get("receipts", []) if r.get("有效", True)]
        return receipts[0] if receipts else None

    @staticmethod
    def _notice(case: dict[str, Any], kind: str = KIND_GAOZHI) -> dict[str, Any] | None:
        notices = [n for n in case.get("notices", []) if n.get("有效", True) and n.get("kind") == kind]
        return notices[0] if notices else None

    def _case_todos(self, rows: list[dict[str, Any]], case: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            t
            for t in self._todos(rows)
            if t.get("关联案件id") == case.get("id")
            or str(t.get("村组", "")).strip() == str(case.get("签收村组", "")).strip()
        ]

    @staticmethod
    def _public_todo(todo: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": todo.get("id"),
            "待办编号": todo.get("待办编号"),
            "待办类型": todo.get("待办类型"),
            "待办标题": todo.get("待办标题"),
            "村组": todo.get("村组"),
            "负责外勤": todo.get("负责外勤"),
            "外勤角色": todo.get("外勤角色"),
            "办理状态": todo.get("办理状态") or todo.get("status"),
            "status": todo.get("status"),
            "可办理": bool(todo.get("可办理", todo.get("status") not in ("已完成",))),
            "重新打开次数": todo.get("重新打开次数", 0),
            "关联案件id": todo.get("关联案件id"),
            "关联宣传活动id": todo.get("关联宣传活动id"),
            "宣传活动": todo.get("宣传活动"),
            "解除生效时间": todo.get("解除生效时间"),
            "trace": todo.get("trace", []),
        }

    # ------------------------------------------------------------ 看板/追查

    def _desk_data(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        release = self._release(rows)
        villages: list[dict[str, Any]] = []
        still_need: list[str] = []
        for case in self._cases(rows):
            signature = self._signature(case)
            receipt = self._receipt(case)
            notice = self._notice(case)
            last_ho = self._last_valid_handover(case)
            notified = notice is not None and case.get("告知状态") == "已告知"
            need_contact = not notified
            if need_contact:
                still_need.append(case.get("签收村组", ""))
            if signature:
                old_delivery = f"已送达：{signature.get('送达时刻')} {signature.get('签收村组')} 签收（{signature.get('核实状态')}）"
            else:
                old_delivery = "未送达（解除生效前无有效签收）"
            if receipt:
                withdraw = f"已出撤回回单 {receipt.get('撤回单号')}"
            elif signature:
                withdraw = "旧令已签收归档，不出具未送达撤回回单"
            else:
                withdraw = "待办理撤回回单"
            if notified:
                next_step = "解除告知已完成，链路闭环"
            elif receipt:
                next_step = f"宣传行动凭撤回回单 {receipt.get('撤回单号')} 办理{case.get('签收村组')}解除告知"
            elif signature and case.get("补证状态") != "已完成":
                next_step = "先由原送达外勤补原村组送达凭条，核实14时旧签"
            else:
                next_step = "按最后有效交接继续联系村组办理解除告知"
            villages.append(
                {
                    "case_id": case["id"],
                    "村组": case.get("签收村组"),
                    "旧令号": case.get("旧令号"),
                    "旧令版本": case.get("旧令版本"),
                    "解除令号": case.get("解除令号") or (release or {}).get("解除令号"),
                    "解除生效时间": case.get("解除生效时间") or (release or {}).get("解除生效时间"),
                    "旧令送达": old_delivery,
                    "历史签收": signature,
                    "撤回回单": receipt,
                    "撤回情况": withdraw,
                    "补证状态": case.get("补证状态"),
                    "告知状态": case.get("告知状态"),
                    "告知记录": notice,
                    "最后有效交接": last_ho,
                    "最后有效交接时刻": (last_ho or {}).get("time"),
                    "仍需联系": need_contact,
                    "下一步": next_step,
                }
            )
        return {
            "release": release,
            "villages": villages,
            "仍需联系村组": [v for v in still_need if v],
        }

    def situation(self) -> dict[str, Any]:
        rows = self._rows()
        release = self._release(rows)
        desk = self._desk_data(rows)
        case_board = []
        worker_cards: dict[str, dict[str, Any]] = {}
        for case in self._cases(rows):
            todos = [self._public_todo(t) for t in self._case_todos(rows, case)]
            signature = self._signature(case)
            receipt = self._receipt(case)
            card = {
                "id": case["id"],
                "record_type": case.get("record_type"),
                "status": case.get("status"),
                "pending": case.get("pending", True),
                "abnormal": case.get("abnormal", False),
                **{f: case.get(f, "") for f in self.LIST_FIELDS},
                "signatures": case.get("signatures", []),
                "receipts": case.get("receipts", []),
                "followups": case.get("followups", []),
                "notices": case.get("notices", []),
                "handovers": case.get("handovers", []),
                "rejected_attempts": case.get("rejected_attempts", []),
                "todos": todos,
                "历史签收": signature,
                "撤回回单": receipt,
                "最后有效交接": self._last_valid_handover(case),
                "仍需联系": not (self._notice(case) and case.get("告知状态") == "已告知"),
            }
            case_board.append(card)
            # 外勤卡片以宣传待办的持有人为权威归属；再补上「解除前旧签的原送达外勤」
            # （即使补证请求尚未提交，也要明确谁能补原村组送达凭条）。
            for todo in self._case_todos(rows, case):
                worker = todo.get("负责外勤")
                if not worker:
                    continue
                key = f"{case.get('签收村组')}|{worker}"
                is_original = worker == case.get("送达外勤")
                worker_cards[key] = {
                    "worker": worker,
                    "role": todo.get("外勤角色") or "外勤",
                    "village": case.get("签收村组"),
                    "case_id": case["id"],
                    "todo_code": todo.get("待办编号"),
                    "todo_id": todo.get("id"),
                    "todo_kind": normalize_kind(todo.get("待办类型")),
                    "todo_status": todo.get("办理状态") or todo.get("status"),
                    "actionable": bool(todo.get("可办理", todo.get("status") != "已完成")),
                    "is_original_courier": is_original,
                    "can_supplement_original_receipt": bool(is_original and self._signature(case)),
                }
            courier = case.get("送达外勤")
            if courier and self._signature(case):
                key = f"{case.get('签收村组')}|{courier}"
                if key not in worker_cards:
                    bz_todo = next(
                        (t for t in self._case_todos(rows, case)
                         if normalize_kind(t.get("待办类型")) == KIND_BUZHENG),
                        None,
                    )
                    worker_cards[key] = {
                        "worker": courier,
                        "role": "旧令送达外勤",
                        "village": case.get("签收村组"),
                        "case_id": case["id"],
                        "todo_code": (bz_todo or {}).get("待办编号"),
                        "todo_id": (bz_todo or {}).get("id"),
                        "todo_kind": KIND_BUZHENG,
                        "todo_status": (bz_todo or {}).get("办理状态"),
                        "actionable": bool(bz_todo and bz_todo.get("可办理", bz_todo.get("status") != "已完成")),
                        "is_original_courier": True,
                        "can_supplement_original_receipt": True,
                    }
        stats = {
            "村组总数": len(self._cases(rows)),
            "解除前已签收村组": sum(1 for c in self._cases(rows) if self._signature(c)),
            "未送达待撤回村组": sum(1 for c in self._cases(rows) if not self._signature(c)),
            "有效撤回回单数": sum(len(c.get("receipts", [])) for c in self._cases(rows)),
            "待办理补证待办": sum(
                1 for t in self._todos(rows)
                if t.get("待办类型") == KIND_BUZHENG and t.get("办理状态") != "已完成"
            ),
            "待办理告知待办": sum(
                1 for t in self._todos(rows)
                if t.get("待办类型") == KIND_GAOZHI and t.get("办理状态") != "已完成"
            ),
            "仍需联系村组": len(desk["仍需联系村组"]),
        }
        return {
            "ok": True,
            "release": release,
            "cases": case_board,
            "todos": [self._public_todo(t) for t in self._todos(rows)],
            "workers": list(worker_cards.values()),
            "desk": desk,
            "stats": stats,
            "rules": {
                "时间闸门": "旧令首次签收的送达时刻必须早于解除生效时间；解除后未送达旧令不得首次签为有效送达。",
                "幂等": "同一村组同一旧令版本重复回传只产生一份有效撤回回单或一次历史签收。",
                "链路分离": "旧令到达补证与解除告知分别建待办、分别留痕；解除新文书不得替代原签据。",
            },
        }

    def traces(
        self,
        chain: str | None = None,
        village: str | None = None,
        worker: str | None = None,
    ) -> dict[str, Any]:
        rows = self._rows()
        events: list[dict[str, Any]] = []
        for case in self._cases(rows):
            for ev in case.get("traces", []):
                events.append(dict(ev))
        # 待办自身 trace 里可能有案件事件之外的登记事件，按 event_id 去重合并
        known = {e.get("event_id") for e in events}
        for todo in self._todos(rows):
            for ev in todo.get("trace", []):
                if ev.get("event_id") not in known:
                    events.append(dict(ev))
                    known.add(ev.get("event_id"))
        chain_filter = normalize_kind(chain) if chain else None
        if chain_filter in (KIND_BUZHENG, KIND_GAOZHI):
            chain_filter = chain_filter
        elif chain and chain in (CHAIN_SIGN, CHAIN_WITHDRAW, CHAIN_HANDOVER, CHAIN_SYSTEM):
            chain_filter = chain
        filtered = []
        for idx, ev in enumerate(events):
            ev["seq"] = idx
            if chain_filter and ev.get("chain") != chain_filter:
                continue
            if village and str(village).strip() not in str(ev.get("village", "")):
                continue
            if worker and str(worker).strip() not in str(ev.get("actor", "")):
                continue
            filtered.append(ev)
        chains = {
            CHAIN_BUZHENG: [e for e in events if e.get("chain") == CHAIN_BUZHENG],
            CHAIN_GAOZHI: [e for e in events if e.get("chain") == CHAIN_GAOZHI],
            CHAIN_WITHDRAW: [e for e in events if e.get("chain") == CHAIN_WITHDRAW],
            CHAIN_SIGN: [e for e in events if e.get("chain") == CHAIN_SIGN],
        }
        return {"ok": True, "events": filtered, "chains": chains, "total": len(filtered)}

    def desk(self) -> dict[str, Any]:
        return {"ok": True, **self._desk_data(self._rows())}

    # ------------------------------------------------------------ 跟进请求

    def submit_followups(self, payload: dict[str, Any]) -> dict[str, Any]:
        batch = bool(payload.get("requests"))
        requests = payload.get("requests") if batch else [payload]
        if not isinstance(requests, list) or not requests:
            return {"ok": False, "message": "缺少跟进请求：需要 village 与 kind（补证/告知），或 requests 列表", "results": []}
        results: list[dict[str, Any]] = []
        with store.edit(self.MODULE):
            rows = self._rows()
            release = self._release(rows)
            for req in requests:
                if not isinstance(req, dict):
                    results.append({"ok": False, "message": "跟进请求格式不正确", "request": req})
                    continue
                results.append(self._submit_one_followup(rows, release, req))
        if not batch:
            # 单条提交直接回传该条结果，便于外勤端按 ok/message/todo_code 处理
            return results[0] if results else {"ok": False, "message": "未提交任何请求"}
        ok_all = all(bool(r.get("ok")) for r in results)
        message = "两位外勤的跟进请求已同时受理：补证线与告知线分别建单、分别可追查" if ok_all else "批量跟进请求中有未受理项，请查看逐条结果"
        return {"ok": ok_all, "message": message, "results": results}

    def _submit_one_followup(
        self,
        rows: list[dict[str, Any]],
        release: dict[str, Any] | None,
        req: dict[str, Any],
    ) -> dict[str, Any]:
        village = str(req.get("village") or req.get("村组") or "").strip()
        kind = normalize_kind(req.get("kind") or req.get("待办类型"))
        if not village:
            return {"ok": False, "message": "缺少村组（village）"}
        if kind not in (KIND_BUZHENG, KIND_GAOZHI):
            return {"ok": False, "message": f"跟进类型必须是「{KIND_BUZHENG}」或「{KIND_GAOZHI}」，收到：{req.get('kind')}"}
        case = self._case(rows, village=village)
        if case is None:
            return {"ok": False, "message": f"村组「{village}」没有对应的撤回办理案件，请先登记"}
        if release is None:
            return {"ok": False, "message": "缺少解除令上下文，无法办理撤回跟进"}

        if kind == KIND_BUZHENG:
            default_worker = case.get("送达外勤") or ""
            role = req.get("worker_role") or "旧令送达外勤"
            chain = CHAIN_BUZHENG
            title = "核对旧令到达并补原村组送达凭条"
            todo_type = KIND_BUZHENG
        else:
            default_worker = case.get("负责联络员") or case.get("送达外勤") or ""
            role = req.get("worker_role") or "解除传达联络员"
            chain = CHAIN_GAOZHI
            title = "办理解除告知并交付新回执"
            todo_type = KIND_GAOZHI

        worker = str(req.get("worker") or req.get("外勤") or default_worker).strip()
        if not worker:
            return {"ok": False, "message": f"{village}{kind}跟进缺少经办外勤"}
        t = req.get("time") or req.get("时刻") or now_text()
        note = str(req.get("note") or req.get("备注") or "").strip()

        # 幂等：同村同版本同类型已有未完成跟进，直接回传既有待办
        existing_fu = next(
            (
                f for f in case.get("followups", [])
                if normalize_kind(f.get("kind")) == kind and f.get("status") != "已完成"
                and f.get("worker") == worker
            ),
            None,
        )
        linked_todo = next(
            (t for t in self._case_todos(rows, case)
             if normalize_kind(t.get("待办类型")) == todo_type),
            None,
        )
        if existing_fu is not None and linked_todo is not None and linked_todo.get("办理状态") != "已完成":
            self._event(
                case, chain, "重复提交跟进请求（幂等受理）", worker,
                f"{kind}跟进已在办（{existing_fu.get('followup_id')}），不重复建单",
                time=t, ref=existing_fu.get("followup_id", ""), todo=linked_todo,
            )
            return {
                "ok": True, "idempotent": True,
                "message": f"{worker} 的{village}{kind}待办已持有（{linked_todo.get('待办编号')}），重复提交不另建",
                "village": village, "kind": kind, "worker": worker,
                "todo_code": linked_todo.get("待办编号"), "todo_id": linked_todo.get("id"),
                "todo_status": linked_todo.get("办理状态"), "actionable": bool(linked_todo.get("可办理", True)),
                "followup_id": existing_fu.get("followup_id"),
                "解除生效时间": release.get("解除生效时间"),
            }

        fu_seq = len(case.setdefault("followups", [])) + 1
        followup = {
            "followup_id": f"FU-{case['id']}-{kind}-{fu_seq:02d}",
            "kind": kind,
            "title": title,
            "village": village,
            "旧令号": case.get("旧令号"),
            "旧令版本": case.get("旧令版本"),
            "解除令号": release.get("解除令号"),
            "解除生效时间": release.get("解除生效时间"),
            "worker": worker,
            "worker_role": role,
            "note": note,
            "status": "办理中",
            "created_at": t,
        }
        case["followups"].append(followup)

        # 关联宣传待办：优先复用种子待办，没有则新建一条宣传待办行
        todo = linked_todo
        if todo is None:
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            todo_code = f"XCTD-{release.get('解除令号', '').replace('解除令-', '').replace('-', '')}-{village_code(village, case.get('id'))}-{kind}"
            todo = {
                "id": new_id,
                "record_type": "propaganda_todo",
                "status": "待办理", "pending": True, "abnormal": False,
                "记录类型": "宣传待办",
                "待办编号": todo_code,
                "待办类型": todo_type,
                "待办标题": f"{village}{title}",
                "村组": village,
                "旧令号": case.get("旧令号"),
                "解除令号": release.get("解除令号"),
                "解除生效时间": release.get("解除生效时间"),
                "负责外勤": worker,
                "外勤角色": role,
                "关联案件id": case["id"],
                "关联宣传活动id": case.get("关联宣传活动id"),
                "宣传活动": case.get("关联宣传活动", ""),
                "办理状态": "待办理",
                "可办理": True,
                "重新打开次数": 0,
                "创建来源": "外勤跟进请求",
                "备注说明": note,
                "trace": [],
                "_cross_refs": {"village_withdraw": [case["id"]], "propaganda_camp": [case.get("关联宣传活动id")] if case.get("关联宣传活动id") else []},
            }
            rows.append(todo)
        else:
            todo["负责外勤"] = worker
            todo["外勤角色"] = role
            todo["办理状态"] = "待办理"
            todo["可办理"] = True
            todo["status"] = "待办理"
            todo["pending"] = True
            todo["abnormal"] = False

        followup["todo_code"] = todo.get("待办编号")
        self._event(
            case, chain, f"外勤提交{kind}跟进请求", worker,
            f"{role} {worker} 提交{village}{kind}跟进：{note or title}；关联宣传待办 {todo.get('待办编号')} 转为可办理",
            time=t, ref=todo.get("待办编号", ""), todo=todo,
        )
        self._handover(
            case, f"{kind}跟进受理", worker,
            f"{village} {kind}线跟进请求已受理，持有待办 {todo.get('待办编号')}",
            time=t, ref=followup["followup_id"],
        )
        if kind == KIND_BUZHENG:
            case["补证状态"] = "办理中"
            if case.get("status") == "待核对":
                case["status"] = "补证办理中"
        else:
            case["告知状态"] = "办理中"
            if case.get("status") in ("待核对", "待撤回", "撤回已出单", "签据已确认"):
                case["status"] = "告知办理中"
        return {
            "ok": True,
            "message": f"已受理 {worker} 的{village}{kind}跟进，持有可办理{kind}待办 {todo.get('待办编号')}",
            "village": village, "kind": kind, "worker": worker, "role": role,
            "todo_code": todo.get("待办编号"), "todo_id": todo.get("id"),
            "todo_status": "待办理", "actionable": True,
            "followup_id": followup["followup_id"],
            "chain": chain,
            "解除生效时间": release.get("解除生效时间"),
        }

    # ------------------------------------------------------------ 待办操作

    def reopen_todo_code(self, code: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        values = values or {}
        with store.edit(self.MODULE):
            rows = self._rows()
            todo = self._todo(rows, code=code)
            if todo is None:
                return {"ok": False, "message": f"宣传待办 {code} 不存在"}
            return self._reopen_todo(rows, todo, values)

    def _reopen_todo(self, rows: list[dict[str, Any]], todo: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        code = todo.get("待办编号")
        kind = normalize_kind(todo.get("待办类型"))
        case = self._case(rows, case_id=todo.get("关联案件id")) or self._case(rows, village=todo.get("村组"))
        actor = str(values.get("worker") or values.get("外勤") or todo.get("负责外勤") or "").strip()
        t = values.get("time") or values.get("时刻") or now_text()
        count = int(todo.get("重新打开次数", 0)) + 1
        todo["重新打开次数"] = count
        todo["办理状态"] = "待办理"
        todo["可办理"] = True
        todo["status"] = "待办理"
        todo["pending"] = True
        todo["abnormal"] = False
        detail = f"重新打开关联宣传待办 {code}（第{count}次），{kind}待办由 {todo.get('负责外勤')} 继续持有"
        if case is not None:
            self._event(case, CHAIN_BUZHENG if kind == KIND_BUZHENG else CHAIN_GAOZHI,
                        "重新打开宣传待办", actor or todo.get("负责外勤", ""), detail,
                        time=t, ref=code, todo=todo)
            self._handover(case, "宣传待办重新打开", actor or todo.get("负责外勤", ""), detail,
                           time=t, ref=code)
        else:
            todo.setdefault("trace", []).append(
                {"event_id": f"EV-TODO-{code}-{count}", "time": t, "chain": kind or CHAIN_SYSTEM,
                 "action": "重新打开宣传待办", "actor": actor, "village": todo.get("村组", ""),
                 "ref": code, "detail": detail, "valid": True}
            )
        return {
            "ok": True,
            "message": f"宣传待办 {code} 已重新打开，{kind}待办当前由「{todo.get('负责外勤')}」持有且可办理",
            "todo": self._public_todo(todo),
            "reopen_count": count,
        }

    def complete_todo_code(self, code: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        values = values or {}
        with store.edit(self.MODULE):
            rows = self._rows()
            todo = self._todo(rows, code=code)
            if todo is None:
                return {"ok": False, "message": f"宣传待办 {code} 不存在"}
            kind = normalize_kind(todo.get("待办类型"))
            if kind == KIND_BUZHENG:
                return self._complete_buzheng(rows, todo, values)
            if kind == KIND_GAOZHI:
                return self._complete_gaozhi(rows, todo, values)
            return {"ok": False, "message": f"待办 {code} 类型「{todo.get('待办类型')}」不支持办理完成"}

    def _complete_buzheng(self, rows: list[dict[str, Any]], todo: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        case = self._case(rows, case_id=todo.get("关联案件id")) or self._case(rows, village=todo.get("村组"))
        if case is None:
            return {"ok": False, "message": "补证待办缺少关联村组案件"}
        expected_worker = todo.get("负责外勤") or case.get("送达外勤") or ""
        actor = str(values.get("worker") or values.get("经办人") or values.get("外勤") or "").strip()
        if not actor:
            actor = expected_worker  # 通用动作不带表单时，由待办持有人办理
        if expected_worker and actor != expected_worker:
            return {
                "ok": False,
                "reason": "WRONG_HOLDER",
                "message": (
                    f"「{actor}」不能补交{case.get('签收村组')}原村组送达凭条：该旧令14:00由原送达外勤"
                    f"「{expected_worker}」送达；{actor}持有的是解除告知任务，后送的解除新文书不能代替原签据。"
                ),
                "expected_worker": expected_worker,
                "actor": actor,
                "todo_code": todo.get("待办编号"),
            }
        if todo.get("办理状态") == "已完成":
            sig = self._signature(case)
            return {
                "ok": True, "idempotent": True,
                "message": f"补证待办 {todo.get('待办编号')} 已完成，原村组送达凭条已归档，旧签据已确认",
                "todo": self._public_todo(todo), "signature": sig,
            }
        t = values.get("time") or values.get("时刻") or now_text()
        voucher_no = str(
            values.get("凭条编号") or values.get("voucher_no")
            or f"YSPT-{case.get('签收村组')}-1400"
        ).strip()
        voucher_photo = str(values.get("凭条照片") or values.get("photo") or case.get("凭证编号") or "").strip()
        conclusion = str(values.get("核对结论") or values.get("note") or "原村组送达凭条与14:00签收记录、村组台账一致").strip()

        sig = self._signature(case)
        if sig is None:
            sig = {
                "sig_id": f"SIG-{case['id']}-1400",
                "旧令号": case.get("旧令号"), "旧令版本": case.get("旧令版本"),
                "签收村组": case.get("签收村组"), "签收人": case.get("签收人"),
                "送达外勤": case.get("送达外勤"), "送达时刻": case.get("送达时刻"),
                "凭证类型": "原村组送达凭条", "有效": True,
            }
            case.setdefault("signatures", []).append(sig)
        sig["核实状态"] = "已补证确认"
        sig["补证凭条编号"] = voucher_no
        sig["补证凭条照片"] = voucher_photo
        sig["补证经办人"] = actor
        sig["确认时刻"] = t
        sig["有效"] = True
        case["签据状态"] = "已确认"
        case["补证状态"] = "已完成"
        case["status"] = "签据已确认"

        todo["办理状态"] = "已完成"
        todo["可办理"] = False
        todo["status"] = "已完成"
        todo["pending"] = False
        todo["abnormal"] = False
        todo["完成时刻"] = t
        todo["补证凭条编号"] = voucher_no

        for fu in case.get("followups", []):
            if normalize_kind(fu.get("kind")) == KIND_BUZHENG and fu.get("status") != "已完成":
                fu["status"] = "已完成"
                fu["completed_at"] = t
                fu["凭条编号"] = voucher_no

        self._event(
            case, CHAIN_BUZHENG, "补交原村组送达凭条", actor,
            f"凭条 {voucher_no} 核对{case.get('签收村组')}旧令 {case.get('旧令号')} 14:00 到达：{conclusion}",
            time=t, ref=voucher_no, todo=todo,
        )
        self._event(
            case, CHAIN_SIGN, "旧签据补证确认有效", actor,
            f"历史签收 {sig.get('sig_id')} 维持原送达时刻 {sig.get('送达时刻')}（早于解除生效 {case.get('解除生效时间')}），"
            f"补证仅核实原签据，不以解除告知新文书替代",
            time=t, ref=sig.get("sig_id", ""),
        )
        self._handover(
            case, "原村组送达凭条补交", actor,
            f"{case.get('签收村组')}14:00旧签经凭条 {voucher_no} 核实，原签据有效",
            time=t, ref=voucher_no,
        )
        return {
            "ok": True,
            "message": f"{actor} 已补交{case.get('签收村组')}原村组送达凭条 {voucher_no}，14:00旧签确认为有效历史签收",
            "todo": self._public_todo(todo),
            "signature": sig,
            "voucher_no": voucher_no,
        }

    def _complete_gaozhi(self, rows: list[dict[str, Any]], todo: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        case = self._case(rows, case_id=todo.get("关联案件id")) or self._case(rows, village=todo.get("村组"))
        if case is None:
            return {"ok": False, "message": "告知待办缺少关联村组案件"}
        release = self._release(rows)
        expected_worker = todo.get("负责外勤") or case.get("负责联络员") or ""
        actor = str(values.get("worker") or values.get("经办人") or values.get("联络员") or "").strip()
        if not actor:
            actor = expected_worker
        if expected_worker and actor != expected_worker:
            return {
                "ok": False,
                "reason": "WRONG_HOLDER",
                "message": f"「{actor}」不是{case.get('签收村组')}解除传达任务的领取人；该告知待办由「{expected_worker}」持有办理。",
                "expected_worker": expected_worker,
                "actor": actor,
                "todo_code": todo.get("待办编号"),
            }
        existing = self._notice(case)
        if existing is not None and todo.get("办理状态") == "已完成":
            return {
                "ok": True, "idempotent": True,
                "message": f"解除告知已完成（新回执 {existing.get('新回执编号')}），不重复登记",
                "todo": self._public_todo(todo), "notice": existing,
            }
        t = values.get("送达时刻") or values.get("time") or values.get("时刻") or now_text()
        new_receipt_no = str(
            values.get("新回执编号") or values.get("回执编号")
            or f"XH-{VILLAGE_CODES.get(case.get('签收村组', ''), case['id'])}-{datetime.now().strftime('%m%d')}"
        ).strip()
        notice = {
            "notice_id": f"GZ-{case['id']}-{len(case.get('notices', [])) + 1:02d}",
            "kind": KIND_GAOZHI,
            "解除令号": case.get("解除令号") or (release or {}).get("解除令号"),
            "解除生效时间": case.get("解除生效时间") or (release or {}).get("解除生效时间"),
            "旧令号": case.get("旧令号"),
            "版本": case.get("旧令版本"),
            "村组": case.get("签收村组"),
            "联络员": actor,
            "新回执编号": new_receipt_no,
            "送达时刻": t,
            "说明": str(values.get("note") or values.get("备注") or "向村组送达解除告知书并取得新回执；村组据此知晓解除生效时间").strip(),
            "有效": True,
        }
        case.setdefault("notices", []).append(notice)
        case["告知状态"] = "已告知"
        case["status"] = "已办结" if case.get("补证状态") in ("已完成", "不适用") or not self._signature(case) else "告知已完成"

        todo["办理状态"] = "已完成"
        todo["可办理"] = False
        todo["status"] = "已完成"
        todo["pending"] = False
        todo["abnormal"] = False
        todo["完成时刻"] = t
        todo["新回执编号"] = new_receipt_no
        for fu in case.get("followups", []):
            if normalize_kind(fu.get("kind")) == KIND_GAOZHI and fu.get("status") != "已完成":
                fu["status"] = "已完成"
                fu["completed_at"] = t
                fu["新回执编号"] = new_receipt_no

        self._event(
            case, CHAIN_GAOZHI, "完成解除告知（交付新回执）", actor,
            f"向{case.get('签收村组')}交付解除告知书与新回执 {new_receipt_no}；解除生效时间 {notice['解除生效时间']} 已由村组签收确认",
            time=t, ref=new_receipt_no, todo=todo,
        )
        self._event(
            case, CHAIN_GAOZHI, "新文书与原签据分离留痕", actor,
            "解除告知新回执只证明解除通知送达，不替换、不追溯旧令14:00原签收据；两条链路各自可追查",
            time=t, ref=new_receipt_no,
        )
        self._handover(
            case, "解除告知完成", actor,
            f"{case.get('签收村组')}已收到解除告知（生效时间 {notice['解除生效时间']}），新回执 {new_receipt_no}",
            time=t, ref=new_receipt_no,
        )
        return {
            "ok": True,
            "message": f"{actor} 已完成{case.get('签收村组')}解除告知，新回执 {new_receipt_no} 已登记；解除生效时间 {notice['解除生效时间']} 对村组可见",
            "todo": self._public_todo(todo),
            "notice": notice,
        }

    # ------------------------------------------------------------ 回传/首签闸门

    def return_document(self, payload: dict[str, Any]) -> dict[str, Any]:
        village = str(payload.get("village") or payload.get("村组") or "").strip()
        return_type = str(payload.get("return_type") or payload.get("回传类型") or "旧签").strip()
        with store.edit(self.MODULE):
            rows = self._rows()
            release = self._release(rows)
            case = self._case(rows, village=village)
            if case is None:
                return {"ok": False, "message": f"村组「{village}」没有撤回办理案件"}
            if "撤回" in return_type and "回单" in return_type:
                receipt = self._receipt(case)
                if receipt is not None:
                    return {
                        "ok": True, "idempotent": True,
                        "message": f"同一村组同一版本已有有效撤回回单 {receipt.get('撤回单号')}，重复回传只保留这一份",
                        "receipt": receipt, "case_id": case["id"],
                    }
                return {"ok": False, "message": "该村组尚未出具撤回回单，请先执行「办理撤回回单」"}
            return self._return_old_sign(rows, release, case, payload)

    def _return_old_sign(
        self,
        rows: list[dict[str, Any]],
        release: dict[str, Any] | None,
        case: dict[str, Any],
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        values = payload
        old_no = values.get("old_order_no") or values.get("旧令号") or case.get("旧令号")
        version = values.get("version") or values.get("旧令版本") or case.get("旧令版本") or "v1"
        actor = str(values.get("worker") or values.get("送达外勤") or case.get("送达外勤") or "").strip()
        upload_time = values.get("time") or values.get("回传时刻") or now_text()

        # 迟到照片补登记：案件已有历史签收时，只更新回传凭证并幂等返回
        existing = self._signature(case, old_no=old_no, version=version)
        if existing is not None:
            if values.get("voucher_no") or values.get("凭证编号") or values.get("photo"):
                if values.get("voucher_no") or values.get("凭证编号"):
                    existing["凭证编号"] = str(values.get("voucher_no") or values.get("凭证编号"))
                if values.get("photo"):
                    existing["照片"] = str(values.get("photo"))
                existing["回传时刻"] = str(values.get("回传时刻") or upload_time)
            self._event(
                case, CHAIN_SIGN, "旧签重复回传（幂等）", actor,
                f"同一村组同一版本已有历史签收 {existing.get('sig_id')}（送达时刻 {existing.get('送达时刻')}），"
                f"本次回传不生成新签收；核实状态：{existing.get('核实状态')}",
                time=upload_time, ref=existing.get("sig_id", ""),
            )
            return {
                "ok": True, "idempotent": True,
                "message": f"{case.get('签收村组')}旧令已有一次历史签收（{existing.get('送达时刻')}），重复回传只保留该次签收",
                "signature": existing, "case_id": case["id"],
            }

        sign_raw = values.get("sign_time") or values.get("送达时刻")
        sign_dt = parse_time(sign_raw, anchor=self._release_dt(release))
        if sign_dt is None:
            return {"ok": False, "message": "首次签收旧令必须提供送达时刻（sign_time/送达时刻）"}
        release_dt = self._release_dt(release)
        sign_text = time_text(sign_dt)

        if release_dt is not None and sign_dt >= release_dt:
            attempt = {
                "attempt_id": f"REJ-{case['id']}-{len(case.get('rejected_attempts', [])) + 1:02d}",
                "村组": case.get("签收村组"), "旧令号": old_no, "版本": version,
                "送达时刻": sign_text, "尝试外勤": actor,
                "尝试时刻": upload_time,
                "解除生效时间": release.get("解除生效时间") if release else "",
                "结果": "驳回：解除生效后未送达旧令不得首次签为有效送达",
                "有效": False,
            }
            case.setdefault("rejected_attempts", []).append(attempt)
            case["abnormal"] = True
            self._event(
                case, CHAIN_SIGN, "解除后首次签收旧令被驳回", actor,
                f"尝试以 {sign_text} 首次签收旧令 {old_no}（v{version}），晚于解除生效 "
                f"{time_text(release_dt)}；该尝试不生成历史签收，旧令转入撤回办理",
                time=upload_time, ref=attempt["attempt_id"], valid=False,
            )
            self._handover(
                case, "无效首次签收尝试", actor,
                f"{sign_text} 尝试首次送出旧令被时间闸门驳回，不构成有效交接",
                time=upload_time, ref=attempt["attempt_id"], valid=False,
            )
            return {
                "ok": False,
                "reason": "AFTER_RELEASE",
                "message": (
                    f"西村旧令在解除生效（{time_text(release_dt)}）后才首次送出，送达时刻 {sign_text} 不生效："
                    "不能签为有效新送达，已记录驳回尝试；请改办村组撤回回单并走解除告知。"
                ).replace("西村", str(case.get("签收村组"))),
                "rejected_attempt": attempt,
                "case_id": case["id"],
            }

        # 解除前的首次有效签收
        sig = {
            "sig_id": f"SIG-{case['id']}-{len(case.get('signatures', [])) + 1:03d}",
            "旧令号": old_no, "旧令版本": version,
            "签收村组": case.get("签收村组"),
            "签收人": str(values.get("signer") or values.get("签收人") or ""),
            "送达外勤": actor,
            "送达时刻": sign_text,
            "凭证类型": str(values.get("凭证类型") or "现场签收回传"),
            "凭证编号": str(values.get("voucher_no") or values.get("凭证编号") or f"SIGV-{case['id']}-{sign_text.replace('-', '').replace(':', '').replace(' ', '')}"),
            "照片": str(values.get("photo") or ""),
            "回传时刻": upload_time,
            "核实状态": "待核实" if values.get("photo") else "已签收",
            "有效": True,
        }
        case.setdefault("signatures", []).append(sig)
        case["文书状态"] = "解除前已送达"
        case["送达时刻"] = sign_text
        case["签收人"] = sig["签收人"]
        case["送达外勤"] = actor or case.get("送达外勤")
        case["签据状态"] = sig["核实状态"]
        self._event(
            case, CHAIN_SIGN, "登记解除前历史签收", actor,
            f"{case.get('签收村组')}于 {sign_text} 签收旧令 {old_no}（v{version}），早于解除生效 "
            f"{time_text(release_dt)}，保存旧令号/送达时刻/签收村组",
            time=upload_time, ref=sig["sig_id"],
        )
        self._handover(
            case, "旧令签收", actor,
            f"{case.get('签收村组')} {sign_text} 签收旧令 {old_no}",
            time=sign_text, ref=sig["sig_id"],
        )
        return {
            "ok": True,
            "message": f"{case.get('签收村组')}旧令 {sign_text} 的解除前签收已登记为历史签收",
            "signature": sig, "case_id": case["id"],
        }

    def report_late_sign(self, case: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        """东村迟到照片：把 14:00 旧签登记/核对为历史签收（幂等，不产生第二条签收）。"""
        payload = dict(values)
        payload.setdefault("return_type", "旧签")
        payload.setdefault("sign_time", values.get("送达时刻") or case.get("送达时刻") or "2026-12-05 14:00")
        payload.setdefault("worker", values.get("worker") or case.get("送达外勤"))
        payload.setdefault("voucher_no", values.get("凭证编号") or case.get("凭证编号"))
        payload.setdefault("photo", values.get("photo") or case.get("凭证编号"))
        result = self._return_old_sign(self._rows(), self._release(self._rows()), case, payload)
        return result

    # ------------------------------------------------------------ 撤回回单

    def issue_receipt(self, payload: dict[str, Any]) -> dict[str, Any]:
        village = str(payload.get("village") or payload.get("村组") or "").strip()
        with store.edit(self.MODULE):
            rows = self._rows()
            release = self._release(rows)
            case = self._case(rows, village=village)
            if case is None:
                return {"ok": False, "message": f"村组「{village}」没有撤回办理案件"}
            return self._issue_receipt(rows, release, case, payload)

    def _issue_receipt(
        self,
        rows: list[dict[str, Any]],
        release: dict[str, Any] | None,
        case: dict[str, Any],
        values: dict[str, Any],
    ) -> dict[str, Any]:
        existing = self._receipt(case)
        if existing is not None:
            self._event(
                case, CHAIN_WITHDRAW, "撤回回单重复办理（幂等）",
                str(values.get("worker") or case.get("送达外勤") or ""),
                f"同一村组同一版本已有有效撤回回单 {existing.get('撤回单号')}，只保留一份",
                time=values.get("time") or now_text(), ref=existing.get("撤回单号", ""),
            )
            return {
                "ok": True, "idempotent": True,
                "message": f"{case.get('签收村组')}已有有效撤回回单 {existing.get('撤回单号')}，重复办理不另出单",
                "receipt": existing, "case_id": case["id"],
            }
        if self._signature(case) is not None:
            return {
                "ok": False,
                "reason": "ALREADY_DELIVERED",
                "message": (
                    f"{case.get('签收村组')}旧令已于 {self._signature(case).get('送达时刻')} 签收，"
                    "属于「已经送到」的文书，应保存历史签收并走补证核对，不能出具未送达撤回回单。"
                ),
            }
        t = values.get("time") or values.get("时刻") or now_text()
        worker = str(values.get("worker") or values.get("经办外勤") or case.get("送达外勤") or "撤回办理席").strip()
        copies = int(values.get("copies") or values.get("份数") or 1)
        date_compact = ""
        if release and release.get("解除生效时间"):
            try:
                date_compact = parse_time(release["解除生效时间"]).strftime("%Y%m%d")
            except ValueError:
                date_compact = datetime.now().strftime("%Y%m%d")
        else:
            date_compact = datetime.now().strftime("%Y%m%d")
        code = f"CHE-{date_compact}-{village_code(case.get('签收村组', ''), case.get('id'))}-{len(case.get('receipts', [])) + 1:02d}"
        receipt = {
            "receipt_id": f"RCP-{case['id']}-{len(case.get('receipts', [])) + 1:02d}",
            "撤回单号": code,
            "单据类型": "村组撤回回单",
            "解除令号": case.get("解除令号") or (release or {}).get("解除令号"),
            "解除生效时间": case.get("解除生效时间") or (release or {}).get("解除生效时间"),
            "对应旧令号": case.get("旧令号"),
            "旧令版本": case.get("旧令版本") or "v1",
            "签收村组": case.get("签收村组"),
            "文书名称": f"禁火令旧版（{case.get('旧令号')}）",
            "应收回份数": copies,
            "撤回情形": "解除生效时仍未首次送达，旧令副本撤回/作废",
            "经办外勤": worker,
            "出具时刻": t,
            "有效": True,
            "用途": "宣传行动凭本撤回回单办理该村组解除后的后续传达（解除告知）",
            "remark": str(values.get("remark") or values.get("备注") or ""),
        }
        case.setdefault("receipts", []).append(receipt)
        case["撤回单号"] = code
        case["撤回状态"] = f"已出撤回回单 {code}：旧令未送达，待收回作废并转解除告知"
        case["文书状态"] = "未送达（已撤回）"
        case["status"] = "撤回已出单"
        case["pending"] = True
        self._event(
            case, CHAIN_WITHDRAW, "办理村组撤回回单", worker,
            f"解除令 {receipt['解除令号']}（生效 {receipt['解除生效时间']}）对应旧令 {receipt['对应旧令号']} "
            f"在{case.get('签收村组')}未送达，出具撤回回单 {code}（{copies}份）；"
            "已送到文书走历史签收，仍待收回文书凭本单分清",
            time=t, ref=code,
        )
        self._handover(
            case, "撤回回单出具", worker,
            f"{case.get('签收村组')}未送达旧令撤回，回单 {code} 交付宣传行动",
            time=t, ref=code,
        )
        # 撤回回单驱动宣传行动：自动开立该村组的解除告知宣传待办
        existing_notice_todo = next(
            (t for t in self._case_todos(rows, case)
             if normalize_kind(t.get("待办类型")) == KIND_GAOZHI),
            None,
        )
        if existing_notice_todo is None:
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            todo_code = f"XCTD-{date_compact}-{village_code(case.get('签收村组', ''), case.get('id'))}-告知"
            todo = {
                "id": new_id,
                "record_type": "propaganda_todo",
                "status": "待办理", "pending": True, "abnormal": False,
                "记录类型": "宣传待办",
                "待办编号": todo_code,
                "待办类型": KIND_GAOZHI,
                "待办标题": f"凭撤回回单 {code} 办理{case.get('签收村组')}解除告知",
                "村组": case.get("签收村组"),
                "旧令号": case.get("旧令号"),
                "解除令号": receipt["解除令号"],
                "解除生效时间": receipt["解除生效时间"],
                "负责外勤": worker,
                "外勤角色": "村组撤回经办外勤",
                "关联案件id": case["id"],
                "关联宣传活动id": case.get("关联宣传活动id") or 4,
                "宣传活动": case.get("关联宣传活动", "禁火令解除·村组撤回传达"),
                "办理状态": "待办理",
                "可办理": True,
                "重新打开次数": 0,
                "创建来源": f"撤回回单 {code} 驱动宣传后续传达",
                "备注说明": "宣传行动用撤回回单办理村组的后续传达；完成解除告知并回收新回执。",
                "trace": [],
                "_cross_refs": {
                    "village_withdraw": [case["id"]],
                    "propaganda_camp": [case.get("关联宣传活动id") or 4],
                },
            }
            rows.append(todo)
            self._event(
                case, CHAIN_GAOZHI, "撤回回单驱动宣传待办", worker,
                f"宣传行动据此开立{case.get('签收村组')}解除告知待办 {todo_code}",
                time=t, ref=todo_code, todo=todo,
            )
        return {
            "ok": True,
            "message": f"已为{case.get('签收村组')}出具有效撤回回单 {code}，宣传行动可凭单办理后续解除传达",
            "receipt": receipt,
            "case_id": case["id"],
            "todo": self._public_todo(existing_notice_todo) if existing_notice_todo else None,
        }

    # ------------------------------------------------------------ 通用接口

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        with store.edit(self.MODULE):
            rows = self._rows()
            release = self._release(rows)
            village = str(values["签收村组"]).strip()
            old_no = str(values["旧令号"]).strip()
            version = str(values.get("旧令版本") or "v1")
            # 同一村组同一旧令版本只允许一个撤回案件，重复登记收敛到既有案件
            existing_case = next(
                (
                    c for c in self._cases(rows)
                    if str(c.get("签收村组", "")).strip() == village
                    and str(c.get("旧令号", "")).strip() == old_no
                    and str(c.get("旧令版本") or "v1") == version
                ),
                None,
            )
            if existing_case is not None:
                return existing_case, []
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            case = {
                "id": new_id,
                "record_type": "withdraw_case",
                "status": "待核对",
                "pending": True,
                "abnormal": False,
                "记录类型": "村组撤回办理",
                "撤回单号": "",
                "解除令号": str(values.get("解除令号") or (release or {}).get("解除令号", "")),
                "解除生效时间": str(values.get("解除生效时间") or (release or {}).get("解除生效时间", "")),
                "对应旧令号": str(values.get("旧令号", "")),
                "旧令号": str(values["旧令号"]).strip(),
                "旧令版本": str(values.get("旧令版本") or "v1"),
                "签收村组": village,
                "文书状态": str(values.get("文书状态") or "未送达"),
                "送达时刻": str(values.get("送达时刻") or ""),
                "签收人": str(values.get("签收人") or ""),
                "送达外勤": str(values.get("送达外勤") or ""),
                "签据状态": "无签据",
                "凭证编号": "",
                "回传时刻": "",
                "撤回状态": "待办理撤回",
                "补证状态": "不适用",
                "告知状态": "待传达",
                "负责联络员": str(values.get("负责联络员") or values.get("送达外勤") or ""),
                "关联宣传活动": str(values.get("关联宣传活动") or ""),
                "关联宣传活动id": values.get("关联宣传活动id") or 4,
                "最后有效交接": "案件登记，尚未交接",
                "备注说明": str(values.get("备注说明") or ""),
                "signatures": [],
                "receipts": [],
                "followups": [],
                "notices": [],
                "handovers": [],
                "traces": [],
                "rejected_attempts": [],
                "_cross_refs": {},
            }
            # LIST_FIELDS 里同时有「对应旧令号」和「旧令号」，保持两者一致
            case["对应旧令号"] = case["旧令号"]
            rows.append(case)
            self._event(
                case, CHAIN_SYSTEM, "登记村组撤回办理案件",
                str(values.get("登记人") or "工作台"),
                f"新建{village}案件：旧令 {case['旧令号']}（{case['旧令版本']}），解除令 {case['解除令号']}",
            )
            return case, []

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            rows = self._rows()
            row = next((r for r in rows if int(r.get("id", -1)) == int(entry_id)), None)
            if row is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            result = self._dispatch(rows, row, action.strip(), values or {}, remark)
            if result.get("ok"):
                return row, result.get("message", f"{self.ENTITY}已执行「{action}」")
            return None, result.get("message", f"动作「{action}」未生效")

    def _dispatch(
        self,
        rows: list[dict[str, Any]],
        row: dict[str, Any],
        action: str,
        values: dict[str, Any],
        remark: str | None,
    ) -> dict[str, Any]:
        if remark and not values.get("remark"):
            values["remark"] = remark
        kind = row.get("record_type")
        aliases_buzheng = {"提交补证跟进", "申请补证", "补证跟进", "提交旧令到达补证"}
        aliases_gaozhi_submit = {"提交解除告知跟进", "提交告知跟进", "申请解除告知", "告知跟进"}
        aliases_buzheng_done = {
            "补交原村组送达凭条", "补原村组送达凭条", "补交送达凭条",
            "补证确认", "上传原送达凭条",
        }
        aliases_gaozhi_done = {"完成解除告知", "交付新回执", "办理告知", "解除告知完成", "提交解除告知回执"}
        aliases_reopen = {"重新打开", "重新打开宣传待办", "重开待办"}
        aliases_receipt = {"办理撤回回单", "出具撤回回单", "生成撤回回单", "撤回办理", "开具撤回回单"}
        aliases_sign = {"首次签收旧令", "首次送达旧令", "尝试签收旧令", "回传旧签", "旧签回传", "上报签收照片"}
        aliases_late = {"上报迟到旧签", "登记迟到旧签", "迟到旧签回传"}

        if kind == "propaganda_todo":
            todo_kind = normalize_kind(row.get("待办类型"))
            if action in aliases_reopen:
                return self._reopen_todo(rows, row, values)
            if action in aliases_buzheng_done or (action in ("办理", "完成待办") and todo_kind == KIND_BUZHENG):
                return self._complete_buzheng(rows, row, values)
            if action in aliases_gaozhi_done or (action in ("办理", "完成待办") and todo_kind == KIND_GAOZHI):
                return self._complete_gaozhi(rows, row, values)
            if action in aliases_buzheng or action in aliases_gaozhi_submit:
                # 待办行本身即跟进载体：提交类动作在待办上等价于重新激活
                return self._reopen_todo(rows, row, values)
            return {"ok": False, "message": f"动作「{action}」不属于宣传待办可执行范围"}

        if kind == "release_order":
            if action in ("查看解除生效时间", "解除生效时间"):
                return {"ok": True, "message": f"解除令 {row.get('解除令号')} 生效时间 {row.get('解除生效时间')}"}
            return {"ok": False, "message": "解除令为上下文记录，请在对应村组案件或宣传待办上办理动作"}

        # withdraw_case
        case = row
        if action in aliases_late:
            return self.report_late_sign(case, values)
        if action in aliases_sign:
            payload = dict(values)
            payload.setdefault("village", case.get("签收村组"))
            payload.setdefault("return_type", "旧签")
            return self._return_old_sign(rows, self._release(rows), case, payload)
        if action in aliases_receipt:
            return self._issue_receipt(rows, self._release(rows), case, values)
        if action in aliases_buzheng:
            req = dict(values)
            req.setdefault("village", case.get("签收村组"))
            req.setdefault("kind", KIND_BUZHENG)
            req.setdefault("worker", values.get("worker") or case.get("送达外勤"))
            return self._submit_one_followup(rows, self._release(rows), req)
        if action in aliases_gaozhi_submit:
            req = dict(values)
            req.setdefault("village", case.get("签收村组"))
            req.setdefault("kind", KIND_GAOZHI)
            req.setdefault("worker", values.get("worker") or case.get("负责联络员"))
            return self._submit_one_followup(rows, self._release(rows), req)
        if action in aliases_buzheng_done:
            todo = next(
                (t for t in self._case_todos(rows, case) if normalize_kind(t.get("待办类型")) == KIND_BUZHENG),
                None,
            )
            if todo is None:
                return {"ok": False, "message": "该村组尚无补证待办，请先提交补证跟进"}
            return self._complete_buzheng(rows, todo, values)
        if action in aliases_gaozhi_done:
            todo = next(
                (t for t in self._case_todos(rows, case) if normalize_kind(t.get("待办类型")) == KIND_GAOZHI),
                None,
            )
            if todo is None:
                return {"ok": False, "message": "该村组尚无告知待办，请先提交解除告知跟进或出具撤回回单"}
            return self._complete_gaozhi(rows, todo, values)
        if action in aliases_reopen:
            code = values.get("todo_code") or values.get("待办编号")
            if code:
                todo = self._todo(rows, code=code)
                return self._reopen_todo(rows, todo, values) if todo else {"ok": False, "message": f"待办 {code} 不存在"}
            todos = self._case_todos(rows, case)
            if not todos:
                return {"ok": False, "message": "该村组没有关联的宣传待办"}
            last_result = None
            for todo in todos:
                last_result = self._reopen_todo(rows, todo, values)
            return last_result or {"ok": False, "message": "没有可重新打开的宣传待办"}
        return {"ok": False, "message": f"动作「{action}」不属于{self.MODULE}可执行范围"}
