"""露娜桌宠 —— 主程序。双击根目录的「启动露娜.bat」即可运行。

流程: 用户输入 -> llama-server 上的露娜模型 (日语回复 + 中文翻译 + 情绪编号)
      -> 按情绪随机切换立绘 -> 用对应情绪的 GPT-SoVITS 模型合成语音并播放。

v2 起: llama-server 加载「原版 Qwen3.5-9B」+「露娜 LoRA 补丁」, 每次请求时决定补丁开不开:
      补丁开 (scale=1) = 露娜在说话;  补丁关 (scale=0) = 原版模型, 用来整理长期记忆。
      恋人模式 / 长期记忆都体现在系统提示里 (见 luna_prompt.system_prompt)。
"""
import difflib, glob, html, json, os, random, re, subprocess, sys, tempfile, threading, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # 内嵌版 python 不会自动加入脚本目录

from PySide6.QtCore import Qt, QPoint, Signal, QObject, QTimer
from PySide6.QtGui import QIcon, QPixmap, QFont, QColor, QPainter, QPainterPath, QAction, QPen, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QLineEdit, QVBoxLayout, QHBoxLayout,
                               QPushButton, QMenu, QSystemTrayIcon, QGraphicsDropShadowEffect, QDialog, QPlainTextEdit,
                               QDialogButtonBox, QFileDialog)
import winsound
import numpy as np

from skins import Skins
from senses import Ears, image_b64, IMG_EXT, DESCRIBE
from alive import Life, time_line, ALIVE_DEFAULTS
from luna_prompt import (EMOTIONS, STOP, parse_answer, format_answer, build_prompt, system_prompt,
                         action_messages, clean_action)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG_PATH = os.path.join(ROOT, "config.json")
CFG = json.load(open(CFG_PATH, encoding="utf-8"))
DEFAULTS = {"llm_lora": "", "lover_mode": False, "long_memory": True, "history_turns": 3,
            "llm_template": "qwen", "llm_ctx": 8192, "min_reply_chars": 4,
            "vision": True, "voice_input": True,
            "actions": True, "user_name": "朝日", "call_silence": 0.7, "barge_in": 2.0}   # actions: 括号里的动作描写; user_name: 露娜怎么称呼你; call_silence: 通话模式停顿几秒算说完   # vision: 看图片 (只有 Qwen 能看); voice_input: 🎤 语音输入   # llm_template: qwen (Qwen3.5)
# barge_in: 通话模式里你开口就打断露娜; 数字越大越不容易被打断 (外放时防止被她自己的回声打断), 0 = 关闭
for k, v in {**DEFAULTS, **ALIVE_DEFAULTS}.items():
    CFG.setdefault(k, v)
SCREEN_Q = ("这是用户电脑屏幕的截图（屏幕角落那个银发动漫少女是桌宠，不用描述她）。请用中文简洁说明：用户正在用什么软件、"
            "在做什么、屏幕上的主要内容是什么（有标题或关键文字就写出来）。100 字以内，只输出说明。")
LOG = os.path.join(ROOT, "logs"); os.makedirs(LOG, exist_ok=True)
MEM_PATH = os.path.join(ROOT, "memory.json")

# 露娜配色: 银紫色头发 / 红色瞳孔
SILVER, LAVENDER, DEEP, RED = "#E4E0EE", "#B9B1CF", "#2B2738", "#C8414B"
MIN_H, DEFAULT_H = 460, 640


