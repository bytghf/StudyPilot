"""408 基础题共用的选项排版。选项和理由始终成对移动。"""

from random import Random


def build_choice(
    rng: Random, topic: str, stem: str, correct: int | str, solution: str,
    *distractors: tuple[int | str, str],
) -> dict:
    # 不同公式在某个种子下可能同值。只采用第一个解释，绝不构造无依据的填充项。
    choices = {}
    for value, reason in ((correct, solution), *distractors):
        text = str(value)
        if not text.strip() or not reason.strip() or text.splitlines() != [text] or reason.splitlines() != [reason]:
            raise ValueError("每个选项都需要单行内容和理由。")
        choices.setdefault(text, reason)
        if len(choices) == 4:
            break
    if len(choices) != 4:
        raise ValueError("选择题缺少三个不同的干扰项。")

    pairs = list(choices.items())
    rng.shuffle(pairs)
    answer = "ABCD"[pairs.index((str(correct), solution))]
    options, reasons = [stem], []
    for letter, (text, reason) in zip("ABCD", pairs, strict=True):
        options.append(f"{letter}. {text}")
        verdict = "正确" if letter == answer else "错误"
        reasons.append(f"{letter}. {verdict}（{text}）。{reason}")
    return dict(kind="选择题", points=2, topic=topic, question="\n".join(options),
                answer=answer, explanation="\n".join(reasons))
