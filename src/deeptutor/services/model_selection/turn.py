"""聊天请求的模型优先级和会话偏好分别计算。"""

from typing import Any

from .llm import LLMSelection


def select_turn_model(payload: dict[str, Any], preferences: dict[str, Any]):
    """返回本次选择与应保存的对话选择。空字典表示清除，None 表示保持。"""
    follow = payload.get("follow_default_llm", False)
    conversation = payload.get("llm_selection")
    if follow and conversation is not None:
        raise ValueError("请在指定对话模型和跟随默认设置之间选择一项。")
    if conversation is None and not follow:
        conversation = preferences.get("llm_selection")
    choices = (payload.get("turn_llm_selection"), conversation, payload.get("task_llm_selection"))
    parsed = []
    for choice in choices:
        selection = LLMSelection.from_payload(choice)
        if choice and not selection:
            raise ValueError("模型配置不完整，请重新选择。")
        parsed.append(selection.to_dict() if selection else None)
    once, session, task = parsed
    # 仅保留用户明确指定的对话偏好。临时覆盖不能污染后续消息。
    saved = {} if follow else session
    return once or session or task, saved
