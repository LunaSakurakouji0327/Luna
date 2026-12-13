"""启动前检查: 露娜需要的大文件都在不在。缺了就用中英文说明该解压哪个压缩包, 返回 1 (bat 会停下来)。
Startup check: are all the big files in place? If not, say which pack to extract, and return 1."""
import json, os, sys

for _s in (sys.stdout, sys.stderr): _s.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = os.path.basename(ROOT)
PET = os.path.exists(os.path.join(ROOT, "app", "alive.py"))          # 完整版 (7 个语音模型)
try:
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
except Exception as e:
    print(f"\n  config.json 打不开或格式写坏了 / config.json is broken: {e}\n"); sys.exit(1)

common = [cfg.get("llm_model", "llm/base-q4_k_m.gguf"), "llm/llama.cpp/llama-server.exe",
          "models/sensevoice/model.int8.onnx"]
own = [cfg.get("llm_lora") or "llm/luna-lora.gguf"]
own += [f"voice_models/emotion_{i}/info.json" for i in range(1, 8)] if PET else ["voice_models/luna/info.json"]
miss_c = [p for p in common if not os.path.exists(os.path.join(ROOT, p))]
miss_o = [p for p in own if not os.path.exists(os.path.join(ROOT, p))]
if miss_c or miss_o:
    pack = {"LunaPet": "Full_models.7z.001", "Luna_Lite": "Lite_models.7z", "Luna_SpecialEdition": "SE_models.7z"}.get(NAME, "*_models.7z")
    print("\n  露娜还缺一些文件，启动不了。 / Luna is missing some files.\n")
    for p in miss_c + miss_o:
        print("    - " + p)
    print("\n  请按照 README 的安装步骤，把下面的压缩包解压到这个文件夹里（右键 -> 7-Zip -> 提取到当前位置）：")
    print("  Please follow the README and extract these packs into this folder (right-click -> 7-Zip -> Extract Here):")
    if miss_c: print("    common.7z.001")
    if miss_o: print("    " + pack)
    print("\n  这个文件夹 / this folder: " + ROOT + "\n")
    sys.exit(1)
