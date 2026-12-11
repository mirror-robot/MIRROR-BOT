"""Voice commands: mic -> Whisper -> local LLM (Ollama) -> checked command -> Piper.

    python3 voice.py --text   type instead of speaking (needs only Ollama)
    python3 voice.py          press Enter, then speak for 4 seconds

Commands are only printed for now. Nothing is sent to the arm.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

PROMPT = (Path(__file__).parent / "mirror_prompt.txt").read_text(encoding="utf-8")
LLM = os.getenv("MIRROR_LLM", "qwen2.5:3b")
OLLAMA = "http://localhost:11434/api/chat"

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
    history.append({"role": "user", "content": text})
    body = {"model": LLM, "stream": False, "format": "json",
            "messages": [{"role": "system", "content": PROMPT}] + history[-8:]}
    request = urllib.request.Request(OLLAMA, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        reply = json.load(response)["message"]["content"]
    history.append({"role": "assistant", "content": reply})
    return check(reply)


def main():
    typed = "--text" in sys.argv
    if not typed:
        from faster_whisper import WhisperModel
        whisper = WhisperModel(os.getenv("MIRROR_STT", "small.en"),
                               device=os.getenv("MIRROR_STT_DEVICE", "cpu"),
                               compute_type="int8")
    voice = os.getenv("MIRROR_VOICE")  # path to a Piper .onnx voice
    history = []
    while True:
        if typed:
            text = input("> ")
        else:
            input("Press Enter and speak...")
            subprocess.run(["arecord", "-q", "-d", "4", "-f", "S16_LE",
                            "-r", "16000", "-c", "1", "/tmp/mirror_in.wav"], check=True)
            segments, _ = whisper.transcribe("/tmp/mirror_in.wav",
                                             language="en", vad_filter=True)
            text = " ".join(s.text for s in segments).strip()
            print("Heard:", text)
        if not text:
            continue
        speech, command = respond(text, history)
        print("MIRROR:", speech)
        print("Command:", json.dumps(command, ensure_ascii=False))
        if voice and not typed:
            subprocess.run(["piper", "-m", voice, "-f", "/tmp/mirror_out.wav"],
                           input=speech.encode(), check=True)
            subprocess.run(["aplay", "-q", "/tmp/mirror_out.wav"], check=True)


if __name__ == "__main__":
    main()
