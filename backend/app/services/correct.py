"""纠错记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class CorrectService(BaseModuleService):
    MODULE = "correct"
    ENTITY = "纠错记录"
    OPERATION_TERM = "签收纠错"
    ACTION_HOLD = None
    LIST_FIELDS = ["提取编号", "错误值", "正确值", "纠正人员", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["提取编号", "错误值", "正确值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"签收纠错": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
