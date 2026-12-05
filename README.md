# 林火防控指挥调度系统

瞭望员、巡护队员和指挥长共同管理森林火险监测预警和扑救调度，记录火情信息和队伍部署，核验火险等级后发布禁火令并启动扑救响应。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 瞭望塔登记 | `watchtower_reg` | 塔台档案 | 塔台编号、所在林区、经纬坐标 |
| 火险等级 | `fire_risk` | 等级评估 | 评估区域、气象因素、植被干燥度 |
| 巡护队伍 | `patrol_team` | 队伍档案 | 队伍编号、所属林区、队伍人数 |
| 值守记录 | `duty_watch` | 值班日志 | 值班人员、值守塔台、班次时段 |
| 火情报告 | `fire_report` | 火情档案 | 发现时间、火点位置、火势描述 |
| 扑救调度 | `dispatch_order` | 调度指令 | 关联火情、调度队伍、调度人数 |
| 隔离带开设 | `fireline_build` | 开设记录 | 关联火情、开设位置、隔离带宽度 |
| 装备使用 | `equipment_use` | 装备档案 | 装备名称、装备类型、存放地点 |
| 航空巡护 | `aerial_patrol` | 飞行任务 | 任务编号、巡护区域、飞行路线 |
| 禁火令发布 | `fireban_issue` | 禁火令 | 令号、发布区域、禁止行为 |
| 村组撤回办理 | `village_withdraw` | 村组撤回办理单 | 解除令号、解除生效时间、旧令号/版本、签收村组、送达时刻、撤回回单、补证/告知待办 |
| 培训演练 | `training_exercise` | 演练记录 | 演练名称、演练类型、参与单位 |
| 气象站监测 | `weather_station` | 气象数据 | 监测站点、气温、风速 |
| 过火评估 | `burn_area` | 评估档案 | 关联火情、过火面积、林木损失 |
| 灾后恢复 | `rehab_plan` | 恢复方案 | 关联火情、恢复区域、恢复措施 |
| 宣传行动 | `propaganda_camp` | 宣传活动 | 活动主题、宣传方式、覆盖村组 |
| 违规记录 | `violate_record` | 查处档案 | 违规行为、违规地点、违规人员 |
| 志愿者队伍 | `volunteer_team` | 志愿档案 | 队伍名称、负责人、队伍人数 |
| 经费支出 | `fund_expend` | 经费台账 | 支出项目、资金来源、预算金额 |

## 村组撤回办理（禁火令解除后的撤回闭环）

禁火令解除后，`village_withdraw` 模块按「解除令 → 村组 × 旧令版本」办理撤回，
把文书分成两类留痕：

- **解除前已送达**：保存旧令号、送达时刻、签收村组，形成不可被后送新文书替代的
  历史签收；线下签收照片迟到只改变「核实状态」，不改变送达时刻效力。
- **解除时仍未送达**：出具与解除令对应的**撤回回单**（`CHE-...`），宣传行动凭回单
  开立/推进村组的解除告知（新回执）后续传达。

两条跟进链路独立建待办、独立事件流，可分别追查：

- **补证链**：迟到旧签无法立即核实时，旧令原送达外勤提交补证跟进，并由其补交
  「原村组送达凭条」确认原签据；解除传达联络员不能用解除新文书替代原签据。
- **告知链**：另一名联络员持有同村解除传达任务，办理「解除告知」并登记新回执，
  记录村组可见的解除生效时间。

关键不变量（服务层强制）：

1. 旧令**首次签收**的送达时刻必须早于解除生效时间；解除后未送达旧令的首次签收
   一律驳回（`reason=AFTER_RELEASE`），只留驳回审计，不生成历史签收。
2. 同一村组 + 同一旧令版本的重复回传幂等：只保留一份有效撤回回单或一次历史签收；
   同村组同版本重复登记案件也会收敛到既有案件。
3. 禁火令执行席 `/api/village_withdraw/desk` 按每个村组**最后一次有效交接**
   （被驳回的无效首签不计）给出 `仍需联系村组` 与下一步。

场景种子（`seed.py`，全新数据库生效）：解除令 `解除令-2026-1205-01` 于
`2026-12-05 15:00` 生效；东村旧令 `禁火令-2026-1205` 于 `14:00` 由周老树签收、
外勤林守东送达，签收照片 `16:40` 迟到（待补证）；联络员苏明达持有东村告知待办
`XCTD-20261205-DC-GZ`；西村（外勤韩登山）解除前未送达。宣传行动 #4
「禁火令解除·东村西村撤回传达」关联两条线。

专用接口（通用资源接口 `/api/village_withdraw` 的列表/登记/动作同样可用，
动作支持 `values` 携带业务字段；`village_recall`、`withdraw_receipt` 等
别名 key 分派到同一服务）：

```text
GET  /api/village_withdraw/situation            # 情境看板：解除令、村组台账、外勤待办、执行席
GET  /api/village_withdraw/desk                 # 执行席最后有效交接与仍需联系村组
GET  /api/village_withdraw/traces?chain=补证|告知|撤回|签收&village=&worker=
POST /api/village_withdraw/follow-ups           # 单条 {village,kind,worker} 或批量 {requests:[...]}
POST /api/village_withdraw/returns              # 旧签回传/首次签收（含时间闸门与幂等）
POST /api/village_withdraw/receipts             # 办理撤回回单（幂等，并驱动西村式告知待办）
POST /api/village_withdraw/todos/{code}/reopen  # 重新打开关联宣传待办
POST /api/village_withdraw/todos/{code}/complete# 补证交凭条 / 告知交新回执（按持有人鉴权）
```

前端入口为侧边栏「村组撤回办理」（路由 `/village_withdraw`，独立工作流视图
`frontend/src/views/VillageWithdrawView.vue`）。

端到端验收剧本（自建临时 SQLite、自动起停 uvicorn，覆盖并发提交、越权补凭条、
西村解除后首签驳回、幂等回单、双链追查、别名路由与执行席清单）：

```bash
cd /workspace
backend/.venv/bin/python scripts/verify_village_withdraw.py
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
