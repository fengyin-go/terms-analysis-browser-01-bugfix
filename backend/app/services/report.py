"""提取报告领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ReportService(BaseModuleService):
    MODULE = "report"
    ENTITY = "提取报告"
    OPERATION_TERM = "生成报告"
    ACTION_HOLD = None
    LIST_FIELDS = ["报告日期", "合同数量", "字段覆盖", "准确率", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["报告日期", "合同数量", "字段覆盖"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"生成报告": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
