"""Voice commands: mic -> Whisper -> local LLM -> checked command -> Piper.

    python3 voice.py --text   type instead of speaking (needs only the LLM server)
    python3 voice.py          press Enter, then speak for 4 seconds

The LLM is llama.cpp's llama-server (OpenAI-style /v1/chat/completions), as set up by
setup_tx2.sh:   llama-server -m ~/mirror-ai/models/qwen2.5-1.5b-instruct-q4_k_m.gguf -c 2048 -t 4 --port 8080
Environment (all optional):
    MIRROR_BACKEND      llamacpp (default) or ollama
    MIRROR_LLM_URL      full chat URL (default http://localhost:8080/v1/chat/completions)
    MIRROR_LLM          model name (Ollama needs it; llama-server ignores it)
    MIRROR_WHISPER_CPP  path to whisper-cli: use whisper.cpp for speech to text (python 3.6 boards)
    MIRROR_WHISPER_MODEL path to a ggml model, e.g. ~/mirror-ai/whisper.cpp/models/ggml-tiny.en.bin
    MIRROR_STT          faster-whisper model when MIRROR_WHISPER_CPP is not set (default small.en)
    MIRROR_VOICE        Piper .onnx voice (needs a newer Linux than the TX2's); default speaks with espeak-ng
    MIRROR_ARM          follower USB console, e.g. /dev/ttyUSB0: spoken gestures move the real arm
    MIRROR_MIC / MIRROR_SPEAKER   ALSA devices, e.g. plughw:2,0   (--speak also talks in --text mode)

Commands are only printed for now. Nothing is sent to the arm.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

_RAW = (Path(__file__).parent / "mirror_prompt.txt").read_text(encoding="utf-8")
PROMPT = _RAW.split("\nUser:")[0].strip()
# The "User: ... / MIRROR: ..." examples are sent as real chat turns (small models copy them better).
FEWSHOT = []
for _user, _reply in re.findall(r"^User: (.*)\nMIRROR: (.*)$", _RAW, re.M):
    FEWSHOT += [{"role": "user", "content": _user}, {"role": "assistant", "content": _reply}]

# The code picks the command from the words (reliable, instant); the LLM only writes the insult.
GESTURE_WORDS = {"wave": "wave", "hello": "wave", "dance": "dance", "nod": "nod", "yes": "nod",
                 "bow": "bow", "point": "point", "shrug": "shrug", "sulk": "sulk", "sad": "sulk",
                 "shake": "shake_no"}


def intent(text):
    """(command or None, short label for the LLM). Matches the words, never guesses."""
    t = text.lower()
    words = set(re.findall(r"[a-z]+", t))
    if "tic" in words or "xo" in words or "noughts" in words:
        return {"action": "xo_play", "params": {"opponent": "human", "symbol": "X"}}, "play tic tac toe"
    m = re.search(r"\b(?:pick|grab|get)(?: up)?(?: the| a)? ([a-z ]{2,30})", t)
    if m:
        return {"action": "ai_pick", "params": {"object": m.group(1).strip(), "place": None}}, "pick up " + m.group(1).strip()
    if "home" in words or "rest" in words:
        return {"action": "home", "params": {}}, "go home"
    if "status" in words:
        return {"action": "status", "params": {}}, "report status"
    if "mirror" in words and ({"copy", "follow", "mimic"} & words or "mirror me" in t):
        return {"action": "mirror", "params": {}}, "copy the leader"
    for word, name in GESTURE_WORDS.items():
        if word in words and not ({"not", "dont", "don"} & words):
            return {"action": "gesture", "params": {"name": name}}, name
    return None, None
BACKEND = os.getenv("MIRROR_BACKEND", "llamacpp").lower()
LLM = os.getenv("MIRROR_LLM", "qwen2.5:3b" if BACKEND == "ollama" else "qwen2.5-1.5b-instruct")
LLM_URL = os.getenv("MIRROR_LLM_URL", "http://localhost:11434/api/chat" if BACKEND == "ollama"
                    else "http://localhost:8080/v1/chat/completions")

STOP_WORDS = {"stop", "halt", "emergency"}
ACTIONS = {"mirror", "sync", "ai_pick", "xo_play", "gesture",
           "save_pose", "replay", "home", "stop", "status"}
GESTURES = {"wave", "dance", "nod", "shake_no", "bow", "point", "shrug", "sulk"}


def is_stop(text):
    return bool(STOP_WORDS & set(re.findall(r"\w+", text.lower())))


def check(reply):
    """Turn the LLM's JSON into (speech, command). Bad commands become None."""
    try:
        data = json.loads(reply)
        speech, command = str(data["speech"]), data.get("command")
    except (ValueError, KeyError, TypeError, AttributeError):
        return "I didn't get that.", None
    if not isinstance(command, dict) or command.get("action") not in list(ACTIONS):
        return speech, None
    params = command.get("params") or {}
    if not isinstance(params, dict):
        return speech, None
    if command["action"] == "gesture" and params.get("name") not in list(GESTURES):
        return speech, None
    return speech, {"action": command["action"], "params": params}


