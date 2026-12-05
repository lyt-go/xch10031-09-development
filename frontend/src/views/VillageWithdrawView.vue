<template>
  <section class="page vw-page" data-testid="village-withdraw-page">
    <header class="page-head">
      <div>
        <h2>村组撤回办理</h2>
        <p class="page-desc">
          禁火令解除后，按解除令办理对应旧令的村组撤回：分清解除前已经送到的历史签收与仍待收回的文书；
          旧令到达补证与解除告知分别可追查，撤回回单驱动宣传行动的后续传达。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="vw-batch-followups" type="button" :disabled="busy" @click="submitBoth">
          同时提交两位外勤跟进
        </button>
        <button class="btn" data-testid="vw-refresh" type="button" @click="reload">刷新台账</button>
      </div>
    </header>

    <section v-if="situation?.release" class="release-banner" data-testid="release-banner">
      <div class="rb-left">
        <span class="rb-tag">解除令</span>
        <strong class="rb-no" data-testid="release-no">{{ situation?.release?.['解除令号'] }}</strong>
        <span class="rb-old">对应旧令：{{ situation?.release?.['对应旧令号'] }}（{{ situation?.release?.['旧令版本'] }}）</span>
      </div>
      <div class="rb-time">
        <span>解除生效时间 · 村组可见</span>
        <strong data-testid="release-effective-time">{{ situation?.release?.['解除生效时间'] }}</strong>
      </div>
      <div class="rb-org">{{ situation?.release?.['发布机关'] }} · 发布人 {{ situation?.release?.['发布人'] }}</div>
    </section>

    <div class="stat-row">
      <article v-for="item in statCards" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value" :data-testid="`stat-${item.label}`">{{ item.value }}</strong>
      </article>
    </div>

    <p v-if="notice" class="vw-toast" :class="notice.ok ? 'toast-ok' : 'toast-err'" role="status" data-testid="vw-notice">
      {{ notice.text }}
    </p>

    <div class="vw-grid">
      <section class="vw-panel" data-testid="worker-panel">
        <h3>外勤跟进与关联宣传待办</h3>
        <p class="panel-hint">
          迟到的东村14时旧签无法立即核实时，原送达外勤办理「补证」；已领到同村解除传达任务的联络员办理「告知」。
          提交跟进后重新打开各自关联的宣传待办，核对持有人与可办事项。
        </p>
        <div
          v-for="w in situation?.workers ?? []"
          :key="`${w.village}-${w.worker}-${w.todo_code}`"
          class="worker-card"
          :data-testid="`worker-card-${w.worker}`"
        >
          <div class="wc-head">
            <div class="wc-name">
              <strong>{{ w.worker }}</strong>
              <span class="wc-role">{{ w.role }} · {{ w.village }}</span>
            </div>
            <span class="badge" :class="badgeClass(w.todo_kind)" data-testid="worker-kind">{{ w.todo_kind || '无待办' }}</span>
          </div>
          <div class="wc-todo">
            <span>宣传待办：<code :data-testid="`worker-todo-code-${w.worker}`">{{ w.todo_code || '尚未开立' }}</code></span>
            <span class="badge" :class="w.actionable ? 'badge-ok' : 'badge-muted'">{{ w.todo_status || '无待办状态' }}</span>
          </div>
          <div class="wc-perm">
            <span v-if="w.can_supplement_original_receipt" class="perm perm-yes">✓ 原送达外勤，可补原村组送达凭条</span>
            <span v-else class="perm perm-no">解除传达任务持有人，不能用新文书替代原签据</span>
          </div>
          <div class="wc-actions">
            <button class="btn" type="button" :data-testid="`followup-${w.worker}`" :disabled="busy || !w.todo_kind" @click="submitFollowup(w)">
              提交跟进请求
            </button>
            <button class="btn" type="button" :data-testid="`reopen-${w.worker}`" :disabled="busy || !w.todo_code" @click="reopenWorker(w)">
              重新打开宣传待办
            </button>
            <button
              v-if="w.todo_kind === '补证'"
              class="btn primary"
              type="button"
              :data-testid="`supplement-${w.worker}`"
              :disabled="busy"
              @click="openSupplement(w)"
            >
              补交原送达凭条
            </button>
            <button
              v-if="w.todo_kind === '告知'"
              class="btn primary"
              type="button"
              :data-testid="`complete-notice-${w.worker}`"
              :disabled="busy"
              @click="openNotice(w)"
            >
              完成解除告知
            </button>
          </div>
        </div>
      </section>

      <section class="vw-panel" data-testid="desk-panel">
        <h3>禁火令执行席 · 最后有效交接追查</h3>
        <p class="panel-hint">执行席据每个村组最后一次有效交接，追查哪些村组仍要联系。被时间闸门驳回的无效首签不计入有效交接。</p>
        <ul class="desk-list">
          <li
            v-for="v in situation?.desk.villages ?? []"
            :key="v.case_id"
            class="desk-item"
            :class="{ 'desk-need': v.仍需联系 }"
            :data-testid="`desk-village-${v.村组}`"
          >
            <div class="desk-row1">
              <strong>{{ v.村组 }}</strong>
              <span class="badge" :class="v.仍需联系 ? 'badge-warn' : 'badge-ok'">
                {{ v.仍需联系 ? '仍需联系' : '已闭环' }}
              </span>
            </div>
            <div class="desk-line">旧令 {{ v.旧令号 }} {{ v.旧令版本 }}：{{ v.旧令送达 }}</div>
            <div class="desk-line">撤回：{{ v.撤回情况 }}</div>
            <div v-if="v.最后有效交接" class="desk-line desk-last">
              最后有效交接：{{ v.最后有效交接.time }} {{ v.最后有效交接.type }}（{{ v.最后有效交接.actor }}）
            </div>
            <div class="desk-next">下一步：{{ v.下一步 }}</div>
          </li>
        </ul>
        <div class="desk-need-bar" data-testid="desk-need-list">
          仍需联系村组：<strong>{{ situation?.desk.仍需联系村组?.length ? situation?.desk.仍需联系村组.join('、') : '无' }}</strong>
        </div>
      </section>
    </div>

    <section class="vw-panel" data-testid="case-panel">
      <h3>村组撤回台账 · 已送到与仍待收回</h3>
      <div class="table-scroll">
        <table class="data-table vw-table">
          <thead>
            <tr>
              <th>村组 / 状态</th>
              <th>旧令号·版本</th>
              <th>解除生效</th>
              <th>文书状态</th>
              <th>送达时刻 / 签收</th>
              <th>签据·补证</th>
              <th>撤回回单</th>
              <th>告知</th>
              <th>办理动作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in situation?.cases ?? []" :key="c.id" :data-testid="`case-row-${c.签收村组}`">
              <td>
                <strong>{{ c.签收村组 }}</strong>
                <br /><small class="muted">{{ c.status }}</small>
              </td>
              <td>{{ c.旧令号 }}<br /><small class="muted">v{{ c.旧令版本 }}</small></td>
              <td>{{ c.解除生效时间 }}</td>
              <td><span class="badge" :class="c.历史签收 ? 'badge-ok' : 'badge-warn'">{{ c.文书状态 }}</span></td>
              <td>
                <template v-if="c.历史签收">
                  {{ c.历史签收?.['送达时刻'] }}
                  <br /><small class="muted">{{ c.历史签收?.['签收人'] }} · {{ c.历史签收?.['送达外勤'] }}</small>
                </template>
                <span v-else class="muted">未送达</span>
              </td>
              <td>{{ c.签据状态 }}<br /><small class="muted">{{ c.补证状态 }}</small></td>
              <td>
                <code v-if="c.撤回回单" data-testid="case-receipt-no">{{ String(c.撤回回单['撤回单号']) }}</code>
                <span v-else class="muted">—</span>
              </td>
              <td>{{ c.告知状态 }}</td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`return-sign-${c.签收村组}`" @click="openReturn(c)">
                  回传 / 首次签收旧令
                </button>
                <button class="link" type="button" :data-testid="`issue-receipt-${c.签收村组}`" :disabled="busy" @click="issueReceipt(c)">
                  办理撤回回单
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="vw-panel" data-testid="trace-panel">
      <h3>追查链路（补证与告知分别可追查）</h3>
      <div class="trace-tabs" role="tablist">
        <button
          v-for="tab in traceTabs"
          :key="tab.key"
          class="btn trace-tab"
          :class="{ 'tab-active': activeChain === tab.key }"
          type="button"
          role="tab"
          :aria-selected="activeChain === tab.key"
          :data-testid="`trace-tab-${tab.key}`"
          @click="switchChain(tab.key)"
        >
          {{ tab.label }}
        </button>
      </div>
      <ol class="trace-list" data-testid="trace-events">
        <li v-for="ev in traceEvents" :key="`${ev.event_id ?? ''}-${ev.seq ?? ''}-${ev.time}`" class="trace-item" :class="{ 'trace-invalid': ev.valid === false }">
          <span class="trace-time">{{ ev.time }}</span>
          <span class="badge" :class="badgeClass(ev.chain)">{{ ev.chain }}</span>
          <span class="trace-action">{{ ev.action }}</span>
          <span class="trace-actor">{{ ev.actor }}</span>
          <span class="trace-detail">{{ ev.detail }}</span>
        </li>
        <li v-if="!traceEvents.length" class="trace-empty">该链路暂无事件。</li>
      </ol>
    </section>

    <section class="vw-panel" data-testid="generic-ledger-panel">
      <h3>统一工作台动作清单</h3>
      <p class="panel-hint">
        与其他模块共用同一套 <code>/api/village_withdraw</code> 列表与动作接口；按钮沿用工作台约定
        <code>action-&#123;记录id&#125;-&#123;动作名&#125;</code>。需要填写送达时刻、凭条编号等字段的办理，
        请使用上方面板的表单。
      </p>
      <div class="table-scroll">
        <table class="data-table vw-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>记录类型</th>
              <th>对象</th>
              <th>状态</th>
              <th>可执行动作（通用接口）</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in genericRows"
              :key="String(row.id)"
              :data-testid="`row-${row.id}`"
              :data-status="String(row.status)"
            >
              <td>{{ row.id }}</td>
              <td>{{ row['记录类型'] ?? '—' }}</td>
              <td>{{ row['签收村组'] ?? row['待办编号'] ?? row['解除令号'] ?? '—' }}</td>
              <td>{{ row.status }}</td>
              <td class="row-actions">
                <button
                  v-for="action in genericMeta.actions"
                  :key="action"
                  class="link"
                  type="button"
                  :data-testid="`action-${row.id}-${action}`"
                  @click="genericAction(row, action)"
                >
                  {{ action }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <div v-if="modal.open" class="modal-backdrop" data-testid="vw-modal" @click.self="closeModal">
      <form class="modal vw-modal" @submit.prevent="submitModal">
        <h3>{{ modal.title }}</h3>
        <label v-for="f in modal.fields" :key="f.key" class="create-field">
          <span>{{ f.label }}</span>
          <input
            v-model="modal.values[f.key]"
            :data-testid="`modal-field-${f.key}`"
            :placeholder="f.placeholder ?? ''"
          />
        </label>
        <p v-if="modal.error" class="error-text" data-testid="modal-error">{{ modal.error }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="closeModal">取消</button>
          <button class="btn primary" data-testid="modal-submit" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '确认提交' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listEntries, runAction as applyGenericAction } from '@/api/backend-service'
import { moduleMeta } from '@/data/modules'
import type { EntryRow } from '@/data/types'
import {
  completeTodo,
  getSituation,
  getTraces,
  issueReceipt as issueReceiptApi,
  reopenTodo,
  returnDocument,
  submitFollowup as submitFollowupApi,
  submitFollowupBatch,
  type VwCase,
  type VwTraceEvent,
  type VwWorkerCard,
} from '@/api/village-withdraw'

type ChainKey = '补证' | '告知' | '撤回' | '签收'

type ModalKind = 'supplement' | 'notice' | 'return'

type ModalField = { key: string; label: string; placeholder?: string }

type ModalState = {
  open: boolean
  title: string
  kind: ModalKind
  todoCode?: string
  village?: string
  worker?: string
  fields: ModalField[]
  values: Record<string, string>
  error: string
}

const situation = ref<Awaited<ReturnType<typeof getSituation>> | null>(null)
const traceEvents = ref<VwTraceEvent[]>([])
const genericRows = ref<EntryRow[]>([])
const genericMeta = moduleMeta('village_withdraw')
const activeChain = ref<ChainKey>('补证')
const notice = ref<{ text: string; ok: boolean } | null>(null)
const busy = ref(false)
let noticeTimer: ReturnType<typeof setTimeout> | undefined

const modal = ref<ModalState>({
  open: false,
  title: '',
  kind: 'supplement',
  fields: [],
  values: {},
  error: '',
})

const traceTabs: Array<{ key: ChainKey; label: string }> = [
  { key: '补证', label: '旧令到达补证链' },
  { key: '告知', label: '解除告知链' },
  { key: '撤回', label: '撤回回单链' },
  { key: '签收', label: '历史签收链' },
]

const statCards = computed(() => {
  const stats = situation.value?.stats ?? {}
  return [
    { label: '村组案件', value: stats['村组总数'] ?? 0 },
    { label: '解除前已签收', value: stats['解除前已签收村组'] ?? 0 },
    { label: '未送达待撤回', value: stats['未送达待撤回村组'] ?? 0 },
    { label: '有效撤回回单', value: stats['有效撤回回单数'] ?? 0 },
    { label: '补证待办', value: stats['待办理补证待办'] ?? 0 },
    { label: '告知待办', value: stats['待办理告知待办'] ?? 0 },
    { label: '仍需联系村组', value: stats['仍需联系村组'] ?? 0 },
  ]
})

function errMsg(error: unknown): string {
  return error instanceof Error ? error.message : '操作失败'
}

function flash(text: string, ok = true) {
  notice.value = { text, ok }
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => {
    notice.value = null
  }, 9000)
}

