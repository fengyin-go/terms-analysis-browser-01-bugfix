"""人工复核领域服务：处理低置信度字段提取的人工复核流程。

核心业务：
1. 接收低置信度字段自动创建的复核任务
2. 复核员确认/修正提取值
3. 复核结果反馈到样本库驱动规则优化
4. 复核进度统计
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ReviewService(BaseModuleService):
    MODULE = "review"
    ENTITY = "人工复核"
    LIST_FIELDS = ["提取编号", "纠正确认", "复核人员", "复核意见", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["提取编号", "纠正确认", "复核人员"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交复核": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def get_pending_reviews(self) -> list[dict[str, Any]]:
        """获取待处理的复核记录。"""
        rows = store.rows(self.MODULE)
        return [r for r in rows if r.get("status") in ("草稿", "待确认")]

    def submit_review(self, review_id: int, reviewer: str,
                      corrected_value: str, comment: str = "") -> dict[str, Any]:
        """提交复核结果。

        复核完成后：
        1. 更新复核记录状态
        2. 将正确值写入对应的提取记录
        3. 记录到样本库驱动规则优化
        """
        entry = store.find(self.MODULE, review_id)
        if not entry:
            return {"ok": False, "message": "复核记录不存在"}

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            for row in rows:
                if row["id"] == review_id:
                    row["纠正确认"] = corrected_value
                    row["复核人员"] = reviewer
                    row["复核意见"] = comment or f"复核确认={corrected_value}"
                    row["status"] = "已确认"
                    row["pending"] = False
                    break

        # 更新提取记录
        extract_id = entry.get("提取编号", "")
        self._update_extraction(extract_id, corrected_value)

        # 写入样本库
        self._write_sample(entry, corrected_value)

        return {"ok": True, "review_id": review_id}

    def _update_extraction(self, extract_id: str,
                           corrected_value: str) -> None:
        """更新对应的提取记录值。"""
        with store.edit("extract"):
            rows = store.rows("extract")
            for row in rows:
                if extract_id in str(row.get("登记编号", "")):
                    row["提取值"] = corrected_value
                    row["置信度"] = "1.0"
                    row["status"] = "已确认"
                    row["pending"] = False
                    row["附注"] = row.get("附注", "") + "; 人工复核已修正"

    def _write_sample(self, review_entry: dict[str, Any],
                      corrected_value: str) -> None:
        """将复核结果写入标注样本库。"""
        with store.edit("sample"):
            rows = store.rows("sample")
            entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            rows.append({
                "id": entry_id,
                "样本文本": review_entry.get("复核意见", corrected_value),
                "标注标签": corrected_value,
                "标注人员": review_entry.get("复核人员", "系统"),
                "样本来源": f"review-{review_entry['id']}",
                "登记编号": f"SAMP-{entry_id:04d}",
                "负责人": review_entry.get("复核人员", "系统"),
                "生效版本": "v1",
                "附注": "复核确认样本",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
            })

    def get_review_stats(self) -> dict[str, Any]:
        """复核统计。"""
        rows = store.rows(self.MODULE)
        pending = [r for r in rows if r.get("pending")]
        done = [r for r in rows if not r.get("pending")]
        by_reviewer: dict[str, int] = {}
        for r in done:
            rev = r.get("复核人员", "未知")
            by_reviewer[rev] = by_reviewer.get(rev, 0) + 1
        return {
            "total": len(rows),
            "pending": len(pending),
            "completed": len(done),
            "completion_rate": round(len(done) / max(len(rows), 1), 2),
            "by_reviewer": by_reviewer,
        }