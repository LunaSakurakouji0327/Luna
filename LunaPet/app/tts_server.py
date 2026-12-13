"""露娜情绪语音服务: POST /tts {"text": 日语, "emotion": 1~7} -> wav。

由 luna_app.py 自动启动 (用 engine\\runtime\\python.exe)。7 个情绪模型首次用到时加载,
当前情绪的模型在显卡上, 其余的暂存在内存里, 切换只需零点几秒。
"""
import io, json, os, sys, threading, time, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "engine")
MODELS = os.path.join(ROOT, "voice_models")
PORT = int(os.environ.get("LUNA_TTS_PORT", "9881"))

os.chdir(ENGINE)
sys.path[:0] = [ENGINE, os.path.join(ENGINE, "GPT_SoVITS")]
import torch
from TTS_infer_pack import TTS as TTS_mod
from TTS_infer_pack.TTS import TTS, TTS_Config

TTS_Config.save_configs = lambda self, *a, **k: None   # 不改写引擎自带的配置文件

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
PM = "GPT_SoVITS/pretrained_models"


def emo_dir(e):
    return os.path.join(MODELS, f"emotion_{e}")


cfg = TTS_Config({"custom": {
    "device": DEVICE, "is_half": DEVICE == "cuda", "version": "v2ProPlus",
    "t2s_weights_path": os.path.join(emo_dir(7), "gpt.ckpt"),
    "vits_weights_path": os.path.join(emo_dir(7), "sovits.pth"),
    "bert_base_path": f"{PM}/chinese-roberta-wwm-ext-large",
    "cnhuhbert_base_path": f"{PM}/chinese-hubert-base"}})
tts = TTS(cfg)
cache = {7: (tts.t2s_model, tts.vits_model)}
current = 7
lock = threading.Lock()
infos = {e: json.load(open(os.path.join(emo_dir(e), "info.json"), encoding="utf-8")) for e in range(1, 8)}


def use(e):
    global current
    if e == current:
        return
    t2s, vits = cache[current]
    cache[current] = (t2s.to("cpu"), vits.to("cpu"))
    if e in cache:
        t2s, vits = cache[e]
        tts.t2s_model, tts.vits_model = t2s.to(DEVICE), vits.to(DEVICE)
    else:
        tts.init_t2s_weights(os.path.join(emo_dir(e), "gpt.ckpt"))
        tts.init_vits_weights(os.path.join(emo_dir(e), "sovits.pth"))
    cache[e] = (tts.t2s_model, tts.vits_model)
    tts.prompt_cache["ref_audio_path"] = None      # 参考音频的语义特征要用新模型重算
    current = e
    if DEVICE == "cuda":
        torch.cuda.empty_cache()


def synth(text, e):
    e = e if e in infos else 7
    info = infos[e]
    refs = [os.path.join(emo_dir(e), r["wav"]) for r in info["refs"]]
    with lock:
        use(e)
        req = {"text": text, "text_lang": "ja", "ref_audio_path": refs[0], "aux_ref_audio_paths": refs[1:],
               "prompt_text": info["refs"][0]["text"], "prompt_lang": "ja", "top_k": 15, "top_p": 1,
               "temperature": 1, "text_split_method": "cut5", "batch_size": 4, "speed_factor": 1.0,
               "split_bucket": True, "fragment_interval": 0.25, "seed": -1, "parallel_infer": True,
               "repetition_penalty": 1.35, "return_fragment": False}
        sr, audio = next(tts.run(req))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(audio.tobytes())
    return buf.getvalue()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):   # 7 个模型预加载完才算就绪
        self.send_response(200 if READY.is_set() else 503); self.end_headers()
        self.wfile.write(b"ok" if READY.is_set() else b"loading")

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            t0 = time.time()
            data = synth(body["text"], int(body.get("emotion", 7)))
            print(f"[tts] emo={body.get('emotion')} {time.time()-t0:.1f}s {body['text'][:30]}", flush=True)
            self.send_response(200); self.send_header("Content-Type", "audio/wav"); self.end_headers()
            self.wfile.write(data)
        except Exception as ex:
            import traceback; traceback.print_exc()
            self.send_response(500); self.end_headers(); self.wfile.write(str(ex).encode())


READY = threading.Event()


def preload():
    """后台把 7 个情绪模型都读进内存, 之后切换情绪只需约 1 秒。"""
    for e in [1, 2, 3, 4, 5, 6, 7]:
        with lock:
            use(e)
        time.sleep(0.2)
    READY.set()
    print("[tts] all emotion models preloaded", flush=True)


if __name__ == "__main__":
    threading.Thread(target=preload, daemon=True).start()
    print(f"[tts] ready on 127.0.0.1:{PORT} ({DEVICE})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
