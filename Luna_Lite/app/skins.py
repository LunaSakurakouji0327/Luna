"""皮肤 (换衣服) 和表情选择。素材和分类表在 <根目录>\\skins\\ 里 (由 make_skins.py 生成)。

模型每句回答带一个情绪编号 1~7; skins\\expressions.json 的 emotion_map 规定每个编号会随机选哪些「表情」
(按权重), 每个表情对应几张立绘。某套衣服缺某张立绘时: 先找不脸红的同款 (编号减 10), 再不行跳过;
一个都找不到就用「平静」(7) 的表情。"""
import json, os, random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "skins")


class Skins:
    def __init__(self):
        info = json.load(open(os.path.join(DIR, "skins.json"), encoding="utf-8"))
        ex = json.load(open(os.path.join(DIR, "expressions.json"), encoding="utf-8"))
        self.default = info["default"]
        self.skins = {s["id"]: s for s in info["skins"]}
        self.order = [s["id"] for s in info["skins"]]
        self.cats = {c["key"]: c for c in ex["categories"]}
        self.emap = {int(k): v for k, v in ex["emotion_map"].items()}

    def name(self, sid):
        return self.skins.get(sid, {}).get("name", sid)

    def valid(self, sid):
        return sid if sid in self.skins else self.default

    def _resolve(self, sid, face):
        have = self.skins[sid]["faces"]
        if face in have: return face
        p, n = face.split("_")
        if int(n) >= 10 and f"{p}_{int(n) - 10:02d}" in have: return f"{p}_{int(n) - 10:02d}"
        return None

    def _options(self, sid, emo):
        """[(权重, 表情名, 立绘路径列表)]"""
        out = []
        for key, w in self.emap.get(emo, {}).items():
            c = self.cats.get(key)
            if not c: continue
            faces = sorted({f for f in (self._resolve(sid, x) for x in c["faces"]) if f})
            if faces: out.append((w, c["name"], [os.path.join(DIR, sid, f + ".png") for f in faces]))
        return out

    def pick(self, sid, emo, current=None):
        """返回 (立绘路径, 表情名)。尽量不和当前这张重复。"""
        sid = self.valid(sid)
        opts = self._options(sid, emo) or self._options(sid, 7)
        if not opts:
            f = self.skins[sid]["faces"][0]
            return os.path.join(DIR, sid, f + ".png"), ""
        for _ in range(4):
            w, name, paths = random.choices(opts, weights=[o[0] for o in opts])[0]
            choices = [p for p in paths if p != current]
            if choices: return random.choice(choices), name
        return random.choice(paths), name
