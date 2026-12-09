"""提取依据领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class EvidenceService(BaseModuleService):
    MODULE = "evidence"
    ENTITY = "提取依据"
    OPERATION_TERM = "确认依据"
    ACTION_HOLD = None
    LIST_FIELDS = ["合同编号", "提取运行号", "字段名称", "原文片段", "匹配方式", "来源草案", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["合同编号", "字段名称", "原文片段"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认依据": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
