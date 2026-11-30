"""Start the pinned local llama.cpp service for evidence-based extraction."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gpu", default="3")
    parser.add_argument("--port", type=int, default=18088)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    runtime = ROOT / "runtime" / "llama-cpp"
    binary = runtime / "llama-b12359" / "llama-server"
    model = ROOT / "models" / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
    expected = "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"
    if not binary.is_file() or not model.is_file():
        raise SystemExit("Pinned llama.cpp runtime or model file is missing")
    with model.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != expected:
        raise SystemExit("Model checksum does not match the pinned revision")
    deploy = ROOT / ".deploy"
    deploy.mkdir(exist_ok=True)
    pid_path = deploy / "model-fallback.pid"
    if pid_path.exists():
        pid = int(pid_path.read_text().strip())
        command = Path(f"/proc/{pid}/cmdline")
        if command.exists() and str(binary).encode() in command.read_bytes():
            print(json.dumps({"status": "already_running", "pid": pid}))
            return
    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = args.gpu
    env["LD_LIBRARY_PATH"] = ":".join([
        str(binary.parent), str(runtime / "cudart-llama-b12359-bin-ubuntu-cuda-12.8-x64"),
        env.get("LD_LIBRARY_PATH", ""),
    ])
    command = [
        str(binary), "--model", str(model),
        "--alias", "qwen3-4b-instruct-2507-q4km-a06e946",
        "--host", args.host, "--port", str(args.port),
        "--ctx-size", "4096", "--parallel", "1", "--n-gpu-layers", "99",
        "--batch-size", "256", "--ubatch-size", "128",
        "--cache-type-k", "q8_0", "--cache-type-v", "q8_0",
        "--flash-attn", "on",
    ]
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    with (logs / "model-fallback-server.log").open("ab") as log:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, start_new_session=True)
    pid_path.write_text(str(process.pid) + "\n")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(60):
        if process.poll() is not None:
            raise SystemExit("Model service exited. Inspect logs/model-fallback-server.log")
        try:
            with opener.open(f"http://127.0.0.1:{args.port}/health", timeout=1) as response:
                if response.status == 200:
                    print(json.dumps({"status": "ready", "pid": process.pid, "gpu": args.gpu,
                                      "port": args.port, "model_sha256": digest}))
                    return
        except Exception:
            time.sleep(1)
    process.terminate()
    raise SystemExit("Model startup timed out")


if __name__ == "__main__":
    main()
