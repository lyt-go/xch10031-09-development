/** 村组撤回办理专用接口封装：情境看板、追查链、跟进/回单/待办动作。 */
import { request } from './client'

export type VwTraceEvent = {
  event_id?: string
  seq?: number
  time: string
  chain: string
  action: string
  actor: string
  village: string
  ref?: string
  detail: string
  valid?: boolean
}

export type VwTodo = {
  id: number
  待办编号: string
  待办类型: string
  待办标题: string
  村组: string
  负责外勤: string
  外勤角色?: string
  办理状态: string
  status: string
  可办理: boolean
  重新打开次数: number
  关联案件id: number
  关联宣传活动id?: number
  宣传活动?: string
  解除生效时间?: string
  trace?: VwTraceEvent[]
}

export type VwWorkerCard = {
  worker: string
  role: string
  village: string
  case_id: number
  todo_code?: string
  todo_id?: number
  todo_kind: string
  todo_status?: string
  actionable: boolean
  is_original_courier: boolean
  can_supplement_original_receipt: boolean
}

export type VwCase = {
  id: number
  status: string
  签收村组: string
  解除令号?: string
  解除生效时间?: string
  旧令号?: string
  旧令版本?: string
  文书状态?: string
  送达时刻?: string
  签收人?: string
  送达外勤?: string
  签据状态?: string
  凭证编号?: string
  补证状态?: string
  告知状态?: string
  负责联络员?: string
  撤回单号?: string
  撤回状态?: string
  关联宣传活动?: string
  备注说明?: string
  signatures: Record<string, unknown>[]
  receipts: Record<string, unknown>[]
  followups: Record<string, unknown>[]
  notices: Record<string, unknown>[]
  handovers: Record<string, unknown>[]
  rejected_attempts: Record<string, unknown>[]
  todos: VwTodo[]
  历史签收?: Record<string, unknown> | null
  撤回回单?: Record<string, unknown> | null
  最后有效交接?: (VwTraceEvent & { handover_id?: string; type?: string }) | null
  仍需联系: boolean
}

export type VwDeskVillage = {
  case_id: number
  村组: string
  旧令号: string
  旧令版本: string
  解除令号: string
  解除生效时间: string
  旧令送达: string
  历史签收: Record<string, unknown> | null
  撤回回单: Record<string, unknown> | null
  撤回情况: string
  补证状态: string
  告知状态: string
  告知记录: Record<string, unknown> | null
  最后有效交接: (VwTraceEvent & { handover_id?: string; type?: string }) | null
  最后有效交接时刻?: string
  仍需联系: boolean
  下一步: string
}

export type VwSituation = {
  ok: boolean
  release: Record<string, string> | null
  cases: VwCase[]
  todos: VwTodo[]
  workers: VwWorkerCard[]
  desk: { release: Record<string, string> | null; villages: VwDeskVillage[]; 仍需联系村组: string[] }
  stats: Record<string, number>
  rules: Record<string, string>
}

export type VwActionResult = {
  ok: boolean
  message: string
  reason?: string
  idempotent?: boolean
  [key: string]: unknown
}

async function readJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const body = await response.json()
      detail = body?.message ?? detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

function post<T>(path: string, body: Record<string, unknown>): Promise<T> {
  return readJson<T>(path, { method: 'POST', body: JSON.stringify(body) })
}

export function getSituation(): Promise<VwSituation> {
  return readJson<VwSituation>('/api/village_withdraw/situation')
}

export function getDesk(): Promise<VwSituation['desk']> {
  return readJson<{ ok: boolean } & VwSituation['desk']>('/api/village_withdraw/desk')
}

export function getTraces(chain?: string): Promise<{
  ok: boolean
  events: VwTraceEvent[]
  chains: Record<string, VwTraceEvent[]>
  total: number
}> {
  const query = chain ? `?chain=${encodeURIComponent(chain)}` : ''
  return readJson(`/api/village_withdraw/traces${query}`)
}

export function submitFollowup(body: {
  village: string
  kind: string
  worker: string
  note?: string
  time?: string
}): Promise<VwActionResult> {
  return post('/api/village_withdraw/follow-ups', body)
}

export function submitFollowupBatch(
  requests: Array<{ village: string; kind: string; worker: string; note?: string; time?: string }>,
): Promise<VwActionResult & { results: VwActionResult[] }> {
  return post('/api/village_withdraw/follow-ups', { requests })
}

export function returnDocument(body: Record<string, unknown>): Promise<VwActionResult> {
  return post('/api/village_withdraw/returns', body)
}

export function issueReceipt(body: Record<string, unknown>): Promise<VwActionResult> {
  return post('/api/village_withdraw/receipts', body)
}

export function reopenTodo(todoCode: string, values: Record<string, unknown> = {}): Promise<VwActionResult> {
  return post(`/api/village_withdraw/todos/${encodeURIComponent(todoCode)}/reopen`, { values })
}

export function completeTodo(todoCode: string, values: Record<string, unknown>): Promise<VwActionResult> {
  return post(`/api/village_withdraw/todos/${encodeURIComponent(todoCode)}/complete`, { values })
}
