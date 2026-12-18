"""露娜的「耳朵」和「眼睛」: 语音输入 (SenseVoice 本地识别) + 图片整理。

耳朵 Ears: 点麦克风按钮开始录音, 再点一次 (或停顿太久 / 录满 30 秒) 结束, 在本机 CPU 上识别成文字。
          模型: models\\sensevoice (SenseVoice-Small int8, 中文 / 日语 / 英语 / 粤语 / 韩语都能识别),
          不联网, 不占显卡。识别一句话约 0.1 秒。
     通话模式 📞: 麦克风一直开着, Silero VAD (models\\sensevoice\\silero_vad.onnx) 自动断句,
          你一停顿就把这句话发出去; 露娜在想的时候不听。
          打断: 露娜在说话时也在听。VAD 认为有人说话, 而且麦克风的音量明显大于「扬声器漏进麦克风的回声」
          (回声有多大是边播边自动学的), 持续约 0.35 秒, 就立刻停掉她的语音, 从你开口处开始录这句话。
          所以外放时她不会被自己的声音打断; 戴耳机时你一开口就能打断。
眼睛: 图片先缩到 1024 像素以内转成 JPEG, 交给 llama-server 的视觉部分 (llm\\mmproj-*.gguf) 去看。
"""
import base64, math, os, re, threading, time
from collections import deque
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASR_DIR = os.path.join(ROOT, "models", "sensevoice")
SR = 16000


