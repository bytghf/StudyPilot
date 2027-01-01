"""答疑只引用可核验的检索正文。无证据的运行状态不得生成来源卡片。"""

from __future__ import annotations

import re
from typing import Any

from .pipelines.llamaindex.page_table_evidence import PAGE_FAULT_UNRESOLVED, PAGE_TABLE_MISSING


class EvidenceUnavailable(Exception):
    """仅在明确依赖资料的普通对话中，中止无证据的模型作答。"""

    def __init__(self, message: str, *, review_pages: dict[str, Any] | None = None):
        super().__init__(message)
        self.review_pages = review_pages


def review_locator(value: Any) -> dict[str, Any] | None:
    """只投影单份 PDF 的原页核对信息，丢弃正文、链接及本机路径。"""
    if not isinstance(value, dict):
        return None
    kb, key = value.get("kb_name"), value.get("document_key")
    digest, indices = value.get("source_digest"), value.get("page_indices")
    if (not isinstance(kb, str) or not kb.strip() or kb in {".", ".."}
            or re.search(r"[\\/\x00-\x1f]", kb)
            or not isinstance(key, str) or not key.lower().endswith(".pdf")
            or re.search(r"[\\:\x00-\x1f]", key)
            or any(not part.strip() or part in {".", ".."} for part in key.split("/"))
            or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or not isinstance(indices, list) or not indices
            or any(type(i) is not int or i < 0 for i in indices)):
        return None
    return {"kb_name": kb, "document_key": key, "source_digest": digest,
            "page_indices": sorted(set(indices))}


NO_EVIDENCE = (
    "当前资料中没有找到可核实的对应内容。请核对资料版本、题号或页码，"
    "也可以附上题目原文。"
)
UNVERIFIED = (
    "未能确定唯一、完整的题目。请指定讲义和页码，或补充题干、续页与解析。"
)


UNAVAILABLE = "资料暂时无法核验，请检查授权、原文件与索引状态，再重新提问。"
TOO_LONG = "已找到相关内容，但超出单次可核对的长度。请缩小到具体页码或小问。"
MISSING_NOTICES = {
    "quiz_ambiguous": "有多道题或不同题型使用相同题号。请指定题型、题号和页码，或贴出一道题的题干。",
    "quiz_page": "题号与指定的 PDF 物理页码不一致。请核对是否包含封面，或只提供题型和题号。",
    "quiz_page_range": "指定的 PDF 页码超出资料范围。请核对物理页码，或只提供题型和题号。",
    "quiz_missing": "所选资料中未找到对应的题目。请核对题型、题号，或补充题干。",
    "quiz_subpart": "未找到指定的小问。请核对小问编号，或贴出这一问的原文。",
    "quiz_options": "题干已定位，但选项不完整。请核对原页或补充包含全部选项的续页。",
    "page_table": PAGE_TABLE_MISSING,
    "page_fault": PAGE_FAULT_UNRESOLVED,
    "input": "题目注明有条件尚未提供。请补充缺少的参数或上传包含已知条件的原页。",
    "quantity": "已找到单位用量或单价，但无法确认总份数。请补充数量或对应续页。",
    "discount": "无法确认优惠规则。请补充购买数量及适用折扣或减免条件。",
    "optional_discount": "题目给出了可选优惠，但未确认是否使用。请核实是否使用该优惠，再计算实际付款额。",
    "figure": "未找到可核验的配图。请核对原页，重新框选所需图形，或在问题中补充图中的条件。",
    "table": "未找到可核验的表格数据。请核对原页，框选包含表头和数据的区域，或在问题中补充表格内容。",
    "formula": "未找到所需的原公式。请补充公式或标明公式所在页。",
}


def requires_evidence(query: str) -> bool:
    """区分要求依据资料的提问与仅挂载了库的一般对话。"""
    return bool(re.search(
        r"原文|原句|出处|逐字|引文|题干|题号|配图|第\s*\d+\s*页|"
        r"(?:按照|依据|根据|参考|只用|仅用|查看|检索|查找).{0,16}"
        r"(?:文档|课件|书|文件|资料|知识库|教材|讲义|笔记)|"
        r"(?:文档|课件|书|文件|资料|知识库|教材|讲义|笔记)(?:中|里|上)",
        query,
    ))


def verified_answer(result: dict[str, Any]) -> dict[str, Any]:
    """不把普通向量补位、空结果、超限提示或残缺题目当成已查证答案。"""
    if result.get("provider") != "llamaindex":
        return result
    rows = result.get("sources") or []
    if result.get("error_type") or result.get("needs_reindex"):
        return {
            "provider": "llamaindex", "sources": [], "content": "",
            "error_type": result.get("error_type") or "needs_reindex",
            "needs_reindex": bool(result.get("needs_reindex")),
            "answer": "资料检索暂时不可用，请检查索引或资料授权。",
        }
    statuses = result.get("exercise_status") or []
    partial = any(item.get("status") != "found" for item in statuses) or any(
        row.get("exercise_incomplete") for row in rows
    )
    if partial or not rows or not str(result.get("content") or result.get("answer") or "").strip():
        reason = next(
            (item["missing_reason"] for item in [*statuses, *rows]
             if isinstance(item.get("missing_reason"), str)
             and item["missing_reason"] in MISSING_NOTICES),
            None,
        ) if partial else None
        return {
            "provider": "llamaindex",
            "sources": [],
            "answer": MISSING_NOTICES.get(reason, UNVERIFIED if partial else NO_EVIDENCE),
            **({"missing_reason": reason} if reason else {}),
            "content": "",
            "error_type": "insufficient_evidence",
            "evidence_status": "incomplete" if partial else "not_found",
        }
    if any(row.get("requires_page_review") for row in rows):
        note = "\n【原页待核对】题目涉及配图或版面信息。仅凭文字不能确认图中条件，请核对对应原页后再使用。"
        return {**result, "answer": (result.get("answer") or result["content"]) + note,
                "content": (result.get("content") or result["answer"]) + note}
    return result
