"""审核交接领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class HandoverService(BaseModuleService):
    MODULE = "handover"
    ENTITY = "审核交接"
    OPERATION_TERM = "完成交接"
    ACTION_HOLD = None
    LIST_FIELDS = ["当前批次", "接班人员", "移交说明", "交接时刻", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["当前批次", "接班人员", "移交说明"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"完成交接": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
