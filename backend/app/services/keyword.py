"""关键词库领域服务：管理字段提取所用的关键词规则。

核心业务：
1. 关键词增删改查，带权重和关联字段
2. 获取生效关键词（供 ExtractService 使用）
3. 按字段组织关键词映射
4. 关键词效果分析和优化建议
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class KeywordService(BaseModuleService):
    MODULE = "keyword"
    ENTITY = "关键词库"
    LIST_FIELDS = ["关键词", "关联字段", "触发权重", "匹配模式", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["关键词", "关联字段", "触发权重"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认词库": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def get_active_keywords_map(self) -> dict[str, list[tuple[str, float]]]:
        """获取按字段组织的关键词映射。

        供 ExtractService 在提取时使用。
        返回: {"字段名": [("关键词", 权重), ...]}
        """
        rows = store.rows(self.MODULE)
        result: dict[str, list[tuple[str, float]]] = {}
        for row in rows:
            if row.get("status") != "已确认":
                continue
            field = row.get("关联字段", "")
            kw = row.get("关键词", "")
            try:
                weight = float(row.get("触发权重", "0.5"))
            except (ValueError, TypeError):
                weight = 0.5
            if field and kw:
                if field not in result:
                    result[field] = []
                result[field].append((kw, weight))
        return result

    def add_keyword_for_field(self, field: str, keyword: str,
                              weight: float = 0.8) -> dict[str, Any]:
        """为指定字段添加关键词。"""
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "关键词": keyword,
                "关联字段": field,
                "触发权重": str(weight),
                "匹配模式": "包含匹配",
                "登记编号": f"KYWD-{entry_id:04d}",
                "负责人": "系统管理员",
                "生效版本": "v1",
                "附注": f"手动添加-{field}",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
            }
            rows.append(entry)
            return {"ok": True, "entry": entry}

    def get_keywords_by_field(self, field: str) -> list[dict[str, Any]]:
        """获取指定字段的生效关键词列表。"""
        rows = store.rows(self.MODULE)
        return [
            {"keyword": r["关键词"], "weight": r.get("触发权重", "0.5")}
            for r in rows
            if r.get("status") == "已确认"
            and r.get("关联字段") == field
        ]

    def keyword_effectiveness_report(self) -> dict[str, Any]:
        """关键词效果分析：统计各字段关键词的提取成功率。"""
        rows = store.rows(self.MODULE)
        extract_rows = store.rows("extract")
        by_field: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row.get("status") != "已确认":
                continue
            field = row.get("关联字段", "未知")
            if field not in by_field:
                by_field[field] = {"total_keywords": 0, "fields_extracted": 0}
            by_field[field]["total_keywords"] += 1

        for er in extract_rows:
            field = er.get("字段名称", "")
            if field in by_field:
                by_field[field]["fields_extracted"] += 1

        return {
            "fields": by_field,
            "total_keywords": sum(
                f["total_keywords"] for f in by_field.values()
            ),
        }