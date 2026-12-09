"""人工复核领域服务：处理低置信度字段提取的人工复核流程。

核心业务：
1. 接收低置信度/冲突字段自动创建的逐字段复核任务
2. 复核员确认/修正提取值，结果只回写到本运行号、本草案对应的提取记录
3. 同一合同多草案金额冲突时，金额字段一律不得确认，保持待核
4. 复核结果反馈到样本库驱动规则优化；同一复核重复提交只记一次
5. 复核进度统计（按合同/按运行号分组）
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.extract import ExtractService
from app.store import store


class ReviewService(BaseModuleService):
    MODULE = "review"
    ENTITY = "人工复核"
    LIST_FIELDS = ["合同编号", "提取运行号", "字段名称", "提取编号", "来源草案", "纠正确认", "复核人员", "复核意见", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["提取编号", "纠正确认", "复核人员"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交复核": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def get_pending_reviews(self) -> list[dict[str, Any]]:
        """获取待处理的复核记录。"""
        rows = store.rows(self.MODULE)
        return [r for r in rows if r.get("status") in ("草稿", "待确认")]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """资源路由动作入口：复核动作走与 AI 接口一致的字段级规则。

        - 提交复核必须先在「纠正确认」填入确认值，且不得违反金额冲突锁定
        - 提交确认等同整份草案留待后续确认，不写确认值、不丢来源证据
        - 撤回记录等其余动作复用基类
        """
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action == "提交复核":
            corrected = str(entry.get("纠正确认", "") or "").strip()
            # 工作台表格无内联编辑：未填确认值时，回退到本运行同字段提取记录的现值。
            if not corrected:
                corrected = self._linked_extract_value(entry)
            if not corrected:
                return None, "请先在「纠正确认」填写确认值后再提交复核"
            result = self.submit_review(
                review_id=entry_id,
                reviewer=str(entry.get("复核人员", "") or "复核员").strip() or "复核员",
                corrected_value=corrected,
                comment=str(entry.get("复核意见", "") or ""),
            )
            if not result.get("ok"):
                return None, result.get("message", "复核提交失败")
            return store.find(self.MODULE, entry_id), result.get("message", "复核已提交")

        if action == "提交确认":
            result = self.hold_review(
                review_id=entry_id,
                reviewer=str(entry.get("复核人员", "") or ""),
                comment="工作台整份草案留待后续确认",
            )
            if not result.get("ok"):
                return None, result.get("message", "留待确认失败")
            return store.find(self.MODULE, entry_id), result.get("message", "已留待确认")

        return super().run_action(entry_id, action)

    def list_review_groups(self) -> list[dict[str, Any]]:
        """按 合同编号 + 提取运行号 汇总复核分组。

        同一合同的两份草案是两个独立分组，各自保留金额与来源证据；
        提取结果列表与复核工作台通过运行号、合同编号、提取编号对齐。
        """
        groups: dict[tuple[Any, Any], dict[str, Any]] = {}
        for row in store.rows(self.MODULE):
            key = (row.get("合同编号", ""), row.get("提取运行号", 0))
            group = groups.setdefault(key, {
                "合同编号": key[0],
                "提取运行号": key[1],
                "来源草案": row.get("来源草案", ""),
                "待核项": 0,
                "已确认项": 0,
                "金额待核": False,
                "字段": [],
                "复核记录": [],
            })
            group["复核记录"].append(row["id"])
            group["字段"].append(row.get("字段名称", ""))
            if row.get("status") == "已确认" and not row.get("pending"):
                group["已确认项"] += 1
            else:
                group["待核项"] += 1
            if row.get("金额锁定"):
                group["金额待核"] = True
        return sorted(
            groups.values(),
            key=lambda item: (str(item["合同编号"]), int(item["提取运行号"] or 0)),
        )

    def submit_review(self, review_id: int, reviewer: str,
                      corrected_value: str, comment: str = "") -> dict[str, Any]:
        """提交逐字段复核结果。

        约束：
        - 复核记录不存在 → 报错
        - 金额冲突锁定的字段 → 拒绝确认，保持待核（任何金额都不能标为已确认）
        - 回写只命中与本复核 提取编号/运行号 完全一致的提取记录，
          不会把旧合同的值写到新合同
        - 同一复核重复提交只更新一次，不重复写样本库（原复核重新提交只记一次）
        """
        entry = store.find(self.MODULE, review_id)
        if not entry:
            return {"ok": False, "message": "复核记录不存在"}

        corrected_value = (corrected_value or "").strip()
        if not corrected_value:
            return {"ok": False, "message": "复核确认值不能为空"}

        # 金额冲突锁定：冲突未解决前禁止确认任何金额字段。
        if entry.get("金额锁定") or entry.get("字段名称") in ExtractService.AMOUNT_FIELDS:
            if self._amount_still_conflicted(entry, corrected_value):
                return {
                    "ok": False,
                    "message": "同合同草案金额存在冲突，金额字段须留待确认，不能标记为已确认",
                }

        already_confirmed = entry.get("status") == "已确认"

        with store.edit(self.MODULE):
            for row in store.rows(self.MODULE):
                if row["id"] == review_id:
                    row["纠正确认"] = corrected_value
                    row["复核人员"] = reviewer
                    # 重复提交保留首次复核意见痕迹，只在首次提交时覆盖意见。
                    if not already_confirmed:
                        row["复核意见"] = comment or f"复核确认={corrected_value}"
                    row["status"] = "已确认"
                    row["pending"] = False
                    row["abnormal"] = False
                    break

        # 精确回写对应的提取记录（按登记编号完全相等 + 运行号双重校验）。
        self._update_extraction(entry, corrected_value)

        # 只有首次确认才写入样本库，重复提交不产生第二条样本。
        if not already_confirmed:
            self._write_sample(entry, corrected_value)

        return {
            "ok": True,
            "review_id": review_id,
            "resubmitted": already_confirmed,
            "message": "复核已重复提交，仅保留一条确认记录" if already_confirmed else "复核已提交",
        }

    def hold_review(self, review_id: int, reviewer: str = "",
                    comment: str = "") -> dict[str, Any]:
        """把一条字段复核（及其同运行同合同的整组草案）留待后续确认。

        - 不写入任何确认值，提取记录保持待确认，两个来源与字段证据都保留
        - 已确认的字段不回退；仅把仍待核的项标记为「待确认-留待」
        - 同一组重复留待只记一次，不产生重复样本
        """
        entry = store.find(self.MODULE, review_id)
        if not entry:
            return {"ok": False, "message": "复核记录不存在"}

        run_no = entry.get("提取运行号")
        doc_id = entry.get("合同编号", "")
        affected: list[int] = []
        with store.edit(self.MODULE):
            for row in store.rows(self.MODULE):
                same_group = (
                    row.get("提取运行号") == run_no
                    and row.get("合同编号") == doc_id
                )
                if not same_group or row.get("status") == "已确认":
                    continue
                row["status"] = "待确认"
                row["pending"] = True
                row["abnormal"] = True
                row["负责人"] = reviewer or row.get("负责人", "待分配")
                reason = comment or "同合同草案未定论，整组留待后续确认"
                if "留待确认" not in str(row.get("复核意见", "")):
                    row["复核意见"] = f"{row.get('复核意见', '')}；留待确认:{reason}".strip("；")
                affected.append(row["id"])
        return {
            "ok": True,
            "review_id": review_id,
            "run_no": run_no,
            "held_ids": affected,
            "message": f"已留待后续确认，涉及 {len(affected)} 个待核字段",
        }

    def _linked_extract_value(self, review_entry: dict[str, Any]) -> str:
        """取本复核对应提取记录的现值（工作台表格动作的确认值回退来源）。"""
        run_no = review_entry.get("提取运行号")
        field_name = review_entry.get("字段名称")
        target_code = str(review_entry.get("提取编号", ""))
        for row in store.rows("extract"):
            if str(row.get("登记编号", "")) == target_code:
                return str(row.get("提取值", "")).strip()
            if run_no is not None and row.get("提取运行号") == run_no \
                    and row.get("字段名称") == field_name:
                return str(row.get("提取值", "")).strip()
        return ""

    def _amount_still_conflicted(self, review_entry: dict[str, Any],
                                 new_value: str) -> bool:
        """判断该金额字段在同一合同下是否仍有不同值的草案/已确认记录。"""
        doc_id = review_entry.get("合同编号", "")
        field_name = review_entry.get("字段名称", "")
        run_no = review_entry.get("提取运行号")
        values = {
            str(row.get("提取值", "")).strip()
            for row in store.rows("extract")
            if row.get("合同编号") == doc_id
            and row.get("字段名称") == field_name
            and row.get("提取运行号") != run_no
            and str(row.get("提取值", "")).strip()
        }
        # 存在另一份草案的不同金额 → 冲突仍在，禁止确认。
        return any(value != new_value.strip() for value in values)

    def _update_extraction(self, review_entry: dict[str, Any],
                           corrected_value: str) -> None:
        """把确认值精确回写到本次提取运行对应的提取记录。"""
        target_code = review_entry.get("提取编号", "")
        run_no = review_entry.get("提取运行号")
        with store.edit("extract"):
            for row in store.rows("extract"):
                same_code = str(row.get("登记编号", "")) == str(target_code)
                same_run = run_no is not None and row.get("提取运行号") == run_no
                if same_code or same_run:
                    # 运行号命中时再限定字段，避免同运行其他字段被连带改写。
                    if same_run and row.get("字段名称") != review_entry.get("字段名称"):
                        continue
                    row["提取值"] = corrected_value
                    row["置信度"] = "1.0"
                    row["status"] = "已确认"
                    row["pending"] = False
                    row["abnormal"] = False
                    note = row.get("附注", "")
                    if "人工复核已修正" not in note:
                        row["附注"] = f"{note}; 人工复核已修正".strip("; ")

    def _write_sample(self, review_entry: dict[str, Any],
                      corrected_value: str) -> None:
        """将复核结果写入标注样本库（带运行号与来源，便于追溯草案）。"""
        with store.edit("sample"):
            rows = store.rows("sample")
            # 幂等：同一复核只写一条样本。
            if any(r.get("样本来源") == f"review-{review_entry['id']}" for r in rows):
                return
            entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            rows.append({
                "id": entry_id,
                "样本编号": f"SAMP-{entry_id:04d}",
                "文本片段": review_entry.get("来源文本", review_entry.get("复核意见", "")),
                "标注字段": review_entry.get("字段名称", ""),
                "标注值": corrected_value,
                "标注标签": corrected_value,
                "标注人员": review_entry.get("复核人员", "系统"),
                "样本来源": f"review-{review_entry['id']}",
                "登记编号": f"SAMP-{entry_id:04d}",
                "负责人": review_entry.get("复核人员", "系统"),
                "生效版本": review_entry.get("生效版本", "v1"),
                "附注": f"复核确认样本; 合同={review_entry.get('合同编号', '')} "
                       f"运行号={review_entry.get('提取运行号', '')}",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
            })

    def get_review_stats(self) -> dict[str, Any]:
        """复核统计（含按合同/运行号分组信息与金额待核数量）。"""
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
            "amount_locked": sum(1 for r in rows if r.get("金额锁定") and r.get("pending")),
            "groups": self.list_review_groups(),
            "by_reviewer": by_reviewer,
        }