class Ears:
    """录音 + 识别。所有回调都在后台线程里调用, 界面那边要用 Signal 转回主线程。"""

    def __init__(self, on_text, on_state):
        self.on_text, self.on_state = on_text, on_state      # on_text(文字或"") ; on_state(提示文字)
        self.rec = None
        self.recording = False
        self.in_call = self.hold = False                          # 通话模式 (📞)
        self.echo, self.echo_buf, self.hits, self.noise = None, [], deque(maxlen=14), 0.003   # 打断用: 回声比例
        self.play_level = self.interrupt = None; self.barge = 0.0
        self.ok = os.path.exists(os.path.join(ASR_DIR, "model.int8.onnx"))
        if self.ok:
            threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            import sherpa_onnx
            self.rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=os.path.join(ASR_DIR, "model.int8.onnx"), tokens=os.path.join(ASR_DIR, "tokens.txt"),
                language="auto", use_itn=True, num_threads=4)
        except Exception as e:
            self.ok = False
            self.on_state(f"语音输入不可用: {e}")

    # ---------- 录音 ----------
    def toggle(self):
        if self.recording: self.recording = False                # 录音线程自己收尾
        else: self.start()

    def start(self):
        if not self.ok: self.on_state("没有找到语音识别模型 models\\sensevoice"); return
        self.recording = True
        threading.Thread(target=self._record, daemon=True).start()

    def _record(self):
        import sounddevice as sd
        chunks, t0, voiced, last_voice, auto = [], time.time(), False, time.time(), False
        try:
            with sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=1600) as st:
                self.on_state("🎤 正在听…（说完再点一次麦克风，或停顿 2 秒自动结束）")
                while self.recording and time.time() - t0 < 30:
                    x, _ = st.read(1600)                         # 0.1 秒一块
                    chunks.append(x[:, 0].copy())
                    if np.sqrt((x ** 2).mean()) > 0.006:         # 有人在说话
                        voiced, last_voice = True, time.time()
                    elif voiced and time.time() - last_voice > 2.0:
                        auto = True; break                       # 说完停顿 2 秒: 自动结束
                    elif not voiced and time.time() - t0 > 10:
                        auto = True; break                       # 10 秒都没出声: 放弃
        except Exception as e:
            self.recording = False
            self.on_state(f"打不开麦克风: {e}"); self.on_text(""); return
        self.recording = False
        if (auto and not voiced) or len(chunks) < 5:          # 手动结束的话, 声音小也试着识别
            self.on_state("没听到声音（检查一下麦克风？）"); self.on_text(""); return
        self.on_state("识别中…")
        text = self.transcribe(np.concatenate(chunks))
        if not text: self.on_state("没听清，再说一次？")
        self.on_text(text)

    # ---------- 通话模式: 一直开着麦克风, 说一句回一句 ----------
    def start_call(self, busy, silence=0.7, play_level=None, interrupt=None, barge=2.0):
        """busy(): 露娜在想 / 在说话时返回 True。在想的时候听到的声音全部丢掉。
        play_level(): 她在说话时返回她此刻语音的音量 (没在说话返回 None); 这时用来判断你是不是要打断她。
        interrupt(): 停掉她的语音。barge: 你的声音要比回声大几倍才算打断 (0 = 不打断)。
        silence: 停顿多少秒算一句话说完。"""
        self.play_level, self.interrupt, self.barge = play_level, interrupt, barge
        if not self.ok: self.on_state("没有找到语音识别模型 models\\sensevoice"); return False
        self.busy, self.silence, self.in_call, self.hold = busy, silence, True, False
        threading.Thread(target=self._call, daemon=True).start()
        return True

    def stop_call(self):
        self.in_call = False

    def _vad(self):
        """Silero VAD (models\\sensevoice\\silero_vad.onnx): 比只看音量准, 能分清说话和键盘声 / 风扇声。"""
        p = os.path.join(ASR_DIR, "silero_vad.onnx")
        if not os.path.exists(p): return None
        import sherpa_onnx
        c = sherpa_onnx.VadModelConfig()
        c.silero_vad.model, c.sample_rate = p, SR
        c.silero_vad.threshold, c.silero_vad.min_speech_duration = 0.4, 0.25
        c.silero_vad.min_silence_duration, c.silero_vad.max_speech_duration = self.silence, 25
        return sherpa_onnx.VoiceActivityDetector(c, buffer_size_in_seconds=60)

    def _barge(self, x, lvl, vad, pre):
        """露娜说话时调用 (每 0.032 秒一块)。你明显开口了就返回 True。lvl = 她此刻语音的音量。
        麦克风里的声音 ≈ 底噪 + 回声比例 × 她的音量; 你的声音要明显高出这个才算打断。"""
        pre.append(x)
        rms = float(np.sqrt((x ** 2).mean()))
        speech = True
        if vad:
            vad.accept_waveform(x)
            while not vad.empty(): vad.pop()
            speech = vad.is_speech_detected()
        self.noise *= math.exp(0.02 * (0.1 - (rms < self.noise)))          # 底噪: 跟着麦克风音量的 10% 分位走
        r = (rms - self.noise) / lvl if lvl > 0.06 else None             # 她说得够响时才学回声比例 (小声时全是底噪)
        if self.echo is None:        # 第一次: 先听她说一会儿, 学「扬声器 -> 麦克风」的回声有多大, 这段时间不打断
            if r is not None: self.echo_buf.append(max(r, 0.0))
            if len(self.echo_buf) < 30: return False
            self.echo = max(float(np.percentile(self.echo_buf, 95)), 1e-3)
        loud = speech and rms > max(0.012, 2.5 * self.noise, self.noise + self.barge * self.echo * lvl)
        if r is not None and not loud:   # 一直跟着回声的「上沿」(95%) 走: 音量调大调小都能适应, 你插话的那几块不算
            self.echo = max(self.echo * math.exp(0.02 * (0.95 - (r < self.echo))), 1e-3)
        self.hits.append(loud)
        return sum(self.hits) >= 9   # 最近 0.45 秒里有 0.3 秒都是你的声音

    def _call(self):
        import sounddevice as sd
        try:
            vad = self._vad()
        except Exception:
            vad = None
        idle = "📞 通话中：直接说话就行，说完停一下她就会回答（再点 📞 挂断）"
        B = 512 / SR                                             # 一块 = 0.032 秒
        pre = deque(maxlen=int(1.6 / B))                         # 开口前 1.6 秒也留着: VAD 有时晚一点才确认, 第一个字不会被切掉
        seg, talking, quiet, was_busy, noise = [], False, 0.0, True, 0.004
        try:
            with sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=512) as st:
                while self.in_call:
                    x, _ = st.read(512)
                    x = x[:, 0].copy()
                    if self.hold or self.busy():                 # 露娜在想 / 在说话
                        if not was_busy:
                            was_busy, seg, talking, quiet = True, [], False, 0.0
                            pre.clear(); self.hits.clear()
                            if vad: vad.reset()
                        lvl = self.play_level() if (self.play_level and self.barge > 0 and not self.hold) else None
                        if lvl is None:                          # 在想 (或不允许打断): 不听
                            continue
                        if not self._barge(x, lvl, vad, pre):    # 在说话: 听你有没有开口打断她
                            continue
                        self.interrupt()                         # 打断! 从你开口前一点开始录这句话
                        self.hits.clear()
                        was_busy, talking, quiet = False, True, 0.0
                        seg = list(pre)[-int(0.6 / B):]
                        self.on_state("✋ 打断了露娜，在听…")
                        continue
                    if was_busy:
                        was_busy = False; self.on_state(idle)
                    if vad:                                      # VAD 只用来判断"现在有没有人在说话"
                        vad.accept_waveform(x)
                        while not vad.empty(): vad.pop()
                        voiced = vad.is_speech_detected()        # 说完后要静 silence 秒才会变回 False
                        quiet = 0.0 if voiced else self.silence + 1
                    else:                                        # 没有 VAD 模型: 按音量判断
                        rms = float(np.sqrt((x ** 2).mean()))
                        voiced = rms > max(0.006, noise * 3)
                        if not voiced and not talking: noise = 0.95 * noise + 0.05 * rms   # 慢慢适应环境噪音
                        quiet = 0.0 if voiced else quiet + B
                    if not talking:
                        if voiced:
                            talking, seg = True, list(pre) + [x]; self.on_state("👂 在听…")
                        else:
                            pre.append(x)
                        continue
                    seg.append(x)
                    if quiet <= self.silence and len(seg) * B < 25:
                        continue
                    audio, seg, talking, quiet = np.concatenate(seg), [], False, 0.0
                    pre.clear()
                    if vad: vad.reset()
                    if len(audio) / SR < 0.5:                    # 太短: 咳嗽 / 碰到桌子
                        self.on_state(idle); continue
                    for audio in (audio,):
                        text = self.transcribe(audio)
                        if len(re.sub(r"[\W_]", "", text)) >= 1 and self.in_call:   # 只有标点 / 空白 = 杂音
                            self.hold = True                     # 界面收到后会接手 (发出去 -> 露娜在想)
                            self.on_text(text)
                        else:
                            self.on_state(idle)
        except Exception as e:
            self.on_state(f"打不开麦克风: {e}")
        self.in_call = False
        self.on_state("")

    def transcribe(self, audio):
        for _ in range(200):                                     # 模型还在加载: 最多等 20 秒
            if self.rec: break
            time.sleep(0.1)
        if not self.rec: return ""
        s = self.rec.create_stream(); s.accept_waveform(SR, audio.astype(np.float32))
        self.rec.decode_stream(s)
        text = re.sub(r"<\|[^|]*\|>", "", s.result.text).strip()
        if text: self.on_state("")
        return text


def image_b64(path_or_qimage, max_side=1024):
    """图片 (文件路径或 QImage) -> 缩小后的 JPEG base64。失败返回 None。"""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage
    img = QImage(path_or_qimage) if isinstance(path_or_qimage, str) else path_or_qimage
    if img is None or img.isNull(): return None
    if max(img.width(), img.height()) > max_side:
        img = img.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    ba = QByteArray(); buf = QBuffer(ba); buf.open(QIODevice.WriteOnly)
    img.convertToFormat(QImage.Format_RGB888).save(buf, "JPEG", 88)
    return base64.b64encode(bytes(ba)).decode()


IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")
DESCRIBE = ("请用中文客观、具体地描述这张图片：画面里有什么、人物在做什么、场景和氛围；"
            "如果有文字，写出关键文字；如果是电脑屏幕截图，说明用户大概在用什么软件、做什么。150 字以内，只输出描述。")