function badgeClass(chain?: string): string {
  if (chain === '补证') return 'badge-bz'
  if (chain === '告知') return 'badge-gz'
  if (chain === '撤回') return 'badge-cw'
  if (chain === '签收') return 'badge-sign'
  return 'badge-muted'
}

async function loadTraces() {
  try {
    const result = await getTraces(activeChain.value)
    traceEvents.value = result.events
  } catch (error) {
    traceEvents.value = []
    flash(errMsg(error), false)
  }
}

async function loadGenericRows() {
  try {
    const page = await listEntries('village_withdraw')
    genericRows.value = page.items
  } catch {
    genericRows.value = []
  }
}

async function genericAction(row: EntryRow, action: string) {
  busy.value = true
  try {
    const result = await applyGenericAction('village_withdraw', Number(row.id), action)
    flash(result.message, result.ok)
    await Promise.all([reload(), loadGenericRows()])
  } catch (error) {
    flash(errMsg(error), false)
  } finally {
    busy.value = false
  }
}

async function reload() {
  try {
    situation.value = await getSituation()
    await Promise.all([loadTraces(), loadGenericRows()])
  } catch (error) {
    flash(errMsg(error), false)
  }
}

async function switchChain(key: ChainKey) {
  activeChain.value = key
  await loadTraces()
}

