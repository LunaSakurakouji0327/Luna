"""让露娜「活过来」: 她会自己看时间、看你在干什么, 主动找你说话 (只有 LunaPet 有)。

每 30 秒看一次「现在的情况」, 满足某个条件就让露娜主动说一句:
  · 时间   —— 到饭点还在电脑前: 问你怎么还不去吃饭;  深夜还在用电脑: 问你为什么熬夜;  早上第一次坐下: 打招呼
  · 作息   —— 离开 20 分钟以上回来: 欢迎回来;  连续用电脑 2 小时没休息: 叫你休息眼睛
  · 程序   —— 前台换成游戏 / 视频 / 写代码 / 聊天软件 并用了 5 分钟: 随口评论;  游戏玩太久: 念叨你
  · 屏幕   —— 每隔一段时间截一张屏幕, 交给本机的视觉模型看一眼, 露娜针对你在做的事说一句
               (截图只在内存里, 不保存、不上传; 右键菜单可以关掉)
为了不烦人: 两次主动说话至少隔 alive_gap_min 分钟; 你在跟她聊天、离开电脑时不打扰; 右键「免打扰」全部关掉。

露娜说的话仍然由露娜的模型生成: 程序只把「情况」写成一句旁白交给她, 她自己决定怎么说。
"""
import ctypes, os, random, time
from ctypes import wintypes

try:
    import psutil
except Exception:
    psutil = None

user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32


# ---------------------------------------------------------------- Windows 小工具
class _LII(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds():
    """键盘鼠标多久没动了 (秒)。"""
    lii = _LII(); lii.cbSize = ctypes.sizeof(_LII)
    if not user32.GetLastInputInfo(ctypes.byref(lii)): return 0
    return (kernel32.GetTickCount() - lii.dwTime) / 1000.0


def foreground():
    """前台窗口: (程序文件名小写, 程序完整路径小写, 窗口标题, 是否全屏)。"""
    hwnd = user32.GetForegroundWindow()
    if not hwnd: return "", "", "", False
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1); user32.GetWindowTextW(hwnd, buf, n + 1)
    pid = wintypes.DWORD(); user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    path = ""
    try:
        if psutil: path = psutil.Process(pid.value).exe()
    except Exception:
        pass
    r = wintypes.RECT(); user32.GetWindowRect(hwnd, ctypes.byref(r))
    full = (r.right - r.left) >= user32.GetSystemMetrics(0) and (r.bottom - r.top) >= user32.GetSystemMetrics(1)
    return os.path.basename(path).lower(), path.lower(), buf.value, full


# ---------------------------------------------------------------- 程序分类
CATS = {
    "game":  ("在玩游戏", ["steamapps\\common", "genshin", "yuanshen", "starrail", "zenless", "league of legends", "valorant",
                         "minecraft", "javaw.exe", "osu!", "epic games", "wegame", "wutheringwaves", "eldenring", "cs2.exe",
                         "dota2", "overwatch", "apex", "pubg", "riot"]),
    "video": ("在看视频", ["potplayer", "vlc.exe", "mpc-hc", "mpv.exe", "bilibili", "哔哩哔哩", "youtube", "netflix", "爱奇艺",
                         "腾讯视频", "优酷", "斗鱼", "虎牙", "抖音", "直播"]),
    "code":  ("在写代码", ["code.exe", "pycharm", "idea64", "devenv.exe", "clion", "webstorm", "cursor.exe", "windowsterminal",
                         "powershell", "cmd.exe", "github", "stack overflow", "jupyter"]),
    "chat":  ("在和别人聊天", ["weixin.exe", "wechat", "qq.exe", "discord", "telegram", "line.exe", "钉钉", "飞书"]),
    "study": ("在看文档 / 学习", ["winword", "excel.exe", "powerpnt", "acrobat", "sumatrapdf", ".pdf", "wps", "notion", "obsidian", "知乎"]),
    "music": ("在听音乐", ["qqmusic", "cloudmusic", "spotify", "网易云音乐"]),
    "shop":  ("在网上购物", ["淘宝", "京东", "taobao", "jd.com", "拼多多", "amazon"]),
}
BROWSERS = ("chrome.exe", "msedge.exe", "firefox.exe", "360se.exe", "qqbrowser.exe", "opera.exe", "brave.exe")


def classify(exe, path, title):
    """返回 (类别, 中文说明)。浏览器按标题判断在看什么网页。"""
    hay = f"{exe} {path} {title}".lower()
    order = ["game", "video", "shop", "code", "chat", "study", "music"]
    if exe in BROWSERS:   # 浏览器: 只看标题 (网页名)
        hay = title.lower()
    for c in order:
        if any(k in hay for k in CATS[c][1]): return c, CATS[c][0]
    if exe in BROWSERS: return "web", "在上网"
    return "other", ""


