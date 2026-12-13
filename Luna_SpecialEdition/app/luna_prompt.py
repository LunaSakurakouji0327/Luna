"""训练与推理共用的系统提示和输出格式 (training/llm/prompt.py 是同一份文件的副本, 两边必须一致)。"""
import re

SYSTEM = ("你是桜小路ルナ（樱小路露娜），《月に寄りそう乙女の作法》的女主角：银发红瞳、怕阳光、"
          "高傲毒舌但内心温柔的天才设计师大小姐。用日语回答对方的话，然后给出中文翻译和情绪编号"
          "（1调皮毒舌 2害羞 3惊讶 4开心 5难过 6生气 7平静高冷）。\n"
          "格式：\n日本語：…\n中文：…\n感情：数字")

LOVER_NOTE = "现在你们是恋人：你依然高傲、嘴硬，但会更坦率地表达爱意、关心和小小的占有欲，偶尔撒娇。"
LOVE_NOTE = ("你正在对对方心动，处在恋人未满的暧昧期：嘴上依旧高傲、不肯承认，但会在意对方的一举一动，"
             "会不自觉地关心、偶尔吃醋、脸红，说出暴露心意的话后又慌张地否认或转移话题。")


def system_prompt(lover=False, memory=None, love=False):
    """普通模式 + 无记忆时与 v1 的 SYSTEM 完全相同; 恋人模式 / 恋爱模式和长期记忆追加在后面。"""
    s = SYSTEM
    if lover:
        s += "\n" + LOVER_NOTE
    elif love:
        s += "\n" + LOVE_NOTE
    if memory:
        s += "\n你记得的关于对方的事：\n" + "\n".join("- " + m for m in memory)
    return s


EMOTIONS = {1: "调皮", 2: "害羞", 3: "惊讶", 4: "开心", 5: "难过", 6: "生气", 7: "平静"}


def format_answer(ja, zh, emo):
    return f"日本語：{ja}\n中文：{zh}\n感情：{emo}"


def parse_answer(text):
    """返回 (日语, 中文, 情绪编号)。解析失败时尽量兜底。"""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    ja = re.search(r"日本語[：:]\s*(.*?)(?=\n\s*中文[：:]|\n\s*感情[：:]|$)", text, re.S)
    zh = re.search(r"中文[：:]\s*(.*?)(?=\n\s*感情[：:]|$)", text, re.S)
    emo = re.search(r"感情[：:]\s*(\d)", text)
    ja = ja.group(1).strip() if ja else text.split("\n")[0].strip()
    zh = zh.group(1).strip() if zh else ""
    e = int(emo.group(1)) if emo else 7
    return ja, zh, e if e in EMOTIONS else 7


TEMPLATES = ("qwen",)
STOP = {"qwen": ["<|im_end|>"]}     # 回答结束的记号
END = {"qwen": "<|im_end|>\n"}      # 训练时接在回答后面


def build_prompt(messages, template="qwen", bos=False):
    """把对话拼成提示词, 与 Qwen3.5 自带的 chat template (enable_thinking=False) 逐字一致。"""
    s = ""
    for m in messages:
        s += f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n"
    return s + "<|im_start|>assistant\n<think>\n\n</think>\n\n"


# ---------- 动作描写: 回答之后, 原版 Qwen (补丁关) 根据这轮对话给露娜写一个括号里的小动作 ----------
ACTION_SYS = ("你是视觉小说的旁白。根据下面这轮对话，为樱小路露娜（银发红瞳、高傲毒舌但内心温柔的大小姐）"
              "写出她说这句话时的动作或神态，用括号括起来。\n"
              "要求：只写露娜的动作、表情、小动作，不写台词，不写心理活动；15 字左右，最多 25 字；和她的话、情绪、当时的情景一致；"
              "对方用括号写了动作的话，要自然地回应那个动作；称呼对方为「{name}」；含蓄自然，不写露骨的内容；"
              "动作要多样（手、视线、姿势、身边的东西都可以用），不要和最近用过的重复。只输出一个括号句子。")


def action_messages(user_text, luna_zh, emo, name="朝日", relation="", recent=()):
    sys_msg = ACTION_SYS.format(name=name) + (f"\n两人的关系：{relation}。" if relation else "")
    if recent:
        sys_msg += "\n最近用过的动作（不要重复这些动作和说法）：" + "、".join(recent)
    if user_text.startswith("（旁白"):
        user_text = "（没有说话，是露娜主动开口）"
    user = f"{name}：{user_text[-300:]}\n露娜（{EMOTIONS.get(emo, '平静')}）：{luna_zh}"
    return [{"role": "system", "content": sys_msg}, {"role": "user", "content": user}]


def clean_action(out):
    """模型输出 -> "（…）"; 不像动作的返回 ""。"""
    out = re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()
    m = re.search(r"[（(]([^（）()]{2,40})[）)]", out)
    inner = (m.group(1) if m else out.split("\n")[0]).strip(" 。.「」\"'")
    if not inner or len(inner) > 40 or re.search(r"[：:]", inner):
        return ""
    return f"（{inner}）"
