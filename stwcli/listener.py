import collections
import json
import os
import queue
import threading

import numpy as np
import sounddevice as sd

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import vosk
from faster_whisper import WhisperModel

RATE = 16000
BLOCK_SECONDS = 0.05
BLOCK = int(RATE * BLOCK_SECONDS)

COMMAND_HINT = (
    "open, find, show, launch, search for, downloads folder, documents, desktop, "
    "pictures, music, videos, notepad, calculator, chrome, settings, exit"
)


def _rms(block):
    return float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))


class Listener:
    def __init__(self, wake="hey computer", model="base.en", language="en", paused=None):
        if language != "en" and model.endswith(".en"):
            model = model[:-3]
        self.wake = wake.lower().strip()
        self.language = language
        self.threshold = 500.0
        self.paused = paused or threading.Event()

        vosk.SetLogLevel(-1)
        self.wake_model = vosk.Model(lang="en-us")
        self.whisper = WhisperModel(model, device="cpu", compute_type="int8")

        self.blocks = queue.Queue()
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16",
                                     blocksize=BLOCK, callback=self._on_audio)

    def __enter__(self):
        self.stream.start()
        return self

    def __exit__(self, *exc):
        self.stream.stop()
        self.stream.close()

    def _on_audio(self, data, frames, time_info, status):
        self.blocks.put(data.copy())

    def _next(self):
        return self.blocks.get()

    def _flush(self):
        while True:
            try:
                self.blocks.get_nowait()
            except queue.Empty:
                return

    def calibrate(self, seconds=1.0):
        self._flush()
        levels = [_rms(self._next()) for _ in range(int(seconds / BLOCK_SECONDS))]
        self.threshold = max(float(np.median(levels)) * 2.5, 300.0)

    def wait_for_wake(self):
        self._flush()
        # restricting the grammar to the wake phrase makes Vosk fast and hard to fool;
        # "[unk]" soaks up every other word so normal speech doesn't match
        rec = vosk.KaldiRecognizer(self.wake_model, RATE, json.dumps([self.wake, "[unk]"]))
        while True:
            data = self._next().tobytes()
            if self.paused.is_set():
                rec.Reset()
                continue
            if rec.AcceptWaveform(data):
                heard = json.loads(rec.Result()).get("text", "")
            else:
                heard = json.loads(rec.PartialResult()).get("partial", "")
            if self.wake in heard:
                return

    def record_command(self, on_level=None, start_timeout=5.0, silence=0.8, max_len=8.0):
        pre_roll = collections.deque(maxlen=4)
        frames, quiet, waited = [], 0, 0
        while True:
            block = self._next()
            level = _rms(block)
            if on_level:
                on_level(level / (self.threshold * 4))
            loud = level > self.threshold
            if not frames:
                pre_roll.append(block)
                if loud:
                    frames.extend(pre_roll)
                else:
                    waited += 1
                    if waited * BLOCK_SECONDS >= start_timeout:
                        return None
                continue
            frames.append(block)
            quiet = 0 if loud else quiet + 1
            if quiet * BLOCK_SECONDS >= silence or len(frames) * BLOCK_SECONDS >= max_len:
                break
        return np.concatenate(frames).flatten().astype(np.float32) / 32768.0

    def transcribe(self, audio):
        segments, _ = self.whisper.transcribe(
            audio,
            language=self.language,
            beam_size=1,
            initial_prompt=COMMAND_HINT,
            condition_on_previous_text=False,
        )
        return " ".join(s.text for s in segments).strip()
