#!/usr/bin/env bash
# MIRROR-BOT: set up a Jetson TX2 (4 GB, JetPack 4.6 / L4T R32.7, Ubuntu 18.04, Python 3.6) for the AI.
# CPU-only: whisper.cpp (speech to text), llama.cpp (the brain), piper (voice).
# UNTESTED on the real board: run it step by step and read each message. Safe to re-run.
#
#   scp jetson/setup_tx2.sh mezo@192.168.1.13:~/        (from the laptop)
#   ssh mezo@192.168.1.13
#   sed -i 's/\r$//' setup_tx2.sh && bash setup_tx2.sh
#
# Takes about 30-60 minutes (the two builds are slow on this board). Needs ~4 GB free disk.
set -u
WORK="$HOME/mirror-ai"
mkdir -p "$WORK"
step() { echo; echo "=== $*"; }

step "1/7 swap file (RAM is only 3.7 GB)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  grep -q /swapfile /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi
free -h | head -3

step "2/7 packages"
sudo apt-get update
sudo apt-get install -y build-essential gcc-8 g++-8 git curl wget ffmpeg portaudio19-dev libsndfile1 \
  python3-pip python3-numpy python3-serial python3-opencv alsa-utils
python3 -m pip install --user sounddevice 2>&1 | tail -2
# Ubuntu 18.04 has cmake 3.10 (too old) and pip cannot give python 3.6 a new one: use Kitware's prebuilt aarch64 build.
CMAKE_DIR="$HOME/cmake-3.27.9-linux-aarch64"
if [ ! -x "$CMAKE_DIR/bin/cmake" ]; then
  wget -O /tmp/cmake.tar.gz https://github.com/Kitware/CMake/releases/download/v3.27.9/cmake-3.27.9-linux-aarch64.tar.gz \
    && tar xzf /tmp/cmake.tar.gz -C "$HOME" && rm -f /tmp/cmake.tar.gz
fi
export PATH="$CMAKE_DIR/bin:$PATH"
cmake --version | head -1 || { echo "cmake is missing: stop here"; exit 1; }
export CC=gcc-8 CXX=g++-8

step "3/7 power mode: maximum"
sudo nvpmodel -m 0 || true
sudo jetson_clocks || true

step "4/7 whisper.cpp (speech to text)"
cd "$WORK"
[ -d whisper.cpp ] || git clone --depth 1 https://github.com/ggml-org/whisper.cpp
cd whisper.cpp
if [ ! -x build/bin/whisper-cli ]; then
  cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2 --config Release
fi
[ -f models/ggml-tiny.en.bin ] || bash models/download-ggml-model.sh tiny.en
ls -la build/bin/whisper-cli models/ggml-tiny.en.bin

step "5/7 llama.cpp (the brain)"
cd "$WORK"
[ -d llama.cpp ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp
cd llama.cpp
if [ ! -x build/bin/llama-server ]; then
  cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=OFF -DLLAMA_CURL=OFF && cmake --build build -j2 --config Release
fi
mkdir -p "$WORK/models"
MODEL="$WORK/models/qwen2.5-1.5b-instruct-q4_k_m.gguf"
[ -f "$MODEL" ] || wget -O "$MODEL" \
  https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
ls -la build/bin/llama-server "$MODEL"

step "6/7 piper (voice)"
cd "$WORK"
if [ ! -x piper/piper ]; then
  wget -O piper.tar.gz https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_aarch64.tar.gz \
    && tar xzf piper.tar.gz && rm piper.tar.gz
fi
mkdir -p voices && cd voices
V=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium
[ -f en_US-lessac-medium.onnx ] || { wget "$V/en_US-lessac-medium.onnx" && wget "$V/en_US-lessac-medium.onnx.json"; }
echo "hello, I am mirror" | "$WORK/piper/piper" -m en_US-lessac-medium.onnx -f /tmp/piper_test.wav && echo "piper ok: /tmp/piper_test.wav"

step "7/7 clean up build folders to save disk"
rm -rf "$WORK/whisper.cpp/build/CMakeFiles" "$WORK/llama.cpp/build/CMakeFiles" 2>/dev/null
df -h / | tail -1

cat <<EOF

DONE. Quick tests:
  speech: $WORK/whisper.cpp/build/bin/whisper-cli -m $WORK/whisper.cpp/models/ggml-tiny.en.bin -f $WORK/whisper.cpp/samples/jfk.wav
  brain : $WORK/llama.cpp/build/bin/llama-server -m $MODEL -c 2048 -t 4 --port 8080
          curl http://localhost:8080/v1/chat/completions -H 'Content-Type: application/json' \\
            -d '{"messages":[{"role":"user","content":"say hi rudely"}]}'
  voice : aplay /tmp/piper_test.wav
Note: jetson/voice.py talks to Ollama (port 11434). The brain here is llama-server (port 8080,
OpenAI-style /v1/chat/completions). Tell Claude to switch voice.py to it.
EOF
