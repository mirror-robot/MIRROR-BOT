#!/bin/bash
# Start MIRROR's brain on the Jetson TX2.   bash run_mirror.sh          (talk: Enter, then speak 4 s)
#                                           bash run_mirror.sh --text   (type instead of speaking)
#                                           add --speak to hear replies in --text mode
#                                           bash run_mirror.sh --serve  (brain for the laptop: mic + speaker there)
# Optional:  MIRROR_MIC=plughw:2,0 MIRROR_SPEAKER=plughw:2,0 bash run_mirror.sh
AI="$HOME/mirror-ai"
if ! curl -s -m 2 localhost:8080/health >/dev/null; then
    echo "Starting the language model (first answer takes ~1.5 min to warm up)..."
    ( cd "$AI/llama.cpp/build/bin" && export LD_LIBRARY_PATH="$PWD:$(dirname "$(find .. -name libggml.so | head -1)"):$LD_LIBRARY_PATH" \
      && nohup ./llama-server -m "$AI/models/qwen2.5-1.5b-instruct-q4_k_m.gguf" -c 2048 -t 4 --port 8080 \
         > "$HOME/llama-server.log" 2>&1 & )
    for i in $(seq 1 60); do curl -s -m 2 localhost:8080/health | grep -q ok && break; sleep 2; done
fi
export MIRROR_WHISPER_CPP="$AI/whisper.cpp/build/bin/main"
export MIRROR_WHISPER_MODEL="$AI/whisper.cpp/models/ggml-tiny.en.bin"
cd "$(dirname "$0")" && exec python3 voice.py "$@"
