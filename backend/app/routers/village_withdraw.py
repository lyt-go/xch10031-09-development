"""村组撤回办理专用接口：情境看板、两条追查链、执行席交接台账与场景动作。

通用资源接口 ``/api/village_withdraw`` 仍可列表/登记/走动作分派；
本路由提供面向「解除撤回场景」的显式契约，路径在资源路由之前注册，
避免 ``/api/{module}/{entry_id}`` 的整数路径抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import service_for

router = APIRouter(prefix="/api/village_withdraw", tags=["村组撤回办理"])

service = service_for("village_withdraw")


class FollowupRequest(BaseModel):
    village: str | None = None
    kind: str | None = None  # 补证 / 告知
    worker: str | None = None
    worker_role: str | None = None
    note: str | None = None
    time: str | None = None
    requests: list[dict[str, Any]] | None = None


class TodoBody(BaseModel):
    action: str | None = None
    remark: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)


class ReturnBody(BaseModel):
    village: str
    return_type: str = "旧签"  # 旧签 / 撤回回单
    old_order_no: str | None = None
    version: str | None = None
    sign_time: str | None = None
    signer: str | None = None
    voucher_no: str | None = None
    photo: str | None = None
    worker: str | None = None
    time: str | None = None
    first_sign: bool = True


class ReceiptBody(BaseModel):
    village: str
    worker: str | None = None
    copies: int = 1
    time: str | None = None
    remark: str | None = None


@router.get("/situation")
def get_situation() -> dict[str, Any]:
    """完整情境：解除令生效时间、村组台账、两位外勤待办、执行席追查结果。"""
    return service.situation()


@router.get("/desk")
def get_desk() -> dict[str, Any]:
    """禁火令执行席：按每个村组最后一次有效交接列出仍需联系的村组。"""
    return service.desk()


@router.get("/traces")
def get_traces(
    chain: str | None = None,
    village: str | None = None,
    worker: str | None = None,
) -> dict[str, Any]:
    """补证链 / 告知链（及签收、撤回链）分别可追查的事件流。"""
    return service.traces(chain=chain, village=village, worker=worker)


@router.post("/follow-ups")
def submit_followups(body: FollowupRequest) -> dict[str, Any]:
    """提交一位或同时提交两位外勤的跟进请求（补证 / 告知）。"""
    return service.submit_followups(body.model_dump(exclude_none=True))


@router.post("/returns")
def return_document(body: ReturnBody) -> dict[str, Any]:
    """文书回传：迟到旧签登记、解除后首次签收时间闸门、重复回传幂等。"""
    return service.return_document(body.model_dump(exclude_none=True))


@router.post("/receipts")
def issue_receipt(body: ReceiptBody) -> dict[str, Any]:
    """为解除生效时未送达的村组办理有效撤回回单（同村组同版本幂等）。"""
    return service.issue_receipt(body.model_dump(exclude_none=True))


@router.post("/todos/{todo_code}/reopen")
def reopen_todo(todo_code: str, body: TodoBody | None = None) -> dict[str, Any]:
    """重新打开外勤各自关联的宣传待办。"""
    values = dict((body.values if body else {}) or {})
    if body and body.remark:
        values.setdefault("remark", body.remark)
    return service.reopen_todo_code(todo_code, values)


@router.post("/todos/{todo_code}/complete")
def complete_todo(todo_code: str, body: TodoBody | None = None) -> dict[str, Any]:
    """办理待办：补证线补交原村组送达凭条；告知线完成解除告知并登记新回执。"""
    values = dict((body.values if body else {}) or {})
    if body and body.remark:
        values.setdefault("remark", body.remark)
    return service.complete_todo_code(todo_code, values)
