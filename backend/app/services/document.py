"""合同登记领域服务：管理合同文档的登记和要素提取触发。

核心业务：
1. 合同文档登记和管理
2. 登记后自动触发要素提取
3. 文档列表和状态跟踪
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class DocumentService(BaseModuleService):
    MODULE = "document"
    ENTITY = "合同登记"
    LIST_FIELDS = ["文件名称", "文件编号", "签署日期", "页数", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["文件名称", "文件编号", "签署日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记合同": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def register_and_extract(self, values: dict[str, Any]) -> dict[str, Any]:
        """登记合同并自动触发要素提取。

        一条API完成：合同登记 → 字段提取 → 低置信度复核创建
        """
        entry, missing = self.create_entry(values)
        if not entry:
            return {"ok": False, "missing": missing}

        # 自动触发提取
        doc_text = values.get("附注", "")
        if not doc_text:
            doc_text = values.get("文件名称", "")

        from app.services.extract import ExtractService
        extract_svc = ExtractService()
        extract_result = extract_svc.extract_from_document(
            doc_id=str(entry["id"]),
            doc_text=doc_text,
        )

        return {
            "ok": True,
            "document": entry,
            "extraction": extract_result,
        }

    def get_documents_needing_extraction(self) -> list[dict[str, Any]]:
        """获取待提取的合同文档列表。"""
        rows = store.rows(self.MODULE)
        return [
            r for r in rows
            if r.get("status") == "已确认" and not self._has_extraction(r["id"])
        ]

    def _has_extraction(self, doc_id: int) -> bool:
        """检查文档是否已有提取结果。"""
        extract_rows = store.rows("extract")
        doc_id_str = str(doc_id)
        return any(
            r.get("合同编号") == doc_id_str for r in extract_rows
        )