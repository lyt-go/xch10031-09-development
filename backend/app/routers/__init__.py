"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import dashboard, resource, village_withdraw

# 村组撤回办理的专用路由必须在通用资源路由之前注册，
# 否则 /api/village_withdraw/situation 会被 /api/{module}/{entry_id} 匹配。
ROUTERS = [dashboard, village_withdraw, resource]