function workerCard(village: string, kind: string): VwWorkerCard | undefined {
  return situation.value?.workers.find((w) => w.village === village && w.todo_kind === kind)
}

async function submitBoth() {
  const bz = workerCard('东村', '补证')
  const gz = workerCard('东村', '告知')
  if (!bz || !gz) {
    flash('未找到东村两条线的外勤待办，请先刷新台账', false)
    return
  }
  busy.value = true
  try {
    const result = await submitFollowupBatch([
      {
        village: '东村',
        kind: '补证',
        worker: bz.worker,
        note: '迟到的东村14时旧签照片无法立即核实，提交旧令到达补证跟进',
        time: '2026-12-05 17:05',
      },
      {
        village: '东村',
        kind: '告知',
        worker: gz.worker,
        note: '另一名联络员已领到同村解除传达任务，提交解除告知跟进',
        time: '2026-12-05 17:06',
      },
    ])
    flash(result.message, result.ok)
    await reload()
  } catch (error) {
    flash(errMsg(error), false)
  } finally {
    busy.value = false
  }
}

async function submitFollowup(w: VwWorkerCard) {
  busy.value = true
  try {
    const result = await submitFollowupApi({
      village: w.village,
      kind: w.todo_kind,
      worker: w.worker,
      note: `${w.role}提交${w.todo_kind}跟进请求`,
    })
    flash(result.message, result.ok)
    await reload()
  } catch (error) {
    flash(errMsg(error), false)
  } finally {
    busy.value = false
  }
}

