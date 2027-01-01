"""普通聊天的文件范围只缩小本轮挂载集，不授予新的文件或云端权限。"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any


# 仅识别明确的单文件表达。结构化选择和文本表达冲突时拒绝扩大范围。
_SOLE_SOURCE = r"唯一的?(?:参考(?:文献|资料|来源|依据|文件)?|依据|来源|材料|资料|文档|文件|信息源)"
_ONLY = re.compile(
    r"(?:仅(?:限|允许)?|只(?:能|允许)?)\s*(?:使用|用|参考|依据|根据|查阅|检索|读取|查看|以|从|基于|看|查|引用|参照|采纳|读)"
    r"|(?:仅限于?|只限于?|(?:限制|限定|局限|收窄|锁定)(?:在|于|为|到|至))\s*[：:]?"
    rf"|{_SOLE_SOURCE}\s*(?:是|为|[：:])"
    r"|(?:只允许|仅允许|仅有|只有)(?=\s*[《「“‘\x60])"
    r"|(?:\bonly\s+(?:use|read|search|consult)|\buse\s+only)\s+",
    re.I,
)
_EXT = r"\.(?:pdf|txt|md|markdown|docx?|pptx?|xlsx?|csv|html?|epub|png|jpe?g|webp)"
_FILE_SUFFIX = re.compile(_EXT + r"(?![a-z0-9])", re.I)
_DOCUMENT = re.compile(
    r"\s*(?:(?:文件|资料)(?:[：:]\s*|\s+|(?=[《「“‘\x60])))?(?P<quoted>[《「“‘\"'\x60])?\s*"
    r"(?P<path>[^《》「」“”‘’\"'\x60\r\n，。；：！？<>|?*:]+?"
    + _EXT + r")(?![a-z0-9_/\-]|\.\w)(?(quoted)(?=\s*[》」”’\"'\x60]))",
    re.I,
)


# “依据 A 作答，不要使用其他文件”等先指明文件、后排除其他资料的说法。
_EXCLUSION = re.compile(
    r"(?:不要|不得|不许|不能|不再|禁止|请勿|勿|别|不)(?:再)?\s*"
    r"(?:使用|参考|查看|检索|引用|查阅|用|看|查|读取|依据)\s*"
    r"(?:任何|其余|所有)?(?:其他|其它|别的|另外|其余)(?:的)?(?:文件|材料|资料|文档|来源|讲义|内容|知识库)"
)
_BASIS = re.compile(r"(?:依据|根据|参照|参考|使用|查阅|基于|按照|引用|以|用)\s*")

# 文件名在限定语之前，先辨别是排除该文件，还是排除其余文件。
_AFTER_FILE = re.compile(r"""\s*[》」”’"'\x60]?\s*""")
_OWNER = r"(?:(?:本|此|这)(?:次|轮|回|道|个|份)?)?(?:问题|题目|题|回答|答题|答复|回复|解答|作答|提问|查询|对话)?的?"
_SOLE = re.compile(
    rf"(?:是|为|作为|当作|用作|设为)?\s*{_OWNER}\s*{_SOLE_SOURCE}"
)
_NOT_SOLE = re.compile(rf"(?:并非|非|并不|不是|不能|不应|不要|不得|不再)\s*(?:是|作为|当作|用作)?\s*{_OWNER}\s*{_SOLE_SOURCE}")
_OUTSIDE = re.compile(r"[之以]?外")
_EXCLUDE_REST = re.compile(
    r"[之以]?外(?:的)?\s*[,，]?\s*(?:其他|其它|其余|所有|任何)?"
    r"(?:文件|文档|资料|材料|讲义|内容|来源)?\s*(?:一概|一律|全部|全都|统统|都|均|全)?"
    r"(?:排除|忽略|不予采纳|不作依据|不纳入|不参与|不(?:要|得|许|能)?(?:使用|引用|参考|采信|考虑|看|用|查阅))"
)
_NEGATIVE = re.compile(
    rf"(?:不要|禁止|不许|不得|不能|请勿|忽略|排除|{_SOLE_SOURCE}\s*(?:不是|并非)|(?:不|别)(?:用|使用|参考|引用|查阅|看|检索))"
    r"[^，。！？；,;\n]*$"
)
_NEGATIVE_AFTER = re.compile(r"(?:除外|(?:一律|一概|请)?(?:排除|忽略|不得使用|禁止使用|不要用|不要参考))")


