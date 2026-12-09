"""提取结果领域服务：调用NER风格提取引擎对合同文本进行字段提取。

核心业务链路：
1. 接收合同文本 → 调用 ContractExtractor 逐字段提取
2. 每个字段: 关键词+正则匹配 → 计算置信度
3. 低置信度字段 → 自动创建人工复核记录
4. 记录提取依据(evidence): 关键词命中+正则匹配详情
5. 支持批量提取和字段覆盖率统计

并发与草案隔离：
- 每次提取生成全局唯一的提取运行编号（run_no），提取结果、提取依据、复核记录
  都携带该编号，旧请求晚回来也只会落到自己的运行记录上，不会写进新合同。
- 同一合同编号允许存在多份草案（多次提取），每份草案的来源文本与字段证据独立保存。
- 同一合同同字段出现互相冲突的已确认值时，新草案该字段保持待确认，禁止直接确认。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _next_id(rows: list[dict[str, Any]]) -> int:
    """在当前事务的行集合上取下一个自增 id，避免循环外预取造成的撞号。"""
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


class ExtractService(BaseModuleService):
    MODULE = "extract"
    ENTITY = "提取结果"
    LIST_FIELDS = ["合同编号", "提取运行号", "字段名称", "提取值", "置信度", "来源草案", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["合同编号", "字段名称", "提取值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记结果": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # 金额类字段在同合同多草案值冲突时一律不得自动/人工标记为已确认。
    AMOUNT_FIELDS = ("合同金额",)

    def _next_run_no(self) -> int:
        """分配全局唯一的提取运行编号（跨模块读取当前最大编号）。"""
        existing = [0]
        for module in ("extract", "review", "evidence"):
            existing.extend(
                int(row.get("提取运行号", 0) or 0) for row in store.rows(module)
            )
        return max(existing) + 1

    def _confirmed_conflict(self, doc_id: str, field_name: str,
                            value: str) -> dict[str, Any] | None:
        """查找同一合同同字段下与本次值冲突的已确认来源（草案）。"""
        return self._find_conflict(doc_id, field_name, value, only_confirmed=True)

    def _amount_conflict(self, doc_id: str, field_name: str,
                         value: str) -> dict[str, Any] | None:
        """金额冲突要把同一合同下任何状态的不同值草案都视为冲突来源。

        这样第二份草案出现新金额时，第一份已确认金额也会被一并锁定。
        """
        return self._find_conflict(doc_id, field_name, value, only_confirmed=False)

    def _find_conflict(self, doc_id: str, field_name: str, value: str,
                       only_confirmed: bool) -> dict[str, Any] | None:
        target = str(value or "").strip()
        for row in store.rows(self.MODULE):
            if row.get("合同编号") != doc_id or row.get("字段名称") != field_name:
                continue
            if only_confirmed and row.get("status") != "已确认":
                continue
            other = str(row.get("提取值", "")).strip()
            if other and other != target:
                return row
        return None

    def extract_from_document(self, doc_id: str, doc_text: str,
                              threshold: float = 0.3,
                              auto_review: bool = True) -> dict[str, Any]:
        """对合同文本进行全字段提取（核心方法）。

        1. 从 keyword/pattern 模块获取自定义规则
        2. 调用 Extractor 提取所有字段
        3. 持久化提取结果（每条记录绑定唯一提取运行号与来源草案）
        4. 低置信度/冲突字段 → 创建逐字段人工复核
        5. 记录提取依据 evidence（绑定同一运行号与原文片段）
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

        # 执行提取（纯函数，不写共享状态，并发请求互不污染）
        result = extractor.extract(
            text=doc_text,
            custom_keywords=custom_keywords,
            custom_patterns=custom_patterns,
            threshold=threshold,
        )

        run_no = self._next_run_no()
        source_text = doc_text[:1000]

        # 持久化每条字段的提取结果
        extracted_records: list[dict[str, Any]] = []
        field_reviews: list[dict[str, Any]] = []
        relocked_runs: set[int] = set()
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            for field_name, field_result in result["fields"].items():
                if not field_result.get("extracted"):
                    continue
                is_amount = field_name in self.AMOUNT_FIELDS
                # 金额看全部状态的不同值（含已确认草案）；其余字段只看已确认值。
                conflict = (
                    self._amount_conflict(doc_id, field_name, field_result["value"])
                    if is_amount
                    else self._confirmed_conflict(doc_id, field_name, field_result["value"])
                )
                low_confidence = bool(field_result["is_low_confidence"])
                # 金额冲突：任何一份草案的金额都不能标记为已确认。
                held_by_conflict = bool(conflict) and is_amount
                auto_confirmed = (
                    not low_confidence and not held_by_conflict and conflict is None
                )
                entry_id = _next_id(rows)
                record = {
                    "id": entry_id,
                    "合同编号": doc_id,
                    "字段名称": field_name,
                    "提取值": field_result["value"],
                    "置信度": str(field_result["confidence"]),
                    "登记编号": f"EXTR-R{run_no:04d}-{entry_id}",
                    "负责人": "AI自动",
                    "生效版本": f"r{run_no}",
                    "附注": f"关键词命中:{len(field_result.get('keyword_hits', []))} "
                           f"正则匹配:{len(field_result.get('regex_matches', []))}",
                    "is_low_confidence": low_confidence,
                    "keyword_hits": field_result.get("keyword_hits", []),
                    "regex_matches": field_result.get("regex_matches", []),
                    # —— 并发/草案隔离所需的来源与运行信息 ——
                    "提取运行号": run_no,
                    "来源文本": source_text,
                    "来源草案": f"草案R{run_no}",
                    "冲突来源": conflict["登记编号"] if conflict else "",
                    "status": "已确认" if auto_confirmed else "待确认",
                    "pending": not auto_confirmed,
                    "abnormal": bool(low_confidence or held_by_conflict),
                }
                rows.append(record)
                extracted_records.append(record)
                if not auto_confirmed:
                    field_reviews.append(
                        self._build_field_review(
                            record, field_result, conflict, held_by_conflict
                        )
                    )

                # 金额冲突：把同合同同字段的旧草案金额一并回退为待确认并锁定，
                # 保证任何一份草案的金额都不会停留在「已确认」。
                if held_by_conflict:
                    relocked = self._relock_prior_amounts(
                        rows, doc_id, field_name, record, field_reviews
                    )
                    relocked_runs.update(relocked)

        # 记录 evidence（与本次提取同一个运行号）
        self._record_evidence(run_no, doc_id, result["evidence"])

        # 待确认字段 → 逐字段创建人工复核（每个字段一条，绑定运行号；
        # 旧草案被回退锁定时也补建/复用其金额复核，去重保证重提只记一次）
        review_created = False
        review_items: list[dict[str, Any]] = []
        if field_reviews and auto_review:
            review_created = True
            review_items = self._create_field_reviews(
                run_no, doc_id, field_reviews, extra_runs=relocked_runs
            )

        return {
            "doc_id": doc_id,
            "run_no": run_no,
            "statistics": result["statistics"],
            "extracted_records": extracted_records,
            "fields": result["fields"],
            "review_created": review_created,
            # 结构化复核条目：前端不再依赖两个数组按下标对齐，避免旧运行补建时错位。
            "review_items": review_items,
            "review_ids": [item["review_id"] for item in review_items],
            "pending_fields": [item["field_name"] for item in review_items],
        }

    def _build_field_review(self, record: dict[str, Any],
                            field_result: dict[str, Any] | None,
                            conflict: dict[str, Any] | None,
                            held_by_conflict: bool) -> dict[str, Any]:
        """构造一条逐字段复核数据（不直接写库）。"""
        evidence_text = ""
        if field_result is not None:
            for hit in field_result.get("keyword_hits", [])[:2]:
                evidence_text += f"关键词:{hit.get('keyword', '')} "
            for match in field_result.get("regex_matches", [])[:2]:
                evidence_text += f"正则:{match.get('matched_value', '')} "
        else:
            evidence_text = f"存量草案金额复核; 提取值={record.get('提取值', '')}"
        note_parts = [f"AI自动触发: 字段={record['字段名称']}"]
        if field_result is not None and field_result.get("is_low_confidence"):
            note_parts.append(f"低置信度({field_result.get('confidence')})")
        if conflict:
            note_parts.append(
                f"与已确认来源 {conflict.get('登记编号', '')} 的值 "
                f"「{conflict.get('提取值', '')}」冲突"
            )
        if held_by_conflict:
            note_parts.append("金额冲突，按规则任何金额均不得确认，留待人工核定")
        return {
            "合同编号": record["合同编号"],
            "字段名称": record["字段名称"],
            "提取值": record["提取值"],
            "置信度": record.get("置信度", ""),
            "提取编号": record["登记编号"],
            "提取运行号": record["提取运行号"],
            "来源草案": record.get("来源草案", f"草案R{record['提取运行号']}"),
            "来源文本": record.get("来源文本", ""),
            "字段证据": evidence_text.strip(),
            "冲突来源": record.get("冲突来源", "") or (conflict["登记编号"] if conflict else ""),
            "金额锁定": held_by_conflict,
            "复核意见": "；".join(note_parts),
        }

    def _relock_prior_amounts(self, rows: list[dict[str, Any]], doc_id: str,
                              field_name: str, new_record: dict[str, Any],
                              field_reviews: list[dict[str, Any]]) -> set[int]:
        """金额冲突时回退旧草案的已确认金额并补建锁定复核。

        返回受影响的旧运行号集合（用于复核落库时按运行号去重）。
        """
        affected_runs: set[int] = set()
        new_value = str(new_record.get("提取值", "")).strip()
        for row in rows:
            if (
                row.get("合同编号") == doc_id
                and row.get("字段名称") == field_name
                and row.get("id") != new_record.get("id")
                and str(row.get("提取值", "")).strip()
                and str(row.get("提取值", "")).strip() != new_value
            ):
                row["status"] = "待确认"
                row["pending"] = True
                row["abnormal"] = True
                row["冲突来源"] = new_record["登记编号"]
                if "金额冲突已锁定" not in str(row.get("附注", "")):
                    row["附注"] = f"{row.get('附注', '')}; 金额冲突已锁定".strip("; ")
                affected_runs.add(row.get("提取运行号"))
                field_reviews.append(
                    self._build_field_review(row, None, new_record, True)
                )
        return affected_runs

    def _create_field_reviews(self, run_no: int, doc_id: str,
                              field_reviews: list[dict[str, Any]],
                              extra_runs: set[int] | None = None) -> list[dict[str, Any]]:
        """逐字段落库人工复核记录；同运行同字段已存在则复用，保证重提只记一次。

        field_reviews 中可能包含被回退锁定的旧运行号条目，按各条目自带运行号去重，
        不会把旧合同的待核项写到新合同运行下。返回结构化条目，前端无需按下标对齐。
        """
        created: list[dict[str, Any]] = []
        seen: set[tuple[Any, Any, Any]] = set()
        with store.edit("review"):
            rows = store.rows("review")
            for item in field_reviews:
                item_run = item.get("提取运行号", run_no)
                item_doc = item.get("合同编号", doc_id)
                dedup_key = (item_run, item_doc, item["字段名称"])
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                existing = next(
                    (row for row in rows
                     if row.get("提取运行号") == item_run
                     and row.get("合同编号") == item_doc
                     and row.get("字段名称") == item["字段名称"]),
                    None,
                )
                if existing is not None:
                    # 存量复核若此前未锁定（如旧金额曾被确认），补上锁定与冲突来源。
                    if item.get("金额锁定"):
                        existing["金额锁定"] = True
                        existing["冲突来源"] = item.get("冲突来源", existing.get("冲突来源", ""))
                        existing["status"] = "待确认"
                        existing["pending"] = True
                        existing["abnormal"] = True
                    created.append(self._review_item(existing, item))
                    continue
                entry_id = _next_id(rows)
                new_row = {
                    "id": entry_id,
                    "合同编号": item_doc,
                    "字段名称": item["字段名称"],
                    "提取编号": item["提取编号"],
                    "提取运行号": item_run,
                    "来源草案": item["来源草案"],
                    "来源文本": item["来源文本"],
                    "字段证据": item["字段证据"],
                    "冲突来源": item["冲突来源"],
                    "金额锁定": item["金额锁定"],
                    "纠正确认": "",
                    "复核人员": "",
                    "复核意见": item["复核意见"],
                    "登记编号": f"REVI-{entry_id:04d}",
                    "负责人": "待分配",
                    "生效版本": f"r{item_run}",
                    "附注": "需人工逐字段复核",
                    "status": "草稿",
                    "pending": True,
                    "abnormal": True,
                }
                rows.append(new_row)
                created.append(self._review_item(new_row, item))
        return created

    @staticmethod
    def _review_item(row: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
        """面板复核卡片所需的结构化字段（每条自带 id、字段、证据与锁定标记）。"""
        return {
            "review_id": row["id"],
            "field_name": row.get("字段名称", source.get("字段名称", "")),
            "extract_code": row.get("提取编号", ""),
            "run_no": row.get("提取运行号"),
            "doc_id": row.get("合同编号", ""),
            "source_draft": row.get("来源草案", ""),
            "evidence": row.get("字段证据", ""),
            "value": source.get("提取值", ""),
            "confidence": source.get("置信度", ""),
            "amount_locked": bool(row.get("金额锁定")),
            "conflict_source": row.get("冲突来源", ""),
        }

    def _record_evidence(self, run_no: int, doc_id: str,
                         evidence_list: list[dict[str, Any]]) -> None:
        """记录提取依据，绑定本次提取运行号与来源原文片段。"""
        with store.edit("evidence"):
            rows = store.rows("evidence")
            for ev in evidence_list:
                entry_id = _next_id(rows)
                rows.append({
                    "id": entry_id,
                    "合同编号": doc_id,
                    "字段名称": ev.get("field", ""),
                    "原文片段": ev.get("content", "")[:100],
                    "匹配方式": ev.get("type", "keyword"),
                    "登记编号": f"EVID-R{run_no:04d}-{entry_id}",
                    "提取运行号": run_no,
                    "来源草案": f"草案R{run_no}",
                    "负责人": "AI自动",
                    "生效版本": f"r{run_no}",
                    "附注": f"权重={ev.get('weight', 0)}",
                    "status": "已确认",
                    "pending": False,
                    "abnormal": False,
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