async function reopenWorker(w: VwWorkerCard) {
  if (!w.todo_code) return
  busy.value = true
  try {
    const result = await reopenTodo(w.todo_code, { worker: w.worker })
    flash(result.message, result.ok)
    await reload()
  } catch (error) {
    flash(errMsg(error), false)
  } finally {
    busy.value = false
  }
}

function openSupplement(w: VwWorkerCard) {
  modal.value = {
    open: true,
    title: `补交${w.village}原村组送达凭条（${w.worker}）`,
    kind: 'supplement',
    todoCode: w.todo_code,
    worker: w.worker,
    fields: [
      { key: '凭条编号', label: '原村组送达凭条编号', placeholder: '如 YSPT-DONG-1400-01' },
      { key: '凭条照片', label: '凭条照片 / 凭证编号（可选）', placeholder: '如 YSPT-DONG-1400-PHOTO.jpg' },
      { key: '核对结论', label: '核对结论（可选）', placeholder: '凭条与14:00签收记录、村组台账一致' },
    ],
    values: {
      凭条编号: `YSPT-${w.village}-1400-01`,
      凭条照片: 'YSPT-DONG-1400-PHOTO.jpg',
      核对结论: '',
    },
    error: '',
  }
}

function openNotice(w: VwWorkerCard) {
  const code = w.village === '东村' ? 'DC' : 'XC'
  modal.value = {
    open: true,
    title: `办理${w.village}解除告知并登记新回执（${w.worker}）`,
    kind: 'notice',
    todoCode: w.todo_code,
    worker: w.worker,
    fields: [
      { key: '新回执编号', label: '解除告知新回执编号', placeholder: '如 XH-DC-JF-01' },
      { key: '送达时刻', label: '告知送达时刻', placeholder: 'YYYY-MM-DD HH:MM' },
      { key: 'note', label: '说明（可选）', placeholder: '村组已知晓解除生效时间' },
    ],
    values: {
      新回执编号: `XH-${code}-JF-01`,
      送达时刻: w.village === '东村' ? '2026-12-05 17:50' : '2026-12-05 18:00',
      note: '',
    },
    error: '',
  }
}

