"""合同要素提取器：基于关键词 + 正则规则的NER风格字段提取引擎。

核心业务流程:
1. 接收合同文本 → 逐字段匹配关键词和正则模式
2. 对每个字段计算匹配得分(关键词权重 + 正则质量)
3. 低置信度字段 → 标记需要人工复核
4. 记录提取依据(evidence): 命中的关键词和正则匹配
5. 支持批量提取和规则优化(样本驱动)
"""
from __future__ import annotations

import re
from typing import Any

from app.ml.patterns import FIELD_PATTERNS, SAMPLE_CONTRACTS


class ContractExtractor:
    """合同要素提取引擎。

    基于预定义字段规则(keywords + regex patterns)进行NER风格的关键字段提取。
    """

    def __init__(self):
        self.field_patterns = FIELD_PATTERNS
        self._field_accuracy: dict[str, float] = {}

    def extract(self, text: str,
                custom_keywords: dict[str, list[tuple[str, float]]] | None = None,
                custom_patterns: dict[str, list[str]] | None = None,
                threshold: float = 0.3) -> dict[str, Any]:
        """从合同文本中提取所有配置的字段。

        Args:
            text: 合同原始文本
            custom_keywords: 自定义关键词库（覆盖默认）
            custom_patterns: 自定义正则模式（追加到默认）
            threshold: 低置信度阈值

        Returns:
            dict with extracted fields and metadata
        """
        results: dict[str, Any] = {
            "fields": {},
            "evidence": [],
            "statistics": {
                "total_fields": 0,
                "extracted": 0,
                "low_confidence": 0,
                "missing": 0,
            },
        }

        for field_name, rules in self.field_patterns.items():
            # 合并自定义关键词和模式
            keywords = []
            if custom_keywords and field_name in custom_keywords:
                keywords.extend(custom_keywords[field_name])
            keywords.extend(rules.get("keywords", []))

            patterns = list(rules.get("patterns", []))
            if custom_patterns and field_name in custom_patterns:
                patterns.extend(custom_patterns[field_name])

            field_result = self._extract_field(
                text, field_name, keywords, patterns, threshold
            )
            results["fields"][field_name] = field_result
            results["evidence"].extend(field_result.get("evidence", []))

            results["statistics"]["total_fields"] += 1
            if field_result.get("extracted"):
                results["statistics"]["extracted"] += 1
                if field_result["confidence"] < threshold:
                    results["statistics"]["low_confidence"] += 1
            else:
                results["statistics"]["missing"] += 1

        results["statistics"]["coverage"] = round(
            results["statistics"]["extracted"] / max(
                results["statistics"]["total_fields"], 1
            ), 2
        )

        return results

    def _extract_field(
        self, text: str, field_name: str,
        keywords: list[tuple[str, float]],
        patterns: list[str],
        threshold: float,
    ) -> dict[str, Any]:
        """提取单个字段的值和置信度。

        策略:
        1. 先尝试正则匹配（精确度高）
        2. 再尝试关键词上下文定位（覆盖度大）
        3. 综合计算置信度
        """
        keyword_hits = []
        keyword_score = 0.0

        # 关键词匹配
        for kw, weight in keywords:
            if kw in text:
                keyword_hits.append({"keyword": kw, "weight": weight})
                keyword_score = max(keyword_score, weight)

        # 正则匹配
        regex_matches = []
        regex_best = ""
        regex_score = 0.0

        for pattern in patterns:
            try:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    value = match.group(1) if match.lastindex else match.group(0)
                    value = value.strip()[:100]
                    regex_matches.append({
                        "pattern": pattern,
                        "matched_value": value,
                    })
                    if not regex_best:
                        regex_best = value
                    regex_score = max(regex_score, 0.9)
            except re.error:
                continue

        # 综合置信度
        confidence = 0.0
        extracted_value = ""
        if regex_best:
            extracted_value = regex_best
            confidence = max(regex_score, keyword_score * 0.8)
        elif keyword_hits:
            # 仅关键词命中，尝试在关键词附近提取
            extracted_value = self._extract_nearby(text, keyword_hits[0]["keyword"])
            confidence = keyword_score * 0.7

        is_low = confidence < threshold

        return {
            "field_name": field_name,
            "extracted": bool(extracted_value),
            "value": extracted_value,
            "confidence": round(confidence, 4),
            "is_low_confidence": is_low,
            "keyword_hits": keyword_hits,
            "regex_matches": regex_matches,
            "evidence": [
                {"type": "keyword", "content": h["keyword"], "weight": h["weight"]}
                for h in keyword_hits[:3]
            ] + [
                {"type": "regex", "content": m["matched_value"],
                 "pattern": m["pattern"]}
                for m in regex_matches[:2]
            ],
        }

    def _extract_nearby(self, text: str, keyword: str) -> str:
        """在关键词上下文中提取临近文本。

        取关键词前后30个字符作为候选值。
        """
        idx = text.find(keyword)
        if idx < 0:
            return ""
        start = max(0, idx - 5)
        end = min(len(text), idx + len(keyword) + 40)
        context = text[start:end]
        # 尝试从上下文中提取冒号后的内容
        colon_match = re.search(r"[:：]\s*(.{3,30}?)(?:[。，,；;\n]|$)", context)
        if colon_match:
            return colon_match.group(1).strip()
        return context.strip()[:50]

    def extract_single_field(self, text: str, field_name: str,
                             custom_keywords: list[tuple[str, float]] | None = None,
                             custom_patterns: list[str] | None = None
                             ) -> dict[str, Any]:
        """只提取指定字段。"""
        rules = self.field_patterns.get(field_name)
        if not rules:
            return {"field_name": field_name, "extracted": False,
                    "value": "", "error": "未定义的字段"}

        keywords = list(custom_keywords or []) + list(rules.get("keywords", []))
        patterns = list(custom_patterns or []) + list(rules.get("patterns", []))
        return self._extract_field(text, field_name, keywords, patterns, threshold=0.3)

    def get_field_coverage(self, texts: list[str]) -> dict[str, Any]:
        """统计字段在多个合同中的提取覆盖率。"""
        field_stats: dict[str, dict[str, int]] = {}
        for text in texts:
            result = self.extract(text)
            for field_name, field_result in result["fields"].items():
                if field_name not in field_stats:
                    field_stats[field_name] = {"total": 0, "extracted": 0,
                                                "high_conf": 0}
                field_stats[field_name]["total"] += 1
                if field_result.get("extracted"):
                    field_stats[field_name]["extracted"] += 1
                    if field_result["confidence"] >= 0.5:
                        field_stats[field_name]["high_conf"] += 1

        coverage = {}
        for field_name, stats in field_stats.items():
            coverage[field_name] = {
                "extraction_rate": round(
                    stats["extracted"] / max(stats["total"], 1), 2
                ),
                "high_confidence_rate": round(
                    stats["high_conf"] / max(stats["total"], 1), 2
                ),
            }

        return {
            "total_documents": len(texts),
            "field_coverage": coverage,
        }

    def build_confusion_report(self, text: str,
                               ground_truth: dict[str, str]
                               ) -> dict[str, Any]:
        """构建单个合同的混淆报告：对比提取值和真值。

        用于分析哪类字段易混淆、哪些规则需优化。
        """
        result = self.extract(text)
        confusion = []
        for field_name, true_value in ground_truth.items():
            extracted = result["fields"].get(field_name, {})
            pred_value = extracted.get("value", "")
            is_correct = pred_value and (
                true_value in pred_value or pred_value in true_value
            )
            confusion.append({
                "field": field_name,
                "true_value": true_value,
                "predicted_value": pred_value,
                "correct": is_correct,
                "confidence": extracted.get("confidence", 0),
            })

        return {
            "total_fields": len(confusion),
            "correct": sum(1 for c in confusion if c["correct"]),
            "incorrect": sum(1 for c in confusion if not c["correct"]),
            "accuracy": round(
                sum(1 for c in confusion if c["correct"]) / max(len(confusion), 1), 2
            ),
            "details": confusion,
        }


# ============================================================
# 全局提取器单例
# ============================================================
_extractor: ContractExtractor | None = None


def get_extractor() -> ContractExtractor:
    global _extractor
    if _extractor is None:
        _extractor = ContractExtractor()
    return _extractor


def extract_contract(text: str,
                     custom_keywords: dict[str, list[tuple[str, float]]] | None = None,
                     custom_patterns: dict[str, list[str]] | None = None,
                     threshold: float = 0.3) -> dict[str, Any]:
    """快捷方法：提取合同要素。"""
    return get_extractor().extract(text, custom_keywords, custom_patterns, threshold)


def batch_extract(texts: list[str]) -> list[dict[str, Any]]:
    """快捷方法：批量提取。"""
    return [get_extractor().extract(t) for t in texts]