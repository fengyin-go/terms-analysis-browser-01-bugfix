"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.document import DocumentService
from app.services.fielddef import FielddefService
from app.services.sample import SampleService
from app.services.corpus import CorpusService
from app.services.model import ModelService
from app.services.threshold import ThresholdService
from app.services.extract import ExtractService
from app.services.evidence import EvidenceService
from app.services.review import ReviewService
from app.services.source import SourceService
from app.services.verify import VerifyService
from app.services.confusion import ConfusionService
from app.services.eval_coverage import EvalCoverageService
from app.services.batch import BatchService
from app.services.release import ReleaseService
from app.services.report import ReportService
from app.services.correct import CorrectService
from app.services.handover import HandoverService
from app.services.keyword import KeywordService
from app.services.pattern import PatternService

SERVICES: dict[str, BaseModuleService] = {
    "document": DocumentService(),
    "fielddef": FielddefService(),
    "sample": SampleService(),
    "corpus": CorpusService(),
    "model": ModelService(),
    "threshold": ThresholdService(),
    "extract": ExtractService(),
    "evidence": EvidenceService(),
    "review": ReviewService(),
    "source": SourceService(),
    "verify": VerifyService(),
    "confusion": ConfusionService(),
    "eval_coverage": EvalCoverageService(),
    "batch": BatchService(),
    "release": ReleaseService(),
    "report": ReportService(),
    "correct": CorrectService(),
    "handover": HandoverService(),
    "keyword": KeywordService(),
    "pattern": PatternService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
