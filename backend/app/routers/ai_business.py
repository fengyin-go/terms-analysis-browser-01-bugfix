"""AI 业务路由：提供合同要素提取、批量提取、统计分析等跨模块 API。

端点列表：
- POST /api/ai/extract         — 单合同要素提取
- POST /api/ai/batch-extract   — 批量合同提取
- GET  /api/ai/extraction-stats — 提取结果统计
- POST /api/ai/review-submit   — 提交人工复核
- GET  /api/ai/review-stats    — 复核统计
- GET  /api/ai/field-coverage  — 字段提取覆盖率
- POST /api/ai/keyword-add     — 添加关键词
- POST /api/ai/pattern-add     — 添加正则规则
- POST /api/ai/pattern-validate — 验证正则规则
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.extract import ExtractService
from app.services.document import DocumentService
from app.services.keyword import KeywordService
from app.services.pattern import PatternService
from app.services.review import ReviewService
from app.store import store

router = APIRouter(prefix="/api/ai", tags=["AI合同要素提取"])


# ============================================================
# 请求模型
# ============================================================
class ExtractRequest(BaseModel):
    text: str = Field(..., min_length=10, max_length=10000, description="合同文本")
    doc_id: str = Field(default="", description="合同编号")


class BatchExtractRequest(BaseModel):
    texts: list[str] = Field(..., min_length=1, max_length=50, description="合同文本列表")


class ReviewSubmitRequest(BaseModel):
    review_id: int = Field(..., ge=1)
    reviewer: str = Field(..., min_length=1)
    # 留待确认（hold）时允许为空：整组草案未定论，不写入任何确认值。
    corrected_value: str = Field(default="")
    comment: str = Field(default="")
    action: str = Field(default="confirm", description="confirm=确认字段，hold=留待后续确认")


class ReviewHoldRequest(BaseModel):
    review_id: int = Field(..., ge=1)
    reviewer: str = Field(default="", description="留待操作人，可空")
    comment: str = Field(default="", description="留待原因")


class KeywordAddRequest(BaseModel):
    field: str = Field(..., min_length=1, description="目标字段")
    keyword: str = Field(..., min_length=1, description="关键词")
    weight: float = Field(default=0.8, ge=0, le=2.0, description="权重")


class PatternAddRequest(BaseModel):
    name: str = Field(..., min_length=1)
    pattern: str = Field(..., min_length=1)
    target_field: str = Field(..., min_length=1)
    priority: int = Field(default=5, ge=1, le=10)


class PatternValidateRequest(BaseModel):
    pattern: str = Field(..., min_length=1)
    test_text: str = Field(..., min_length=1)


class DocRegisterRequest(BaseModel):
    values: dict[str, Any] = Field(..., description="合同登记字段")


# ============================================================
# API 端点
# ============================================================
@router.post("/extract", response_model=dict)
def ai_extract(request: ExtractRequest) -> dict[str, Any]:
    """AI合同要素提取：对输入合同文本进行NER风格字段提取。

    自动提取合同编号、甲乙双方、金额、日期、期限等关键字段，
    低置信度字段自动创建人工复核记录。
    """
    svc = ExtractService()
    return svc.extract_from_document(
        doc_id=request.doc_id,
        doc_text=request.text,
    )


@router.post("/batch-extract", response_model=dict)
def ai_batch_extract(request: BatchExtractRequest) -> dict[str, Any]:
    """批量合同要素提取。"""
    svc = ExtractService()
    results = []
    for i, text in enumerate(request.texts):
        r = svc.extract_from_document(
            doc_id=f"batch-{i+1}",
            doc_text=text,
        )
        results.append({
            "index": i,
            "text_preview": text[:80],
            "extracted": r["statistics"]["extracted"],
            "low_confidence": r["statistics"]["low_confidence"],
            "fields": {
                name: {"value": f["value"], "confidence": f["confidence"]}
                for name, f in r["fields"].items()
                if f.get("extracted")
            },
        })
    return {"total": len(results), "results": results}


@router.get("/extraction-stats", response_model=dict)
def ai_extraction_stats() -> dict[str, Any]:
    """提取结果统计：按字段维度分析提取覆盖率和置信度。"""
    svc = ExtractService()
    return svc.get_extraction_stats()


@router.post("/review-submit", response_model=ActionResult)
def ai_submit_review(request: ReviewSubmitRequest) -> ActionResult:
    """提交人工复核结果（逐字段，精确回写本次提取运行）。"""
    svc = ReviewService()
    if request.action == "hold":
        result = svc.hold_review(
            review_id=request.review_id,
            reviewer=request.reviewer,
            comment=request.comment or request.corrected_value,
        )
    else:
        result = svc.submit_review(
            review_id=request.review_id,
            reviewer=request.reviewer,
            corrected_value=request.corrected_value,
            comment=request.comment,
        )
    return ActionResult(
        ok=result.get("ok", False),
        message=result.get("message", "复核已提交"),
        entry=result,
    )


@router.post("/review-hold", response_model=ActionResult)
def ai_hold_review(request: ReviewHoldRequest) -> ActionResult:
    """把整条字段复核按完整草案留待后续确认，保留两个来源与各字段证据。"""
    svc = ReviewService()
    result = svc.hold_review(
        review_id=request.review_id,
        reviewer=request.reviewer,
        comment=request.comment,
    )
    return ActionResult(
        ok=result.get("ok", False),
        message=result.get("message", "已留待确认"),
        entry=result,
    )


@router.get("/extraction-runs", response_model=dict)
def ai_extraction_runs(doc_id: str | None = None) -> dict[str, Any]:
    """按提取运行号列出每次提取的字段结果与来源，供并发后核对实际字段。

    旧请求晚回来时，前端凭 run_no 只展示属于当前面板合同的运行；
    另一个发起记录仍可通过本接口查看它自己的实际字段结果。
    """
    svc = ExtractService()
    runs: dict[int, dict[str, Any]] = {}
    for row in store.rows("extract"):
        run_no = row.get("提取运行号")
        if run_no is None:
            continue
        if doc_id is not None and str(row.get("合同编号", "")) != str(doc_id):
            continue
        run = runs.setdefault(run_no, {
            "run_no": run_no,
            "doc_id": row.get("合同编号", ""),
            "source_draft": row.get("来源草案", ""),
            "source_text": row.get("来源文本", ""),
            "fields": [],
        })
        run["fields"].append({
            "字段名称": row.get("字段名称", ""),
            "提取值": row.get("提取值", ""),
            "置信度": row.get("置信度", ""),
            "登记编号": row.get("登记编号", ""),
            "status": row.get("status", ""),
            "冲突来源": row.get("冲突来源", ""),
        })
    return {"runs": sorted(runs.values(), key=lambda item: item["run_no"])}


@router.get("/review-groups", response_model=dict)
def ai_review_groups() -> dict[str, Any]:
    """人工复核工作台分组：提取编号、合同行、待核项与提取结果一一对齐。"""
    svc = ReviewService()
    return {"groups": svc.list_review_groups()}


@router.get("/review-stats", response_model=dict)
def ai_review_stats() -> dict[str, Any]:
    """复核统计。"""
    svc = ReviewService()
    return svc.get_review_stats()


@router.get("/field-coverage", response_model=dict)
def ai_field_coverage() -> dict[str, Any]:
    """字段提取覆盖率分析。"""
    from app.store import store
    from app.ml.extractor import get_extractor
    extractor = get_extractor()
    doc_rows = store.rows("document")
    texts = [r.get("附注", r.get("文件名称", "")) for r in doc_rows]
    return extractor.get_field_coverage(texts)


@router.post("/keyword-add", response_model=ActionResult)
def ai_keyword_add(request: KeywordAddRequest) -> ActionResult:
    """添加自定义关键词规则。"""
    svc = KeywordService()
    result = svc.add_keyword_for_field(
        field=request.field,
        keyword=request.keyword,
        weight=request.weight,
    )
    return ActionResult(
        ok=result.get("ok", False),
        message="关键词已添加",
        entry=result.get("entry"),
    )


@router.post("/pattern-add", response_model=ActionResult)
def ai_pattern_add(request: PatternAddRequest) -> ActionResult:
    """添加自定义正则规则。"""
    svc = PatternService()
    result = svc.add_pattern(
        name=request.name,
        pattern=request.pattern,
        target_field=request.target_field,
        priority=request.priority,
    )
    return ActionResult(
        ok=result.get("ok", False),
        message="规则已添加",
        entry=result.get("entry"),
    )


@router.post("/pattern-validate", response_model=dict)
def ai_pattern_validate(request: PatternValidateRequest) -> dict[str, Any]:
    """验证正则规则在测试文本上的匹配效果。"""
    svc = PatternService()
    return svc.validate_pattern(request.pattern, request.test_text)


@router.post("/doc-register-extract", response_model=dict)
def ai_doc_register_and_extract(request: DocRegisterRequest) -> dict[str, Any]:
    """登记合同并自动提取：一条API完成合同登记+字段提取全流程。"""
    svc = DocumentService()
    return svc.register_and_extract(request.values)


@router.get("/keyword-report", response_model=dict)
def ai_keyword_report() -> dict[str, Any]:
    """关键词效果分析报告。"""
    svc = KeywordService()
    return svc.keyword_effectiveness_report()