"""提取结果领域服务：调用NER风格提取引擎对合同文本进行字段提取。

核心业务链路：
1. 接收合同文本 → 调用 ContractExtractor 逐字段提取
2. 每个字段: 关键词+正则匹配 → 计算置信度
3. 低置信度字段 → 自动创建人工复核记录
4. 记录提取依据(evidence): 关键词命中+正则匹配详情
5. 支持批量提取和字段覆盖率统计
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ExtractService(BaseModuleService):
    MODULE = "extract"
    ENTITY = "提取结果"
    LIST_FIELDS = ["合同编号", "字段名称", "提取值", "置信度", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["合同编号", "字段名称", "提取值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记结果": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def extract_from_document(self, doc_id: str, doc_text: str,
                              threshold: float = 0.3,
                              auto_review: bool = True) -> dict[str, Any]:
        """对合同文本进行全字段提取（核心方法）。

        1. 从 keyword/pattern 模块获取自定义规则
        2. 调用 Extractor 提取所有字段
        3. 持久化提取结果
        4. 低置信度 → 创建人工复核
        5. 记录提取依据 evidence
        """
        from app.ml.extractor import get_extractor
        from app.services.keyword import KeywordService
        from app.services.pattern import PatternService

        extractor = get_extractor()
        kw_svc = KeywordService()
        pt_svc = PatternService()

        # 获取自定义关键词和模式
        custom_keywords = kw_svc.get_active_keywords_map()
        custom_patterns = pt_svc.get_active_patterns_map()

        # 执行提取
        result = extractor.extract(
            text=doc_text,
            custom_keywords=custom_keywords,
            custom_patterns=custom_patterns,
            threshold=threshold,
        )

        # 持久化每条字段的提取结果
        extracted_records = []
        review_created = False
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            for field_name, field_result in result["fields"].items():
                if field_result.get("extracted"):
                    entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
                    record = {
                        "id": entry_id,
                        "合同编号": doc_id,
                        "字段名称": field_name,
                        "提取值": field_result["value"],
                        "置信度": str(field_result["confidence"]),
                        "登记编号": f"EXTR-{doc_id}-{field_name}",
                        "负责人": "AI自动",
                        "生效版本": "v1",
                        "附注": f"关键词命中:{len(field_result.get('keyword_hits', []))} "
                               f"正则匹配:{len(field_result.get('regex_matches', []))}",
                        "is_low_confidence": field_result["is_low_confidence"],
                        "keyword_hits": field_result.get("keyword_hits", []),
                        "regex_matches": field_result.get("regex_matches", []),
                        "status": "已确认" if not field_result["is_low_confidence"] else "草稿",
                        "pending": field_result["is_low_confidence"],
                        "abnormal": False,
                    }
                    rows.append(record)
                    extracted_records.append(record)

        # 记录 evidence
        self._record_evidence(doc_id, result["evidence"])

        # 低置信度 → 自动创建人工复核
        if result["statistics"]["low_confidence"] > 0 and auto_review:
            review_created = True
            self._create_auto_review(doc_id, result)

        return {
            "doc_id": doc_id,
            "statistics": result["statistics"],
            "extracted_records": extracted_records,
            "fields": result["fields"],
            "review_created": review_created,
        }

    def _record_evidence(self, doc_id: str,
                         evidence_list: list[dict[str, Any]]) -> None:
        """记录提取依据。"""
        with store.edit("evidence"):
            rows = store.rows("evidence")
            for ev in evidence_list:
                entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
                rows.append({
                    "id": entry_id,
                    "合同编号": doc_id,
                    "字段名称": ev.get("field", ""),
                    "原文片段": ev.get("content", "")[:100],
                    "匹配方式": ev.get("type", "keyword"),
                    "登记编号": f"EVID-{entry_id:04d}",
                    "负责人": "AI自动",
                    "生效版本": "v1",
                    "附注": f"权重={ev.get('weight', 0)}",
                    "status": "已确认",
                    "pending": False,
                    "abnormal": False,
                })

    def _create_auto_review(self, doc_id: str,
                            result: dict[str, Any]) -> None:
        """低置信度字段自动创建人工复核。"""
        low_fields = [
            (name, r) for name, r in result["fields"].items()
            if r.get("is_low_confidence")
        ]
        if not low_fields:
            return
        with store.edit("review"):
            rows = store.rows("review")
            entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            field_details = "; ".join(
                f"{name}({r['confidence']})" for name, r in low_fields[:3]
            )
            rows.append({
                "id": entry_id,
                "提取编号": f"EXTR-{doc_id}",
                "纠正确认": "",
                "复核人员": "",
                "复核意见": f"AI自动触发: {len(low_fields)}个字段低置信度, "
                          f"字段={field_details}",
                "登记编号": f"REVI-{entry_id:04d}",
                "负责人": "待分配",
                "生效版本": "v1",
                "附注": "需人工复核低置信度字段",
                "status": "草稿",
                "pending": True,
                "abnormal": True,
            })

    def batch_extract_documents(self) -> dict[str, Any]:
        """批量提取：对所有已登记的合同文档执行字段提取。"""
        doc_rows = store.rows("document")
        results = []
        for doc in doc_rows:
            if doc.get("status") == "已确认":
                r = self.extract_from_document(
                    doc_id=str(doc.get("id", "")),
                    doc_text=doc.get("附注", doc.get("文件名称", "")),
                )
                results.append(r)
        return {
            "total_docs": len(doc_rows),
            "extracted": len(results),
            "total_fields_extracted": sum(
                r["statistics"]["extracted"] for r in results
            ),
        }

    def get_extraction_stats(self) -> dict[str, Any]:
        """提取结果统计：按字段统计提取数量和置信度分布。"""
        rows = store.rows(self.MODULE)
        by_field: dict[str, dict[str, Any]] = {}
        for row in rows:
            field = row.get("字段名称", "未知")
            if field not in by_field:
                by_field[field] = {"count": 0, "low_confidence": 0, "total_conf": 0.0}
            by_field[field]["count"] += 1
            if row.get("is_low_confidence"):
                by_field[field]["low_confidence"] += 1
            try:
                by_field[field]["total_conf"] += float(row.get("置信度", 0) or 0)
            except (ValueError, TypeError):
                pass

        for field, stats in by_field.items():
            stats["avg_confidence"] = round(
                stats["total_conf"] / max(stats["count"], 1), 2
            )

        return {
            "total_extractions": len(rows),
            "by_field": by_field,
        }