function openReturn(c: VwCase) {
  modal.value = {
    open: true,
    title: `${c.签收村组}旧令回传 / 首次签收`,
    kind: 'return',
    village: c.签收村组,
    worker: c.送达外勤 ? String(c.送达外勤) : '',
    fields: [
      { key: 'sign_time', label: '旧令送达时刻（首次签收时间，必须早于解除生效）', placeholder: 'YYYY-MM-DD HH:MM' },
      { key: 'signer', label: '签收人', placeholder: '如 西村村委会值班人' },
      { key: 'voucher_no', label: '凭证 / 照片编号', placeholder: '' },
      { key: 'worker', label: '经办外勤', placeholder: '' },
    ],
    values: {
      sign_time: c.签收村组 === '东村' ? '2026-12-05 14:00' : '2026-12-05 16:00',
      signer: c.签收人 ? String(c.签收人) : '',
      voucher_no: c.凭证编号 ? String(c.凭证编号) : '',
      worker: c.送达外勤 ? String(c.送达外勤) : '',
    },
    error: '',
  }
}

function closeModal() {
  modal.value.open = false
  modal.value.error = ''
}

async function submitModal() {
  const m = modal.value
  m.error = ''
  busy.value = true
  try {
    if (m.kind === 'supplement' && m.todoCode) {
      const result = await completeTodo(m.todoCode, {
        worker: m.worker,
        凭条编号: m.values['凭条编号'],
        凭条照片: m.values['凭条照片'],
        note: m.values['核对结论'],
      })
      if (!result.ok) {
        m.error = result.message
        flash(result.message, false)
        return
      }
      flash(result.message, true)
      m.open = false
    } else if (m.kind === 'notice' && m.todoCode) {
      const result = await completeTodo(m.todoCode, {
        worker: m.worker,
        新回执编号: m.values['新回执编号'],
        送达时刻: m.values['送达时刻'],
        note: m.values.note,
      })
      if (!result.ok) {
        m.error = result.message
        flash(result.message, false)
        return
      }
      flash(result.message, true)
      m.open = false
    } else if (m.kind === 'return') {
      const result = await returnDocument({
        village: m.village,
        return_type: '旧签',
        sign_time: m.values.sign_time,
        signer: m.values.signer,
        voucher_no: m.values.voucher_no,
        worker: m.values.worker,
      })
      if (!result.ok) {
        m.error = result.message
        flash(result.message, false)
        return
      }
      flash(result.message, true)
      m.open = false
    }
    await reload()
  } catch (error) {
    m.error = errMsg(error)
  } finally {
    busy.value = false
  }
}