def _postfix_file(text: str, suffix: re.Match[str]) -> str | None:
    """范围后置时保留完整相对路径，避免从相似文件名中截取子串。"""
    prefix = text[:suffix.end()]
    start = max(prefix.rfind(ch) for ch in "《「“‘\"'\x60，。；：！？,;:\n") + 1
    candidate = prefix[start:].strip()
    if not start or prefix[start-1] not in "《「“‘\"'\x60":
        candidate = re.sub(r"^(?:请)?(?:将|把|以|除了?|根据|依据)\s+", "", candidate)
    return candidate.replace("\\", "/") if _DOCUMENT.fullmatch(candidate) else None


@dataclass(frozen=True)
class DocumentScope:
    kb: str
    path: str
    digest: str = ""

    def admitted(self, attached: list[str]) -> list[str]:
        return [self.kb] if self.path and self.kb in attached else []

    def bind(self, name: str, args: dict[str, Any], attached: list[str]) -> None:
        """服务端最后绑定范围。模型传入冲突的文件名或版本时不执行检索。"""
        requested = args.get("source_path")
        expected = args.get("source_hash")
        if (
            name != "rag"
            or (requested and requested != self.path)
            or (expected and self.digest and expected != self.digest)
        ):
            args["_attached_kb_names"] = []
            return
        args["_attached_kb_names"] = self.admitted(attached)
        args["source_path"] = self.path
        if self.digest:
            args["source_hash"] = self.digest


def _valid_path(path: str) -> bool:
    return (
        bool(path) and not re.search(r"[\x00-\x1f:]", path)
        and all(part not in {"", ".", ".."} for part in path.split("/"))
    )


def document_messages(context: Any, scope: DocumentScope) -> list[dict[str, str]]:
    """只读取执行器核准的纯文字，不能信任调用者提供的旧对话、摘要或请求缓存。"""
    verified = getattr(context.runtime, "document_history", None)
    if not verified or not scope.digest or (
        verified.kb_name, verified.source_path, verified.source_hash
    ) != (scope.kb, scope.path, scope.digest):
        return []
    return [{"role": role, "content": text} for role, text in verified.messages]


def document_scope(context: Any) -> DocumentScope | None:
    """未指定文件时沿用本轮挂载。无效限定或无法区分的同名资料不回退到整库。"""
    metadata = getattr(context, "metadata", None) or {}
    selected = getattr(context, "knowledge_bases", None) or []
    only_kb = str(selected[0]).strip() if len(selected) == 1 else ""
    text = getattr(context, "user_message", "") or ""
    if not isinstance(text, str):
        text = ""
    paths = []
    exclusive = _EXCLUSION.search(text)
    directives = list(_ONLY.finditer(text))
    if exclusive:
        directives.extend(_BASIS.finditer(text))
    for directive in directives:
        match = _DOCUMENT.match(text, directive.end())
        if match:
            paths.append(match.group("path").strip().replace("\\", "/"))
    denied = DocumentScope("", "")
    files = list(_FILE_SUFFIX.finditer(text))
    previous = 0
    for suffix in files:
        tail = text[_AFTER_FILE.match(text, suffix.end()).end():][:80]
        outside = _OUTSIDE.match(tail)
        sole = _SOLE.match(tail)
        if (_NEGATIVE.search(text, previous, suffix.start())
                or _NEGATIVE_AFTER.match(tail) or _NOT_SOLE.match(tail)):
            return denied
        previous = suffix.end()
        if outside and not _EXCLUDE_REST.match(tail):
            return denied
        if outside or sole:
            if len(files) != 1:
                return denied
            if not paths:
                path = _postfix_file(text, suffix)
                if not path:
                    return denied
                paths.append(path)
    if (exclusive and not paths) or (paths and len(files) != 1):
        return denied
    if directives and not paths and files:
        return denied
    if len(set(paths)) > 1 or any(not _valid_path(path) for path in paths):
        return denied
    if "kb_document_scope" not in metadata:
        if not paths:
            return None
        return DocumentScope(only_kb, paths[0])
    data = metadata["kb_document_scope"]
    if not isinstance(data, dict):
        return denied
    kb = data.get("kb_name", only_kb)
    path = data.get("source_path")
    digest = data.get("source_hash", "")
    if not isinstance(kb, str) or not isinstance(path, str) or not isinstance(digest, str):
        return denied
    path = path.strip().replace("\\", "/")
    if not _valid_path(path) or (paths and paths[0] != path) or (
        digest and not re.fullmatch("[a-fA-F0-9]{64}", digest)
    ):
        return denied
    return DocumentScope(kb.strip(), path, digest.lower())
