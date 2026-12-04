"""Microphone -> text. Records with sounddevice, recognises with Google's free web API."""
import collections

import numpy as np
import sounddevice as sd
import speech_recognition as sr

RequestError = sr.RequestError

RATE = 16000                 # samples per second
BLOCK = int(RATE * 0.05)     # 50 ms chunks


def _rms(block):
    return float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))


class Listener:
    def __init__(self, language="en-US"):
        self.language = language
        self.r = sr.Recognizer()
        self.threshold = 500.0
        sd.check_input_settings(samplerate=RATE, channels=1, dtype="int16")  # fails early if no mic

    def calibrate(self, seconds=1.0):
        """Measure background noise so it knows what 'silence' sounds like."""
        audio = sd.rec(int(RATE * seconds), samplerate=RATE, channels=1, dtype="int16")
        sd.wait()
        self.threshold = max(_rms(audio) * 2.5, 300.0)

    def listen_once(self, on_heard=None, silence=0.7, max_len=6.0):
        """Block until you say something; return the text, or None if unclear."""
        pre_roll = collections.deque(maxlen=6)        # keep ~0.3 s before speech starts
        frames, speaking, quiet_blocks = [], False, 0
        silence_blocks = int(silence / 0.05)
        max_blocks = int(max_len / 0.05)

        with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=BLOCK) as stream:
            while True:
                block, _ = stream.read(BLOCK)
                loud = _rms(block) > self.threshold
                if not speaking:
                    pre_roll.append(block.copy())
                    if loud:
                        speaking = True
                        frames.extend(pre_roll)
                    continue
                frames.append(block.copy())
                quiet_blocks = 0 if loud else quiet_blocks + 1
                if quiet_blocks >= silence_blocks or len(frames) >= max_blocks:
                    break

        if on_heard:
            on_heard()
        audio = sr.AudioData(np.concatenate(frames).tobytes(), RATE, 2)
        try:
            return self.r.recognize_google(audio, language=self.language)
        except sr.UnknownValueError:
            return None