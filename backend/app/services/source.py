"""合同来源领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SourceService(BaseModuleService):
    MODULE = "source"
    ENTITY = "合同来源"
    OPERATION_TERM = "启用来源"
    ACTION_HOLD = None
    LIST_FIELDS = ["来源名称", "所属部门", "上传方式", "格式类型", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["来源名称", "所属部门", "上传方式"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"启用来源": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
