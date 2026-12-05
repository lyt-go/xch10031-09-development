import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import FireControlDashboard from '@/views/FireControlDashboard.vue'
import VillageWithdrawView from '@/views/VillageWithdrawView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/dashboard', name: 'dashboard', component: FireControlDashboard },
    { path: '/village_withdraw', name: 'village-withdraw', component: VillageWithdrawView },
    // 模块 key 的常见别名同样进入村组撤回办理专页（数据与接口均指向 canonical 模块）
    { path: '/village_recall', name: 'village-recall', component: VillageWithdrawView },
    { path: '/village_withdrawal', name: 'village-withdrawal', component: VillageWithdrawView },
    { path: '/withdraw_receipt', name: 'withdraw-receipt', component: VillageWithdrawView },
    { path: '/group_withdraw', name: 'group-withdraw', component: VillageWithdrawView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