async function issueReceipt(c: VwCase) {
  busy.value = true
  try {
    const result = await issueReceiptApi({
      village: c.签收村组,
      worker: c.送达外勤 ? String(c.送达外勤) : undefined,
    })
    flash(result.message, result.ok)
    await reload()
  } catch (error) {
    flash(errMsg(error), false)
  } finally {
    busy.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.vw-page {
  --vw-bz: #1d4ed8;
  --vw-gz: #15803d;
  --vw-cw: #b45309;
  --vw-sign: #6d28d9;
}

.release-banner {
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
  background: linear-gradient(120deg, #173c32, #254d40);
  color: #eef6f0;
  border-radius: 12px;
  padding: 16px 20px;
  margin: 4px 0 16px;
}
.rb-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.rb-tag {
  background: #dce9cc;
  color: #163e32;
  font-size: 12px;
  font-weight: 700;
  border-radius: 4px;
  padding: 2px 8px;
}
.rb-no { font-size: 18px; letter-spacing: 0.02em; }
.rb-old { font-size: 13px; color: #cfe0d6; }
.rb-time {
  margin-left: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
  border-left: 1px solid rgb(255 255 255 / 25%);
  padding-left: 18px;
}
.rb-time span { font-size: 12px; color: #cfe0d6; }
.rb-time strong { font: 600 22px/1.3 'IBM Plex Mono', monospace; color: #ffe9b0; }
.rb-org { font-size: 12px; color: #cfe0d6; width: 100%; }

.vw-toast {
  border-radius: 8px;
  padding: 10px 14px;
  font-size: 13px;
  margin: 0 0 14px;
  border: 1px solid var(--border);
  background: #fff;
}
.toast-ok { border-color: #9fc7a8; background: #eef7f0; color: #1c5e34; }
.toast-err { border-color: #e0a39e; background: #fdf1f0; color: #b42318; }

.vw-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
  gap: 16px;
  margin-bottom: 16px;
}
.vw-panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px 18px;
  margin-bottom: 16px;
}
.vw-grid .vw-panel { margin-bottom: 0; }
.vw-panel h3 { margin: 0 0 4px; font-size: 16px; color: #192e27; }
.panel-hint { margin: 0 0 14px; font-size: 12.5px; color: var(--muted); line-height: 1.7; }

.worker-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  margin-bottom: 12px;
  background: #fbfdfb;
}
.worker-card:last-child { margin-bottom: 0; }
.wc-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
.wc-name { display: flex; flex-direction: column; gap: 2px; }
.wc-name strong { font-size: 15px; color: #192e27; }
.wc-role { font-size: 12px; color: var(--muted); }
.wc-todo { display: flex; justify-content: space-between; gap: 10px; align-items: center; margin: 8px 0; font-size: 12.5px; flex-wrap: wrap; }
.wc-todo code { background: #eef3ef; border-radius: 4px; padding: 1px 6px; font-size: 12px; color: #234; }
.wc-perm { font-size: 12.5px; margin-bottom: 10px; }
.perm-yes { color: #15803d; font-weight: 600; }
.perm-no { color: #9a5b12; }
.wc-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.wc-actions .btn { min-height: 34px; padding: 5px 12px; font-size: 13px; }

.badge {
  display: inline-block;
  border-radius: 999px;
  padding: 2px 10px;
  font-size: 12px;
  line-height: 1.6;
  white-space: nowrap;
  background: #eef2f0;
  color: #50665e;
}
.badge-ok { background: #e7f5ec; color: #15803d; }
.badge-warn { background: #fdf3e2; color: #b45309; }
.badge-muted { background: #eef2f0; color: #64748b; }
.badge-bz { background: #e8eefc; color: var(--vw-bz); }
.badge-gz { background: #e7f5ec; color: var(--vw-gz); }
.badge-cw { background: #fdf0e3; color: var(--vw-cw); }
.badge-sign { background: #f1ebfc; color: var(--vw-sign); }

.desk-list { list-style: none; margin: 0 0 12px; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.desk-item { border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; background: #fbfdfb; }
.desk-need { border-color: #e3c48a; background: #fffaf0; }
.desk-row1 { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.desk-row1 strong { font-size: 15px; }
.desk-line { font-size: 12.5px; color: #3f554c; line-height: 1.7; }
.desk-last { color: #192e27; }
.desk-next { font-size: 12.5px; color: #8a5a17; margin-top: 4px; }
.desk-need-bar {
  border-top: 1px dashed var(--border);
  padding-top: 10px;
  font-size: 13px;
  color: #192e27;
}
.desk-need-bar strong { color: #b45309; }

.vw-table small { display: inline-block; margin-top: 2px; }
.muted { color: var(--muted); }

.trace-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.trace-tab { min-height: 34px; padding: 5px 14px; font-size: 13px; }
.tab-active { background: var(--brand); border-color: var(--brand); color: #fff; }
.trace-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.trace-item {
  display: grid;
  grid-template-columns: 132px 56px 1fr auto;
  grid-template-areas: 'time chain action actor' 'time chain detail detail';
  gap: 2px 12px;
  align-items: center;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 12px;
  background: #fbfdfb;
  font-size: 12.5px;
}
.trace-time { grid-area: time; font-family: 'IBM Plex Mono', monospace; color: var(--muted); font-size: 12px; }
.trace-item .badge { grid-area: chain; justify-self: start; }
.trace-action { grid-area: action; font-weight: 600; color: #192e27; }
.trace-actor { grid-area: actor; color: var(--muted); }
.trace-detail { grid-area: detail; color: #3f554c; line-height: 1.6; }
.trace-invalid { border-color: #e0a39e; background: #fdf6f5; }
.trace-empty { color: var(--muted); font-size: 13px; padding: 8px 0; }

.vw-modal { width: min(560px, 100%); }
.vw-modal h3 { margin: 0 0 14px; font-size: 17px; }

@media (max-width: 1080px) {
  .vw-grid { grid-template-columns: 1fr; }
  .rb-time { margin-left: 0; border-left: none; padding-left: 0; }
}
@media (max-width: 720px) {
  .trace-item { grid-template-columns: 1fr; grid-template-areas: 'time' 'chain' 'action' 'actor' 'detail'; gap: 4px; }
}
</style>