# ---------------------------------------------------------------- 主体
class Life:
    """由界面每 30 秒调用一次 tick()。需要说话时调用 say(旁白, 来源); 需要看屏幕时调用 look()。"""

    def __init__(self, cfg, say, look, busy):
        self.cfg, self.say, self.look, self.busy = cfg, say, look, busy
        now = time.time()
        self.last_talk = now - 60 * cfg["alive_gap_min"] + 5 * 60       # 启动 5 分钟后才开始主动说话
        self.done = {}            # 每种提醒最近一次的时间
        self.active_since = now   # 这段连续用电脑从什么时候开始
        self.away_since = None
        self.cat, self.cat_since, self.cat_said = None, now, set()
        self.game_since = None
        self.last_look = now
        self.today = time.strftime("%F")

    # 冷却: 某种提醒 key 在 sec 秒内只说一次
    def _ok(self, key, sec):
        return time.time() - self.done.get(key, 0) > sec

    def _fire(self, key, text, src):
        self.done[key] = self.last_talk = time.time()
        self.say(text, src)

    def tick(self):
        if not self.cfg["alive"]: return
        now, lt = time.time(), time.localtime()
        if time.strftime("%F") != self.today:
            self.today = time.strftime("%F"); self.cat_said.clear()
        idle = idle_seconds()
        hm = lt.tm_hour * 60 + lt.tm_min
        clock = time.strftime("%H:%M")

        # ---- 离开 / 回来 ----
        if idle > 5 * 60:
            if self.away_since is None: self.away_since = now - idle
            return                                           # 人不在, 不说话
        back_from = None
        if self.away_since is not None:
            back_from = (now - self.away_since) / 60
            self.away_since = None
            if back_from > 15: self.active_since = now       # 离开超过 15 分钟算休息过

        if self.busy(): return                               # 正在和露娜聊天 / 露娜正在说话
        gap_ok = now - self.last_talk > 60 * self.cfg["alive_gap_min"]
        exe, path, title, full = foreground()
        cat, desc = classify(exe, path, title)
        if cat != self.cat: self.cat, self.cat_since = cat, now
        if cat == "game":
            self.game_since = self.game_since or now
        elif now - self.cat_since > 10 * 60:
            self.game_since = None

        # 回来了 (优先, 不受间隔限制太多)
        if back_from and back_from > 20 and now - self.last_talk > 5 * 60:
            return self._fire("back", f"（旁白：对方离开电脑 {int(back_from)} 分钟，刚刚回来了。现在是 {clock}。请你主动对对方说一句话。）", "back")
        if not gap_ok: return

        # ---- 时间 ----
        if 5 * 60 <= hm < 11 * 60 and self._ok("morning", 12 * 3600) and now - self.active_since < 15 * 60:
            return self._fire("morning", f"（旁白：早上 {clock}，对方今天第一次坐到电脑前。请你主动和对方打个招呼。）", "time")
        for name, a, b in (("午饭", 11 * 60 + 40, 13 * 60 + 30), ("晚饭", 18 * 60, 20 * 60)):
            if a <= hm < b and self._ok("meal" + name, 5 * 3600) and now - self.active_since > 30 * 60:
                return self._fire("meal" + name, f"（旁白：现在是 {clock}，已经到{name}时间了，对方还一直坐在电脑前{desc or ''}。请你主动问对方怎么还不去吃饭。）", "time")
        if (hm >= 23 * 60 + 30 or hm < 5 * 60) and self._ok("night", 80 * 60):
            late = "已经是深夜了" if hm < 5 * 60 else "已经很晚了"
            return self._fire("night", f"（旁白：现在是 {clock}，{late}，对方还在电脑前{desc or ''}，不去睡觉。请你主动说说对方。）", "time")

        # ---- 作息 ----
        sit = (now - self.active_since) / 60
        if sit > 120 and self._ok("rest", 90 * 60):
            return self._fire("rest", f"（旁白：对方已经连续用电脑 {int(sit // 60)} 小时 {int(sit % 60)} 分钟没休息了{('，现在' + desc) if desc else ''}。请你主动提醒对方休息一下眼睛、活动活动。）", "rest")
        if self.game_since and (now - self.game_since) > 150 * 60 and self._ok("game_long", 90 * 60):
            return self._fire("game_long", f"（旁白：对方已经连续玩了 {int((now - self.game_since) // 60)} 分钟游戏了。请你主动念叨对方。）", "app")

        # ---- 程序 ----
        if desc and cat not in self.cat_said and now - self.cat_since > 5 * 60 and self._ok("app", 40 * 60):
            self.cat_said.add(cat)
            what = f"窗口标题是「{title[:40]}」" if title else ""
            return self._fire("app", f"（旁白：现在是 {clock}，对方正{desc}，{what}。请你主动对对方说一句话。）", "app")

        # ---- 偷看屏幕 ----
        if self.cfg["screen_watch"] and now - self.last_look > 60 * self.cfg["screen_watch_min"] and not full_screen_video(cat, full):
            self.last_look = now
            self.done["look"] = self.last_talk = now         # 先占住, 看完图由 look 的回调决定说什么
            self.look(clock, desc)


def full_screen_video(cat, full):
    """全屏看视频时不截屏打扰。"""
    return full and cat == "video"


def time_line():
    """给聊天的系统提示加一行当前时间, 让露娜知道现在几点。"""
    wd = "一二三四五六日"[time.localtime().tm_wday]
    return f"现在是{time.strftime('%Y年%m月%d日')} 星期{wd} {time.strftime('%H:%M')}。"


ALIVE_DEFAULTS = {"alive": True, "alive_gap_min": 20, "screen_watch": True, "screen_watch_min": 15}
