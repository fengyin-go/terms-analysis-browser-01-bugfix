"""置信阈值领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ThresholdService(BaseModuleService):
    MODULE = "threshold"
    ENTITY = "置信阈值"
    OPERATION_TERM = "发布阈值"
    ACTION_HOLD = None
    LIST_FIELDS = ["阈值名称", "适用模型", "最低得分", "触发动作", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["阈值名称", "适用模型", "最低得分"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发布阈值": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
