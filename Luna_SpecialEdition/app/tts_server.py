"""露娜语音服务 (特殊版: 只有 1 个语音模型): POST /tts {"text": 日语, "emotion": 1~7} -> wav。

由 luna_app.py 自动启动 (用 engine\\runtime\\python.exe)。
只加载 voice_models\\luna 里的一个模型; 情绪编号决定用哪一组「参考音频」(refs\\e<情绪>_0~2.wav),
参考音频是什么语气, 合成出来就是什么语气。所以换情绪不用换模型, 也不用等。
"""
import io, json, os, sys, threading, time, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "engine")
MODEL = os.path.join(ROOT, "voice_models", "luna")
PORT = int(os.environ.get("LUNA_TTS_PORT", "9891"))

os.chdir(ENGINE)
sys.path[:0] = [ENGINE, os.path.join(ENGINE, "GPT_SoVITS")]
import torch
from TTS_infer_pack.TTS import TTS, TTS_Config

TTS_Config.save_configs = lambda self, *a, **k: None   # 不改写引擎自带的配置文件

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
PM = "GPT_SoVITS/pretrained_models"
INFO = json.load(open(os.path.join(MODEL, "info.json"), encoding="utf-8"))
REFS = {int(e): v for e, v in INFO["refs"].items() if v}

tts = TTS(TTS_Config({"custom": {
    "device": DEVICE, "is_half": DEVICE == "cuda", "version": "v2ProPlus",
    "t2s_weights_path": os.path.join(MODEL, "gpt.ckpt"),
    "vits_weights_path": os.path.join(MODEL, "sovits.pth"),
    "bert_base_path": f"{PM}/chinese-roberta-wwm-ext-large",
    "cnhuhbert_base_path": f"{PM}/chinese-hubert-base"}}))
lock = threading.Lock()


def synth(text, e):
    refs = REFS.get(e) or REFS.get(7) or next(iter(REFS.values()))
    paths = [os.path.join(MODEL, r["wav"]) for r in refs]
    with lock:
        req = {"text": text, "text_lang": "ja", "ref_audio_path": paths[0], "aux_ref_audio_paths": paths[1:],
               "prompt_text": refs[0]["text"], "prompt_lang": "ja", "top_k": 15, "top_p": 1,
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

    def do_GET(self):   # 模型加载完就绪
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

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


if __name__ == "__main__":
    print(f"[tts] 1 voice model, {INFO.get('clips', '?')} clips; ready on 127.0.0.1:{PORT} ({DEVICE})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
