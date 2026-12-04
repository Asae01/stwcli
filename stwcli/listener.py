"""Microphone -> text, using the SpeechRecognition library (Google's free web API)."""
import speech_recognition as sr

RequestError = sr.RequestError


class Listener:
    def __init__(self, language="en-US"):
        self.language = language
        self.r = sr.Recognizer()
        self.r.dynamic_energy_threshold = True
        self.r.pause_threshold = 0.7      # seconds of silence that ends a phrase
        self.mic = sr.Microphone()

    def calibrate(self, seconds=1.0):
        """Measure background noise so it knows what 'silence' sounds like."""
        with self.mic as src:
            self.r.adjust_for_ambient_noise(src, duration=seconds)

    def listen_once(self, on_heard=None):
        """Block until you say something; return the text, or None if unclear."""
        with self.mic as src:
            audio = self.r.listen(src, phrase_time_limit=6)
        if on_heard:
            on_heard()
        try:
            return self.r.recognize_google(audio, language=self.language)
        except sr.UnknownValueError:
            return None
