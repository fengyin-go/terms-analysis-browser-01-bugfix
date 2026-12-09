"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

AI 固定路径（/api/ai/extraction-runs 等）必须先于通用资源路由注册，
否则 /api/{module}/{entry_id} 会把 extraction-runs 当成 entry_id 解析。
"""
from __future__ import annotations

from app.routers import ai_business
from app.routers import resource

ROUTERS = [ai_business, resource]