def respond(text, history):
    # Stop never waits for the LLM.
    if is_stop(text):
        return "Stopping.", {"action": "stop", "params": {}}
    command, label = intent(text)
    history.append({"role": "user", "content": text + (" [do: %s]" % label if label else "")})
    messages = [{"role": "system", "content": PROMPT}] + FEWSHOT + history[-4:]
    if BACKEND == "ollama":
        body = {"model": LLM, "stream": False, "messages": messages}
    else:   # llama-server: plain short sentence (the TX2 is slow)
        body = {"model": LLM, "stream": False, "messages": messages,
                "temperature": 0.8, "max_tokens": 32}
    request = urllib.request.Request(LLM_URL, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = json.load(response)
    reply = data["message"]["content"] if BACKEND == "ollama" else data["choices"][0]["message"]["content"]
    speech = re.sub(r"^\s*MIRROR:\s*", "", reply.strip()).split("\n")[0].strip()
    speech = " ".join(speech.split()[:18]) or "Whatever."
    history.append({"role": "assistant", "content": speech})
    return speech, command


def transcribe_cpp(wav):
    """Speech to text with whisper.cpp (works where faster-whisper cannot be installed)."""
    out = subprocess.run([os.environ["MIRROR_WHISPER_CPP"], "-m", os.environ["MIRROR_WHISPER_MODEL"],
                          "-f", wav, "-nt", "-np", "-l", "en"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    return " ".join(out.stdout.decode("utf-8", "replace").split())


def speak(speech, voice):
    """Say it. espeak-ng (robotic, works on the TX2) unless a Piper voice is set via MIRROR_VOICE."""
    spk = ["-D", os.environ["MIRROR_SPEAKER"]] if os.getenv("MIRROR_SPEAKER") else []
    try:
        if voice:
            subprocess.run([os.getenv("MIRROR_PIPER", "piper"), "-m", voice, "-f", "/tmp/mirror_out.wav"],
                           input=speech.encode(), check=True)
        else:
            subprocess.run(["espeak-ng", "-v", "en-us+m3", "-s", "150", "-p", "30",
                            "-w", "/tmp/mirror_out.wav", speech], check=True)
        subprocess.run(["aplay", "-q"] + spk + ["/tmp/mirror_out.wav"], check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        print("(could not speak: %s)" % exc)


_ARM = {"port": None}


def arm_send(command):
    """Move the follower: MIRROR_ARM=/dev/ttyUSB0 (its USB console, 115200). The board plays the
    gesture itself. 'mirror' needs nothing: the leader arm already drives the follower."""
    path = os.getenv("MIRROR_ARM")
    if not path or not command:
        return
    line = {"gesture": (command.get("params") or {}).get("name"), "home": "fold",
            "stop": "stop"}.get(command.get("action"))
    if not line:
        return
    try:
        if _ARM["port"] is None:
            import serial
            port = serial.Serial()
            port.port, port.baudrate, port.timeout = path, 115200, 1
            port.dtr = port.rts = False          # opening must not reset the board
            port.open()
            _ARM["port"] = port
        _ARM["port"].write((line + "\n").encode())
        print("arm <-", line)
    except Exception as exc:
        _ARM["port"] = None
        print("(arm not reachable: %s)" % exc)


def serve(port=8090):
    """Brain over the network: the laptop (mic + speaker) POSTs {"text": ...} to /ask and gets
    {"speech": ..., "command": ...} back.  python3 voice.py --serve [port]"""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    history = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", 0))
                text = str(json.loads(self.rfile.read(size).decode("utf-8"))["text"])[:300]
                speech, command = respond(text, history)
                status, out = 200, {"speech": speech, "command": command}
            except Exception as exc:
                status, out = 500, {"error": str(exc)}
            raw = json.dumps(out).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, fmt, *a):
            print("ask:", fmt % a)

    print("MIRROR brain listening on port %d" % port)
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()


def main():
    if "--serve" in sys.argv:
        rest = [a for a in sys.argv[sys.argv.index("--serve") + 1:] if a.isdigit()]
        serve(int(rest[0]) if rest else 8090)
        return
    typed = "--text" in sys.argv
    use_cpp = bool(os.getenv("MIRROR_WHISPER_CPP"))
    whisper = None
    if not typed and not use_cpp:
        from faster_whisper import WhisperModel
        whisper = WhisperModel(os.getenv("MIRROR_STT", "small.en"),
                               device=os.getenv("MIRROR_STT_DEVICE", "cpu"),
                               compute_type="int8")
    voice = os.getenv("MIRROR_VOICE")  # path to a Piper .onnx voice
    history = []
    while True:
        try:
            if typed:
                text = input("> ")
            else:
                input("Press Enter and speak...")
        except EOFError:
            break
        if not typed:
            mic = ["-D", os.environ["MIRROR_MIC"]] if os.getenv("MIRROR_MIC") else []
            subprocess.run(["arecord", "-q"] + mic + ["-d", "4", "-f", "S16_LE",
                            "-r", "16000", "-c", "1", "/tmp/mirror_in.wav"], check=True)
            if use_cpp:
                text = transcribe_cpp("/tmp/mirror_in.wav")
            else:
                segments, _ = whisper.transcribe("/tmp/mirror_in.wav",
                                                 language="en", vad_filter=True)
                text = " ".join(s.text for s in segments).strip()
            text = re.sub(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*", " ", text)   # [BLANK_AUDIO], (music) ...
            text = " ".join(text.split())
            print("Heard:", text or "(nothing - is the microphone plugged in?)")
        if not text:
            continue
        speech, command = respond(text, history)
        print("MIRROR:", speech)
        print("Command:", json.dumps(command, ensure_ascii=False))
        arm_send(command)
        if not typed or "--speak" in sys.argv:
            speak(speech, voice)


if __name__ == "__main__":
    main()