def _kill_on_exit_job():
    """Windows 作业对象: 露娜主程序退出时 (哪怕是被强制关掉), 系统自动关掉放进来的后台服务,
    不会留下占着显存和端口的 llama-server / 语音服务。"""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

        class EXT(ctypes.Structure):
            _fields_ = [("Basic", BASIC), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        job = k32.CreateJobObjectW(None, None)
        info = EXT(); info.Basic.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not job or not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            return None
        return job
    except Exception:
        return None


JOB_HANDLE = _kill_on_exit_job()


def bind_to_app(p):
    """把后台进程放进作业对象 (失败也不影响使用, 只是退出时要靠 stop() 关掉)。"""
    if JOB_HANDLE:
        try:
            import ctypes
            ctypes.WinDLL("kernel32").AssignProcessToJobObject(ctypes.c_void_p(JOB_HANDLE), ctypes.c_void_p(int(p._handle)))
        except Exception:
            pass


def port_free(port):
    """本机这个端口现在能不能用 (上一个后台程序是不是彻底退出了)。"""
    import socket
    with socket.socket() as so:
        try: so.bind(("127.0.0.1", int(port))); return True
        except OSError: return False


def save_cfg():
    """把界面里改过的设置 (置顶 / 大小 / 模式 / 语音) 写回 config.json, 下次启动沿用。"""
    try:
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(CFG, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def http_json(url, data=None, timeout=120):
    req = urllib.request.Request(url, json.dumps(data).encode() if data is not None else None,
                                 {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


# ====================== 长期记忆 ======================
MEM_SYS = """你是一个记忆整理助手。下面是用户与角色“露娜”的一轮对话，以及目前已经记住的关于用户的事实。
请找出这轮对话里【关于用户本人】、值得长期记住的新信息：名字或希望被怎么称呼、生日、年龄、职业或学校、住在哪里、喜欢和讨厌的东西、宠物、家人朋友、重要经历、计划和约定、用户明确要求记住的事。
规则：
- 每条写成以“对方”开头的简短中文陈述句，例如“对方的名字叫小林”“对方喜欢草莓蛋糕”“对方2026年12月19日要考驾照”。
- 相对日期（明天、下周六……）要按“今天的日期”换算成具体日期。
- 只记用户说的关于自己的事实；不记露娜说的话，不记寒暄、玩笑、一时的情绪和状态（如“今天有点累”）。
- 已经记住的不要重复；如果新信息和某条旧记忆矛盾或更新了它，放进 update。
- 没有值得记的就输出空列表。
只输出 JSON：{"add": ["…"], "update": [{"old": "旧记忆原文", "new": "新记忆"}]}"""



_SEP = r"[、，,！!？?…。\s～〜っッー]*"
_LOOP = re.compile(r"([^、，,！!？?…。\s～〜]{2,8}?)(?:" + _SEP + r"\1){3,}|(\S)\2{7,}", re.S)


def looping(s):
    """同一小段 (2-8 字) 连续出现 4 次以上, 或同一个字连着 8 个以上 = 复读失控。"""
    return bool(_LOOP.search(s))


def copied(ja, olds):
    """和最近某句回答大部分相同 (短句被长句包含也算) = 照抄。"""
    strip = lambda t: re.sub(r"[…。、，,！!？?\s・ー～〜っ]", "", t)
    a = strip(ja)
    for o in olds:
        b = strip(o)
        if min(len(a), len(b)) < 5:
            continue
        m = sum(x.size for x in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
        if m / min(len(a), len(b)) >= 0.7:
            return True
    return False


def unloop(s):
    """把连续复读压成两次: ちゅ、ちゅ、ちゅ、ちゅ… -> ちゅ、ちゅ…"""
    return _LOOP.sub(lambda m: (m.group(1) + "、" + m.group(1) + "…") if m.group(1) else m.group(2) * 4 + "…", s)

class Memory:
    """长期记忆: memory.json 里的一条条事实。每次对话只挑几条相关的放进提示词。"""

    def __init__(self):
        self.lock = threading.Lock()
        try:
            self.items = json.load(open(MEM_PATH, encoding="utf-8"))
        except Exception:
            self.items = []

    def save(self):
        with open(MEM_PATH, "w", encoding="utf-8") as f:
            json.dump(self.items, f, ensure_ascii=False, indent=1)

    def texts(self):
        return [m["text"] for m in self.items]

    def set_texts(self, lines):
        old = {m["text"]: m for m in self.items}
        with self.lock:
            self.items = [old.get(t, {"text": t, "t": time.strftime("%Y-%m-%d")}) for t in lines if t.strip()]
            self.save()

    def pick(self, text, k=3):
        """名字/称呼 + 与这句话最相关的几条 + 最新一条, 最多 5 条 (训练时每次是 1~3 条)。"""
        items = self.texts()
        if not items: return []
        grams = lambda s: {s[i:i + 2] for i in range(len(s) - 1)}
        q = grams(re.sub(r"\s", "", text))
        name = [m for m in items if re.search(r"名字|称呼|叫我|叫做|被叫|叫他|叫她", m)][-1:]
        scored = sorted(((len(q & grams(m.replace("对方", ""))), i, m) for i, m in enumerate(items)), reverse=True)
        rel = [m for s, i, m in scored if s > 0][:k]
        out = []
        for m in name + rel + items[-1:]:
            if m not in out: out.append(m)
        return out[:5]

    def apply(self, add, update):
        with self.lock:
            changed = False
            for u in update or []:
                for m in self.items:
                    if isinstance(u, dict) and m["text"] == u.get("old") and u.get("new"):
                        m["text"], m["t"] = u["new"], time.strftime("%Y-%m-%d"); changed = True
            have = set(self.texts())
            for a in add or []:
                if isinstance(a, str) and a.strip() and a not in have and len(a) < 80:
                    self.items.append({"text": a.strip(), "t": time.strftime("%Y-%m-%d")}); changed = True
            self.items = self.items[-100:]
            if changed: self.save()
            return changed


class Bridge(QObject):
    reply = Signal(str, str, int)     # 日语, 中文, 情绪
    audio = Signal(str)               # wav 路径
    status = Signal(str)
    memo = Signal(str)                # 记住了新东西时的小提示
    heard = Signal(str)               # 语音识别出的文字
    asr_state = Signal(str)           # 录音 / 识别状态提示
    action = Signal(str)              # 动作描写 "（…）"
    done = Signal()                   # 这一轮全部结束 (回答 + 语音都好了)


class Backend:
    """管理 llama-server 与语音服务, 所有耗时操作都在后台线程里做。"""

    def __init__(self, bridge):
        self.b = bridge
        self.history = []
        self.procs = []
        self.llm_ready = self.tts_ready = False
        self.gaming = False                  # 游戏模式: 两个后台程序关掉, 显存全部还给游戏
        self.swap = threading.Lock()         # 卸载 / 重新加载不能同时进行 (连点开关时排队)
        self.voice = CFG["voice_enabled"]
        self.lover = CFG["lover_mode"]
        self.memory = Memory()
        self.url = f"http://127.0.0.1:{CFG['llm_port']}"
        self.lora = bool(CFG["llm_lora"]) and os.path.exists(os.path.join(ROOT, CFG["llm_lora"]))
        # 看图片: Qwen3.5 自带视觉能力, 需要 llm\mmproj-*.gguf (视觉部分)
        mm = sorted(glob.glob(os.path.join(ROOT, "llm", "mmproj-*.gguf")))
        self.mmproj = mm[0] if mm else None
        self.vision = bool(CFG["vision"] and self.mmproj and CFG["llm_template"] == "qwen")

    # ---------- 启动 ----------
    def start(self):
        threading.Thread(target=self._start_llm, daemon=True).start()
        threading.Thread(target=self._start_tts, daemon=True).start()

    def _start_llm(self):
        exe = os.path.join(ROOT, "llm", "llama.cpp", "llama-server.exe")
        model = os.path.join(ROOT, CFG["llm_model"])
        if not os.path.exists(model):
            self.b.status.emit(f"找不到露娜模型 {CFG['llm_model']}"); return
        cmd = [exe, "-m", model, "--host", "127.0.0.1", "--port", str(CFG["llm_port"]),
               "-ngl", str(CFG["llm_gpu_layers"]), "-c", str(CFG["llm_ctx"]), "-np", "1"]
        if self.lora:   # 露娜补丁先加载但不默认生效, 每次请求自己决定开关
            cmd += ["--lora", os.path.join(ROOT, CFG["llm_lora"]), "--lora-init-without-apply"]
        if self.vision:
            cmd += ["--mmproj", self.mmproj]
        log = open(os.path.join(LOG, "llm_server.log"), "w", encoding="utf-8")
        env = dict(os.environ, LLAMA_MEDIA_MARKER="<__media__>")   # 图片占位符固定成 <__media__> (新版默认是随机的)
        p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        self.procs.append(p); bind_to_app(p)
        for _ in range(300):
            time.sleep(1)
            if p.poll() is not None:
                if not self.gaming: self.b.status.emit("语言模型启动失败，详见 logs/llm_server.log")
                return
            try:
                if http_json(self.url + "/health", timeout=2).get("status") == "ok":
                    self.llm_ready = True; self._update_status(); return
            except Exception:
                pass

    def _update_status(self):
        if self.llm_ready and self.tts_ready: self.b.status.emit("")
        elif self.llm_ready: self.b.status.emit("语音引擎加载中…（可以先打字聊天）")

    def _start_tts(self):
        py = os.path.join(ROOT, "engine", "runtime", "python.exe")
        if not os.path.exists(py):
            self.b.status.emit("找不到语音引擎 engine，语音已关闭"); return
        log = open(os.path.join(LOG, "tts_server.log"), "w", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", LUNA_TTS_PORT=str(CFG["tts_port"]))
        p = subprocess.Popen([py, "-s", os.path.join(ROOT, "app", "tts_server.py")], stdout=log,
                             stderr=subprocess.STDOUT, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        self.procs.append(p); bind_to_app(p)
        for _ in range(300):
            time.sleep(1)
            if p.poll() is not None:
                if not self.gaming: self.b.status.emit("语音引擎启动失败，详见 logs/tts_server.log")
                return
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{CFG['tts_port']}/", timeout=2)
                self.tts_ready = True; self._update_status(); return
            except Exception:
                pass

    def stop(self):
        for p in self.procs:
            if p.poll() is None: p.kill()

    # ---------- 游戏模式: 卸下 / 重新加载模型 ----------
    def unload(self):
        """关掉 llama-server 和语音服务 (显存全部释放), 窗口和这次的聊天记录都留着。"""
        with self.swap:
            self.gaming = True
            self.llm_ready = self.tts_ready = False
            self.stop()
            for p in self.procs:
                try: p.wait(10)
                except Exception: pass
            self.procs = []

    def reload(self):
        """关掉游戏模式: 等端口空出来, 再把两个后台程序启动起来 (模型在缓存里, 约 10 秒)。"""
        with self.swap:
            if self.procs: return            # 已经在运行 (连点了两次)
            self.gaming = False
            for port in (CFG["llm_port"], CFG["tts_port"]):
                for _ in range(50):
                    if port_free(port): break
                    time.sleep(0.2)
            self.b.status.emit("正在唤醒露娜…")
            self.start()

    def _complete(self, prompt, luna=True, images=None, **kw):
        if images:   # 图片: 提示词里每个 <__media__> 换成一张图
            prompt = {"prompt_string": prompt, "multimodal_data": images}
        body = {"prompt": prompt, "cache_prompt": True, **kw}
        if self.lora:
            body["lora"] = [{"id": 0, "scale": 1.0 if luna else 0.0}]
        return http_json(self.url + "/completion", body, timeout=300)["content"]

    # ---------- 对话 ----------
    def ask(self, text, image=None, src=None):
        threading.Thread(target=self._ask, args=(text, image, src), daemon=True).start()

    def look_and_talk(self, b64, clock, desc):
        """偷看屏幕: 原版模型看截图 -> 露娜针对你在做的事说一句。"""
        try:
            seen = self.see(b64, SCREEN_Q)
        except Exception:
            self.b.done.emit(); return
        self._ask(f"（旁白：现在是 {clock}。你偷偷看了一眼对方的电脑屏幕，对方{desc or '正在用电脑'}。屏幕上：{seen}。"
                  f"请你针对对方正在做的事，主动对对方说一句话。）", None, "screen")

    def see(self, b64, question=DESCRIBE):
        """关掉露娜补丁, 用原版 Qwen3.5 看图, 返回中文描述。露娜本人只读这段描述 (她的补丁是纯文字训练的)。"""
        prompt = build_prompt([{"role": "user", "content": "<__media__>\n" + question}], "qwen")
        out = self._complete(prompt, luna=False, images=[b64], n_predict=260, temperature=0.2, stop=STOP["qwen"])
        return re.sub(r"\s+", " ", out).strip()[:400]

    def _ask(self, *a):
        try:
            self._ask_body(*a)
        finally:
            self.b.done.emit()             # 通话模式靠它知道露娜说完了

    def _ask_body(self, text, image=None, src=None):
        if self.gaming:
            self.b.reply.emit("……今は休んでいる。", "……我在休息。（🎮 游戏模式：模型已卸下，右键关掉游戏模式就能叫醒我）", 7); return
        if not self.llm_ready:
            self.b.reply.emit("……少し待て。", "……稍等一下。（模型还在加载）", 7); return
        said, seen = text, None
        if image:
            if not self.vision:
                self.b.reply.emit("……画像？私には見えないぞ。", "……图片？我看不到哦。（当前模型不能看图）", 3); return
            self.b.status.emit("露娜在看图片…")
            try:
                seen = self.see(image)
            except Exception as e:
                self.b.status.emit(f"看图失败: {e}"); seen = "（图片没能看清）"
            self.b.status.emit("")
            text = f"（对方给你看了一张图片。图片内容：{seen}）\n{text or '你看这个。'}"
        mem = self.memory.pick(text) if CFG["long_memory"] else []
        sys_msg = {"role": "system", "content": system_prompt(self.lover, mem) + "\n" + time_line()}
        min_len = int(CFG["min_reply_chars"])
        real_len = lambda s: len(re.sub(r"[…。、！？!?\s・ー～〜]", "", s))
        recent = [m["content"] for m in self.history[-2 * 6:] if m["role"] == "assistant"]

        def problem(ja):
            """回答有问题就返回原因: 太短 / 内部复读 (ちゅ、ちゅ、ちゅ…) / 和最近的回答几乎一样。"""
            if real_len(ja) < min_len:
                return "short"
            if looping(ja):
                return "loop"
            if copied(ja[:120], [parse_answer(r)[0] for r in recent]):
                return "copy"
            return None

        try:
            # 模型是按「上一句 -> 露娜」单轮训练的, 带太多聊天历史时会照抄历史里的回答。
            # DRY 采样惩罚「复制上下文里已出现过的片段」; 回答太短 / 复读 / 和最近回答几乎一样就重新生成,
            # 重试时逐步少带聊天历史 (全部 -> 最近 1 轮 -> 不带)。
            turns = CFG["history_turns"]
            best = None
            for attempt, keep in enumerate((turns, min(1, turns), 0, 0)):
                hist = self.history[-2 * keep:] if keep else []
                msgs = [sys_msg] + hist + [{"role": "user", "content": text}]
                out = self._complete(build_prompt(msgs, CFG["llm_template"]), n_predict=200,
                                     temperature=CFG["temperature"] + 0.1 * attempt,
                                     top_p=0.9, min_p=0.05, repeat_penalty=1.1, repeat_last_n=256,
                                     dry_multiplier=0.8, dry_base=1.75, dry_allowed_length=3,
                                     dry_penalty_last_n=int(CFG["llm_ctx"]), stop=STOP[CFG["llm_template"]])
                ja, zh, emo = parse_answer(out)
                why = problem(ja)
                if why is None:
                    break
                if why != "copy" and best is None:
                    best = (ja, zh, emo)
            else:   # 4 次都不理想: 用一个不是照抄的; 复读的部分剪掉
                if best:
                    ja, zh, emo = best
                ja, zh = unloop(ja), unloop(zh)
        except Exception as e:
            self.b.reply.emit("……", "（游戏模式：这句回答被打断了）" if self.gaming else f"（连接露娜的大脑失败：{e}）", 7); return
        if problem(ja) is None:   # 有问题的回答 (太短 / 复读 / 重复) 不放进聊天历史, 免得越带越歪
            self.history += [{"role": "user", "content": text},
                             {"role": "assistant", "content": format_answer(ja[:120], zh[:120], emo)}]
        with open(os.path.join(LOG, "chat.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.strftime("%F %T"), "mode": "lover" if self.lover else "normal", "alive": src,
                                "user": said, "image": seen, "ja": ja, "zh": zh, "emo": emo, "memory_used": mem},
                               ensure_ascii=False) + "\n")
        self.b.reply.emit(ja, zh, emo)
        mem_ok = False
        if CFG["long_memory"] and self.lora and not src:   # 露娜主动说的话不用整理记忆
            mem_ok = True
        threading.Thread(target=self._after, args=(text, zh, emo, said or text, mem_ok), daemon=True).start()
        if self.voice and self.tts_ready and ja.strip("…。、 "):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{CFG['tts_port']}/tts",
                                             json.dumps({"text": ja, "emotion": emo}).encode(),
                                             {"Content-Type": "application/json"})
                wav = urllib.request.urlopen(req, timeout=120).read()
                path = os.path.join(tempfile.gettempdir(), f"luna_{int(time.time()*1000)}.wav")
                open(path, "wb").write(wav)
                self.b.audio.emit(path)
            except Exception as e:
                if not self.gaming: self.b.status.emit(f"语音合成失败: {e}")

    def _after(self, text, zh, emo, said, mem_ok):
        """回答之后在后台做 (和语音合成同时进行): 写动作描写 -> 整理长期记忆。"""
        if CFG["actions"] and self.lora:
            try:
                a = self._action(text, zh, emo)
                if a:
                    self.b.action.emit(a)
                    with open(os.path.join(LOG, "chat.log"), "a", encoding="utf-8") as f:
                        f.write(json.dumps({"t": time.strftime("%F %T"), "act": a}, ensure_ascii=False) + "\n")
            except Exception:
                pass
        if mem_ok:
            self._remember(said, zh)

    def _action(self, text, zh, emo):
        """关掉露娜补丁, 让原版 Qwen 给这句回答配一个括号里的小动作。"""
        rel = "恋人" if self.lover else ("恋人未满的暧昧期" if getattr(self, "love", False) else "")
        self.recent_acts = getattr(self, "recent_acts", [])[-4:]
        msgs = action_messages(text, zh, emo, CFG["user_name"], rel, self.recent_acts)
        out = self._complete(build_prompt(msgs, "qwen"), luna=False, n_predict=48, temperature=0.9,
                             top_p=0.95, stop=STOP["qwen"] + ["\n"])
        a = clean_action(out)
        if a: self.recent_acts.append(a)
        return a

    def _remember(self, user_text, luna_zh):
        """关掉露娜补丁, 让原版模型判断这轮对话里有没有值得长期记住的事。"""
        try:
            known = "\n".join("- " + m for m in self.memory.texts()[-40:]) or "（暂无）"
            wd = "一二三四五六日"[time.localtime().tm_wday]
            user = (f"今天的日期：{time.strftime('%Y年%m月%d日')} 星期{wd}（“这周X”指本周、“下周X”指下一周的星期X）\n已经记住的：\n{known}\n\n"
                    f"本轮对话：\n用户：{user_text}\n露娜：{luna_zh}")
            out = self._complete(build_prompt([{"role": "system", "content": MEM_SYS}, {"role": "user", "content": user}], CFG["llm_template"]),
                                 luna=False, n_predict=200, temperature=0, stop=STOP[CFG["llm_template"]])
            m = re.search(r"\{.*\}", out, re.S)
            if not m: return
            d = json.loads(m.group())
            added = [a for a in d.get("add", []) if isinstance(a, str)]
            if self.memory.apply(added, d.get("update", [])):
                with open(os.path.join(LOG, "memory.log"), "a", encoding="utf-8") as f:
                    f.write(json.dumps({"t": time.strftime("%F %T"), "user": user_text, **d}, ensure_ascii=False) + "\n")
                self.b.memo.emit("（露娜记住了：" + "；".join((added or [u.get("new", "") for u in d.get("update", [])])[:2]) + "）")
        except Exception:
            pass


# ====================== 界面 ======================
class Dialog(QWidget):
    """半透明对话框。"""

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath(); path.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), 16, 16)
        p.fillPath(path, QColor(43, 39, 56, 205))
        p.setPen(QColor(185, 177, 207, 200)); p.drawPath(path)


class Grip(QWidget):
    """对话框下角的小三角, 按住拖动可以缩放整个桌宠。side = 'right' 或 'left'。"""

    def __init__(self, pet, side):
        super().__init__(pet.box)
        self.pet, self.side = pet, side
        self.setFixedSize(18, 18)
        self.setCursor(Qt.SizeFDiagCursor if side == "right" else Qt.SizeBDiagCursor)
        self.setToolTip("拖动调整大小")
        self.start = None

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(185, 177, 207, 230), 1.6))
        for d in (5, 9, 13):
            if self.side == "right": p.drawLine(17 - d, 16, 17, 16 - d)
            else: p.drawLine(1, 16 - d, 1 + d, 16)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.start = (e.globalPosition().toPoint(), self.pet.H, self.pet.geometry())

    def mouseMoveEvent(self, e):
        if not self.start: return
        p0, h0, g0 = self.start
        d = e.globalPosition().toPoint() - p0
        dx = d.x() if self.side == "right" else -d.x()
        # 向外下方拖 = 放大; 横向和纵向取变化更大的那个, 保持立绘比例
        dh = max(d.y(), dx / 0.72, key=abs)
        self.pet.relayout(int(h0 + dh), anchor_right=(self.side == "left"), g0=g0)

    def mouseReleaseEvent(self, e):
        if self.start:
            self.start = None
            self.pet.relayout(self.pet.H, smooth=True)
            CFG["window_height"] = self.pet.H; save_cfg()


class MemoryDialog(QDialog):
    def __init__(self, parent, memory):
        super().__init__(parent)
        self.memory = memory
        self.setWindowTitle("露娜的长期记忆")
        self.resize(460, 420)
        lay = QVBoxLayout(self)
        tip = QLabel("一行一条。露娜会在聊天中自动记住关于你的事（名字、生日、喜好、约定……），\n"
                     "你也可以在这里直接修改、补充或删除。写法建议以“对方”开头，例如：对方的名字叫小林")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.edit = QPlainTextEdit("\n".join(memory.texts()))
        self.edit.setFont(QFont("Microsoft YaHei UI", 10))
        lay.addWidget(self.edit)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("保存")
        bb.button(QDialogButtonBox.Cancel).setText("取消")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def accept(self):
        self.memory.set_texts([l.strip().lstrip("-").strip() for l in self.edit.toPlainText().splitlines()])
        super().accept()


class LunaPet(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Luna")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.apply_flags(CFG["always_on_top"], show=False)
        self.drag = None
        self.cur_img = None
        self.pix_cache = {}
        self.skins = Skins()                     # 皮肤 + 表情分类 (skins\\ 文件夹)
        self.skin = self.skins.valid(CFG.get("skin", ""))
        self.last_emo = 7

        self.sprite = QLabel(self); self.sprite.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
        self.box = Dialog(self)
        lay = QVBoxLayout(self.box); lay.setContentsMargins(18, 12, 18, 12); lay.setSpacing(6)
        top = QHBoxLayout()
        self.name = QLabel()
        self.emo_tag = QLabel("")
        self.btn_voice = self._btn("🔊", self.toggle_voice, "语音开/关")
        top.addWidget(self.name); top.addWidget(self.emo_tag); top.addStretch(1)
        top.addWidget(self.btn_voice)
        top.addWidget(self._btn("—", self.hide_to_tray, "隐藏露娜（收到右下角托盘，单击托盘里的「露」图标叫她回来）"))
        top.addWidget(self._btn("✕", self.close, "退出"))
        lay.addLayout(top)
        self.ja = QLabel(); self.ja.setWordWrap(True)
        self.zh = QLabel(); self.zh.setWordWrap(True)
        lay.addWidget(self.ja); lay.addWidget(self.zh); lay.addStretch(1)
        self.input = QLineEdit(); self.input.setPlaceholderText("和露娜说点什么…（回车发送，括号里可以写动作）")
        self.input.returnPressed.connect(self.send)
        row = QHBoxLayout(); row.setSpacing(2); row.addWidget(self.input, 1)
        self.btn_img = self._btn("🖼", self.pick_image, "给露娜看图片（也可以 Ctrl+V 粘贴截图，或把图片拖到露娜身上）")
        self.btn_mic = self._btn("🎤", self.toggle_mic, "语音输入：点一下开始说话，说完再点一下（或停顿 2 秒自动结束）")
        self.btn_call = self._btn("📞", self.toggle_call, "通话模式：麦克风一直开着，说一句她回一句，不用再按按钮（再点一下挂断）")
        row.addWidget(self.btn_img); row.addWidget(self.btn_mic); row.addWidget(self.btn_call)
        lay.addLayout(row)
        self.pending_img = None
        QShortcut(QKeySequence.Paste, self.input, self.paste, context=Qt.WidgetShortcut)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.interrupt)   # Esc: 让露娜别说了
        self.setAcceptDrops(True)
        self.status = QLabel("")
        lay.addWidget(self.status)
        sh = QGraphicsDropShadowEffect(blurRadius=24, offset=QPoint(0, 4)); sh.setColor(QColor(0, 0, 0, 120))
        self.box.setGraphicsEffect(sh)
        self.grips = [Grip(self, "left"), Grip(self, "right")]

        self.bridge = Bridge()
        self.bridge.reply.connect(self.on_reply)
        self.bridge.audio.connect(self.on_audio)
        self.bridge.status.connect(self.status.setText)
        self.bridge.memo.connect(self.on_memo)
        self.bridge.heard.connect(self.on_heard)
        self.bridge.asr_state.connect(self.on_asr_state)
        self.bridge.action.connect(self.on_action)
        self.bridge.done.connect(self.on_done)
        self.thinking = 0                        # 还没说完的回答有几个 (露娜在想 / 在合成语音)
        self.speaking_until = 0.0                # 露娜的语音大概播到什么时候
        self.play_env, self.play_t0 = None, 0.0  # 正在播的语音每 0.032 秒的音量 (判断打断用)
        self.cur_zh, self.reply_n = "", 0
        self.zh.setTextFormat(Qt.RichText)
        self.backend = Backend(self.bridge)
        self.ears = Ears(self.bridge.heard.emit, self.bridge.asr_state.emit) if CFG["voice_input"] else None
        self.btn_mic.setVisible(bool(self.ears and self.ears.ok))
        self.btn_call.setVisible(bool(self.ears and self.ears.ok))
        self.btn_img.setVisible(self.backend.vision)
        self.update_voice_btn()
        self.update_name()

        self.H = 0
        self.relayout(int(CFG.get("window_height", DEFAULT_H)), smooth=True)
        scr = QApplication.primaryScreen().availableGeometry()
        self.move(scr.right() - self.width() - 40, scr.bottom() - self.height() - 10)
        self.set_expression(7)
        self.ja.setText("……何か用か？")
        self.zh.setText("……有什么事吗？")
        self.status.setText("正在唤醒露娜（首次启动需要约半分钟加载模型）…")
        if not self.backend.lora:
            self.status.setText("正在唤醒露娜…（未找到 v2 补丁：恋人模式与长期记忆不可用）")
        self.backend.start()
        self.make_tray()
        self.last_chat = 0.0                     # 上次和露娜聊天的时间
        self.life = Life(CFG, self.alive_say, self.alive_look, self.alive_busy)
        self.life_timer = QTimer(self); self.life_timer.timeout.connect(self.alive_tick); self.life_timer.start(30_000)

    # ---------- 活过来: 主动说话 ----------
    def alive_tick(self):
        if self.backend.llm_ready:
            try: self.life.tick()
            except Exception as e: print('alive tick error', e)

    def alive_busy(self):
        return (not self.input.isEnabled() or bool(self.input.text().strip()) or self.pending_img is not None
                or (self.ears is not None and (self.ears.recording or self.ears.hold))
                or time.time() - self.last_chat < 180 or time.time() < self.speaking_until)

    def alive_say(self, narration, src):
        self.thinking += 1
        self.backend.ask(narration, None, src)

    def alive_look(self, clock, desc):
        if not self.backend.vision: return
        b64 = image_b64(QApplication.primaryScreen().grabWindow(0).toImage())   # 截图只在内存里, 不保存
        if b64:
            self.thinking += 1
            threading.Thread(target=self.backend.look_and_talk, args=(b64, clock, desc), daemon=True).start()

    def toggle_alive(self):
        CFG["alive"] = not CFG["alive"]; save_cfg()
        self.on_memo("露娜会主动找你说话了" if CFG["alive"] else "免打扰：露娜不会主动说话了")

    def toggle_screen(self):
        CFG["screen_watch"] = not CFG["screen_watch"]; save_cfg()
        self.on_memo(f"露娜每 {CFG['screen_watch_min']} 分钟会偷看一眼屏幕" if CFG["screen_watch"] else "露娜不再看屏幕了")

    # ---------- 「—」隐藏到托盘 ----------
    def make_tray(self):
        pm = QPixmap(64, 64); pm.fill(Qt.transparent)
        p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(DEEP)); p.setPen(QPen(QColor(RED), 4)); p.drawEllipse(3, 3, 58, 58)
        f = QFont("Microsoft YaHei"); f.setPixelSize(34); f.setBold(True); p.setFont(f); p.setPen(QColor(SILVER))
        p.drawText(pm.rect(), Qt.AlignCenter, "露"); p.end()
        self.tray = QSystemTrayIcon(QIcon(pm), self)
        self.tray.setToolTip("露娜（单击：显示 / 隐藏）")
        m = QMenu(self)
        m.addAction("显示露娜", self.show_from_tray)
        m.addAction("隐藏露娜", self.hide_to_tray)
        self.tray_game = m.addAction("🎮 游戏模式（卸下模型）", self.toggle_game); self.tray_game.setCheckable(True)
        m.addSeparator()
        m.addAction("退出", self.close)
        self.tray.setContextMenu(m); self.tray_menu = m
        self.tray.activated.connect(lambda r: (self.hide_to_tray() if self.isVisible() else self.show_from_tray())
                                    if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()
        self.tray_tip_shown = False

    def toggle_game(self):
        """🎮 游戏模式: 关掉两个后台程序把显存还给游戏 (窗口、聊天记录、长期记忆都留着); 再点一次重新加载。"""
        b = self.backend
        if not b.gaming:
            if self.ears and self.ears.in_call: self.toggle_call()        # 先挂断通话
            if self.ears: self.ears.recording = False
            self.interrupt()
            b.gaming = True                                              # 马上生效, 卸载在后台做
            threading.Thread(target=b.unload, daemon=True).start()
            self.set_expression(7)
            self.ja.setText("……ゲームか。好きにしろ。終わったら呼べ。")
            self.zh.setText("……要打游戏？随你。结束了再叫我。")
            self.status.setText("🎮 游戏模式：模型已从显卡卸下（右键「游戏模式」或托盘菜单关掉）")
        else:
            threading.Thread(target=b.reload, daemon=True).start()
            self.set_expression(4)
            self.ja.setText("……やっと終わったか。少し待て、今起きる。")
            self.zh.setText("……终于结束了？等一下，我这就醒。")
            self.status.setText("正在唤醒露娜…（约 10 秒）")
        for btn in (self.btn_mic, self.btn_call, self.btn_img):
            btn.setEnabled(not b.gaming)
        self.tray_game.setChecked(b.gaming)
        self.update_name()

    def hide_to_tray(self):
        self.hide()
        if not self.tray_tip_shown:
            self.tray_tip_shown = True
            self.tray.showMessage("露娜在这里", "……别忘了我。点右下角这个图标就能叫我回来。", QSystemTrayIcon.Information, 4000)

    def show_from_tray(self):
        self.show(); self.raise_(); self.activateWindow()

    def _btn(self, text, fn, tip):
        b = QPushButton(text); b.setToolTip(tip); b.setFixedSize(26, 24); b.clicked.connect(fn)
        b.setStyleSheet(f"QPushButton{{color:{SILVER}; background:transparent; border:none; font-size:14px;}}"
                        f"QPushButton:hover{{color:{RED};}}")
        return b

    # ---------- 窗口: 置顶 / 大小 ----------
    def apply_flags(self, on_top, show=True):
        flags = Qt.FramelessWindowHint | Qt.Tool
        if on_top: flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if show: self.show()

    def toggle_on_top(self):
        CFG["always_on_top"] = not CFG["always_on_top"]; save_cfg()
        pos = self.pos()
        self.apply_flags(CFG["always_on_top"])
        self.move(pos)

    def relayout(self, H, anchor_right=False, g0=None, smooth=False):
        """按窗口高度 H 重新排版 (立绘、对话框、字号一起缩放)。"""
        scr = QApplication.primaryScreen().availableGeometry()
        H = max(MIN_H, min(H, scr.height() - 20))
        if H == self.H and not smooth: return
        self.H = H
        W = int(H * 0.72)
        s = max(0.85, min(1.35, H / DEFAULT_H))      # 字号缩放
        self.sprite_h = int(H * 0.70)
        self.sprite.setFixedSize(W, self.sprite_h); self.sprite.move(0, 0)
        box_h = H - self.sprite_h + 40
        self.box.setGeometry(6, self.sprite_h - 40, W - 12, box_h)
        self.grips[0].move(2, box_h - 20); self.grips[1].move(W - 12 - 20, box_h - 20)
        self.name.setStyleSheet(f"color:{SILVER}; font-weight:bold; font-size:{int(14*s)}px;")
        self.emo_tag.setStyleSheet(f"color:white; background:{RED}; border-radius:8px; padding:1px 8px; font-size:{int(11*s)}px;")
        self.ja.setStyleSheet(f"color:white; font-size:{int(15*s)}px; font-family:'Yu Gothic UI';")
        self.zh.setStyleSheet(f"color:{LAVENDER}; font-size:{int(13*s)}px; font-family:'Microsoft YaHei UI';")
        self.input.setStyleSheet(
            f"QLineEdit{{background:rgba(228,224,238,40); color:white; border:1px solid {LAVENDER};"
            f"border-radius:10px; padding:{int(6*s)}px 10px; font-size:{int(13*s)}px;}} QLineEdit:focus{{border:1px solid {SILVER};}}")
        self.status.setStyleSheet(f"color:#E8A0A6; font-size:{int(11*s)}px;")
        g = g0 or self.geometry()
        self.setFixedSize(W, H + 10)
        if anchor_right:   # 从左下角拖: 右边不动
            self.move(g.x() + g.width() - W, g.y())
        self.show_sprite(smooth)

    def show_sprite(self, smooth=True):
        if not self.cur_img: return
        if self.cur_img not in self.pix_cache: self.pix_cache[self.cur_img] = QPixmap(self.cur_img)
        mode = Qt.SmoothTransformation if smooth else Qt.FastTransformation
        self.sprite.setPixmap(self.pix_cache[self.cur_img].scaled(self.sprite.width(), self.sprite_h, Qt.KeepAspectRatio, mode))

    def wheelEvent(self, e):   # Ctrl + 滚轮 也能缩放
        if e.modifiers() & Qt.ControlModifier:
            self.relayout(self.H + (30 if e.angleDelta().y() > 0 else -30), smooth=True)
            CFG["window_height"] = self.H; save_cfg()

    # ---------- 表情 / 名字 ----------
    def set_expression(self, emo):
        self.last_emo = emo
        self.cur_img, name = self.skins.pick(self.skin, emo, self.cur_img)
        self.show_sprite()
        self.emo_tag.setText(name or EMOTIONS.get(emo, ""))

    def set_skin(self, sid):
        self.skin = CFG["skin"] = sid; save_cfg()
        self.set_expression(self.last_emo)

    def update_name(self):
        QTimer.singleShot(0, lambda: self.backend.gaming and not self.name.text().endswith("🎮")
                          and self.name.setText(self.name.text() + "  🎮"))
        self.name.setText("ルナ  露娜" + ("  ♥" if self.backend.lover else ""))

    # ---------- 对话 ----------
    def send(self):
        t = self.input.text().strip()
        img, self.pending_img = self.pending_img, None
        if not t and not img: return
        self.thinking += 1
        self.input.clear(); self.input.setEnabled(False); self.btn_img.setText("🖼")
        self.last_chat = time.time()
        self.ja.setText("……"); self.zh.setText("")
        self.backend.ask(t, img)

    # ---------- 语音输入 ----------
    def toggle_mic(self):
        if not self.ears: return
        if not self.ears.recording and time.time() < self.speaking_until:
            self.interrupt()                      # 露娜还在说: 点麦克风 = 打断她
        self.ears.toggle()
        self.btn_mic.setText("⏹" if self.ears.recording else "🎤")

    def on_asr_state(self, text):
        self.status.setText(text)
        if self.ears and not self.ears.recording: self.btn_mic.setText("🎤")
        if self.ears and not self.ears.in_call:
            self.btn_call.setText("📞"); self.btn_mic.setEnabled(True)

    def on_heard(self, text):
        self.btn_mic.setText("🎤")
        if text:
            if self.input.isEnabled():
                self.input.setText(text); self.send()
            else:                                 # 露娜还在回答上一句: 先放进输入框
                self.input.setText(text)
        if self.ears: self.ears.hold = False      # 通话模式: 交给 thinking 接着挡住麦克风

    # ---------- 通话模式: 说一句回一句 ----------
    def toggle_call(self):
        if not self.ears: return
        if self.ears.in_call:
            self.ears.stop_call(); self.btn_call.setText("📞"); self.btn_mic.setEnabled(True)
            self.status.setText(""); return
        self.ears.recording = False
        busy = lambda: self.thinking > 0 or time.time() < self.speaking_until + 0.3
        if self.ears.start_call(busy, float(CFG["call_silence"]), play_level=self.play_level,
                                interrupt=self.interrupt, barge=float(CFG["barge_in"])):
            self.btn_call.setText("📴"); self.btn_mic.setEnabled(False)

    def on_done(self):
        self.thinking = max(0, self.thinking - 1)

    def on_action(self, a):
        self.zh.setText(f'<span style="color:{SILVER}; font-style:italic;">{html.escape(a)}</span> {html.escape(self.cur_zh)}')

    # ---------- 给露娜看图片 ----------
    def attach(self, src):
        b64 = image_b64(src)
        if not b64: self.status.setText("这张图片打不开"); return
        self.pending_img = b64; self.btn_img.setText("📎")
        self.status.setText("已附上图片：输入想说的话回车发送（直接回车也行）；再点 📎 取消")
        self.input.setFocus()

    def pick_image(self):
        if self.pending_img:
            self.pending_img = None; self.btn_img.setText("🖼"); self.status.setText(""); return
        f, _ = QFileDialog.getOpenFileName(self, "给露娜看一张图片", os.path.expanduser("~/Pictures"),
                                           "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.gif)")
        if f: self.attach(f)

    def paste(self):
        cb = QApplication.clipboard(); md = cb.mimeData()
        if self.backend.vision and md.hasImage():
            self.attach(cb.image())
        elif self.backend.vision and md.hasUrls() and md.urls()[0].toLocalFile().lower().endswith(IMG_EXT):
            self.attach(md.urls()[0].toLocalFile())
        else:
            self.input.paste()

    def dragEnterEvent(self, e):
        md = e.mimeData()
        if self.backend.vision and (md.hasImage() or (md.hasUrls() and md.urls()[0].toLocalFile().lower().endswith(IMG_EXT))):
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        self.attach(md.urls()[0].toLocalFile() if md.hasUrls() else md.imageData())

    def on_reply(self, ja, zh, emo):
        self.set_expression(emo)
        self.cur_zh = zh
        self.ja.setText(ja); self.zh.setText(html.escape(zh))
        self.input.setEnabled(True); self.input.setFocus()
        if not self.isVisible() and not (self.ears and self.ears.in_call):   # 藏起来时: 托盘弹一下她说的话
            self.tray.showMessage("露娜", zh[:80] or ja[:80], QSystemTrayIcon.NoIcon, 6000)

    def on_memo(self, text):
        self.status.setText(text)
        QTimer.singleShot(6000, lambda: self.status.setText("") if self.status.text() == text else None)

    def on_audio(self, path):
        self.play_env = None
        try:
            import wave
            with wave.open(path) as w:
                sr, n, ch, sw, raw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())
            self.speaking_until = time.time() + n / sr
            if sw == 2:                          # 每 0.032 秒的音量, 通话模式靠它分辨「回声」和「你在说话」
                a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
                if ch > 1: a = a.reshape(-1, ch).mean(1)
                hop = int(sr * 0.032); k = len(a) // hop
                self.play_env = np.sqrt((a[:k * hop].reshape(k, hop) ** 2).mean(1)) if k else None
        except Exception:
            pass
        self.play_t0 = time.time()
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        for old in glob.glob(os.path.join(tempfile.gettempdir(), "luna_*.wav")):   # 以前的语音文件删掉
            if old != path:
                try: os.remove(old)
                except OSError: pass

    def play_level(self):
        """露娜的语音此刻有多大声 (通话模式判断「打断」用); 她没在说话返回 None。"""
        if self.thinking > 0 or time.time() >= self.speaking_until or self.play_env is None:
            return None
        i = int((time.time() - self.play_t0) / 0.032)
        e = self.play_env[max(0, i - 12):max(0, i + 4)]   # 往前多看 0.4 秒: 扬声器和房间的回声有延迟
        return float(e.max()) if len(e) else 0.0

    def interrupt(self):
        """打断: 立刻停掉露娜的语音 (通话模式里在后台线程调用, winsound 可以跨线程停)。"""
        winsound.PlaySound(None, 0); self.speaking_until = 0.0

    def toggle_actions(self):
        CFG["actions"] = not CFG["actions"]; save_cfg()
        self.on_memo("露娜说话时会带上动作描写" if CFG["actions"] else "不再显示动作描写")

    def toggle_voice(self):
        self.backend.voice = not self.backend.voice
        CFG["voice_enabled"] = self.backend.voice; save_cfg()
        if not self.backend.voice: winsound.PlaySound(None, 0); self.speaking_until = 0.0
        self.update_voice_btn()

    def update_voice_btn(self):
        self.btn_voice.setText("🔊" if self.backend.voice else "🔇")

    def toggle_lover(self):
        b = self.backend
        b.lover = not b.lover
        CFG["lover_mode"] = b.lover; save_cfg()
        self.update_name()
        if b.lover:
            self.set_expression(2); self.ja.setText("……恋人として、か。いいだろう。今日は特別に甘やかしてやる。")
            self.zh.setText("……作为恋人吗。好吧。今天就特别宠你一下。")
        else:
            self.set_expression(7); self.ja.setText("いつもの私に戻る。……別に名残惜しくなどない。")
            self.zh.setText("回到平常的我。……我才没有觉得依依不舍。")

    def open_memory(self):
        MemoryDialog(self, self.backend.memory).exec()

    # ---------- 窗口: 拖动 / 右键菜单 ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, e):
        self.drag = None

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.setStyleSheet(f"QMenu{{background:{DEEP}; color:{SILVER}; border:1px solid {LAVENDER};}}"
                        f"QMenu::item{{padding:4px 22px 4px 22px;}} QMenu::item:selected{{background:{RED};}}"
                        f"QMenu::separator{{height:1px; background:{LAVENDER}; margin:3px 8px;}}")

        def act(text, fn, checked=None, enabled=True):
            a = QAction(text, self); a.triggered.connect(fn); a.setEnabled(enabled)
            if checked is not None: a.setCheckable(True); a.setChecked(checked)
            m.addAction(a)

        act("恋人模式 ♥", self.toggle_lover, self.backend.lover, enabled=self.backend.lora)
        act("长期记忆…", self.open_memory, enabled=self.backend.lora)
        sm = m.addMenu("换衣服")
        for sid in self.skins.order:
            x = QAction(self.skins.name(sid), self); x.setCheckable(True); x.setChecked(sid == self.skin)
            x.triggered.connect(lambda _=False, sid=sid: self.set_skin(sid)); sm.addAction(x)
        act("动作描写（括号里的小动作）", self.toggle_actions, CFG["actions"], enabled=self.backend.lora)
        if self.ears and self.ears.ok:
            act("通话模式（说一句回一句）", self.toggle_call, self.ears.in_call)
        act("清空本次对话", lambda: self.backend.history.clear())
        act("🎮 游戏模式（卸下模型，释放显存）", self.toggle_game, self.backend.gaming)
        act("免打扰（不主动说话）", self.toggle_alive, not CFG["alive"])
        act("偷看屏幕", self.toggle_screen, CFG["screen_watch"], enabled=self.backend.vision and CFG["alive"])
        m.addSeparator()
        act("窗口置顶", self.toggle_on_top, CFG["always_on_top"])
        act("语音", self.toggle_voice, self.backend.voice)
        act("恢复默认大小", lambda: (self.relayout(DEFAULT_H, smooth=True), CFG.__setitem__("window_height", DEFAULT_H), save_cfg()))
        m.addSeparator()
        act("隐藏到托盘", self.hide_to_tray)
        act("退出", self.close)
        m.exec(e.globalPos())

    def closeEvent(self, e):
        self.backend.stop()
        self.tray.hide()
        if self.ears: self.ears.recording = self.ears.in_call = False
        e.accept()
        QApplication.quit()   # 工具窗口不计入"最后一个窗口", 需要手动退出


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)   # 藏到托盘时不退出
    w = LunaPet(); w.show()
    sys.exit(app.exec())
