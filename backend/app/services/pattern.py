"""模式规则领域服务：管理字段提取所用的正则表达式规则。

核心业务：
1. 正则规则增删改查，带优先级和目标字段
2. 获取生效模式（供 ExtractService 使用）
3. 按字段组织正则映射
4. 规则冲突检测和优先级管理
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PatternService(BaseModuleService):
    MODULE = "pattern"
    ENTITY = "模式规则"
    LIST_FIELDS = ["规则名称", "正则模式", "目标字段", "优先级", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["规则名称", "正则模式", "目标字段"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认规则": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def get_active_patterns_map(self) -> dict[str, list[str]]:
        """获取按字段组织的正则模式映射。

        供 ExtractService 在提取时使用。
        返回: {"字段名": ["pattern1", "pattern2", ...]}
        """
        rows = store.rows(self.MODULE)
        result: dict[str, list[str]] = {}
        # 按优先级排序
        sorted_rows = sorted(
            [r for r in rows if r.get("status") == "已确认"],
            key=lambda r: int(r.get("优先级", "5") or "5"),
            reverse=True,
        )
        for row in sorted_rows:
            field = row.get("目标字段", "")
            pattern = row.get("正则模式", "")
            if field and pattern:
                if field not in result:
                    result[field] = []
                result[field].append(pattern)
        return result

    def add_pattern(self, name: str, pattern: str,
                    target_field: str, priority: int = 5) -> dict[str, Any]:
        """添加新的正则规则。"""
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "规则名称": name,
                "正则模式": pattern,
                "目标字段": target_field,
                "优先级": str(priority),
                "登记编号": f"PTRN-{entry_id:04d}",
                "负责人": "系统管理员",
                "生效版本": "v1",
                "附注": f"新增规则-{target_field}",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
            }
            rows.append(entry)
            return {"ok": True, "entry": entry}

    def get_patterns_by_field(self, field: str) -> list[dict[str, Any]]:
        """获取指定字段的规则列表。"""
        rows = store.rows(self.MODULE)
        return [
            {
                "name": r["规则名称"],
                "pattern": r["正则模式"],
                "priority": r.get("优先级", "5"),
                "status": r.get("status", ""),
            }
            for r in rows
            if r.get("目标字段") == field
        ]

    def validate_pattern(self, pattern: str, test_text: str) -> dict[str, Any]:
        """验证正则模式在测试文本上的匹配效果。"""
        import re
        try:
            match = re.search(pattern, test_text, re.IGNORECASE)
            if match:
                return {
                    "valid": True,
                    "matched": True,
                    "value": match.group(1) if match.lastindex else match.group(0),
                    "all_groups": [g for g in match.groups() if g],
                }
            return {"valid": True, "matched": False, "value": ""}
        except re.error as e:
            return {"valid": False, "error": str(e)}