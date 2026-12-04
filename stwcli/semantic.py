import difflib
import re

import numpy as np

from .commands import FILLER, KNOWN_FOLDERS, Command, normalize

MODEL_REPO = "Xenova/all-MiniLM-L6-v2"

INTENTS = {
    "open": [
        "open downloads", "show me my documents", "i want to see my pictures",
        "take me to the desktop", "where are my downloaded files", "can i look at my music",
        "bring up my project folder", "launch notepad", "start chrome", "fire up the calculator",
        "i need my resume", "let me see the homework file", "pull up my videos",
    ],
    "close": [
        "close chrome", "shut spotify", "get rid of notepad", "i'm done with the calculator close it",
        "kill discord", "exit the browser", "stop spotify",
    ],
    "web": [
        "search youtube for lofi music", "play some music on youtube", "look up how to cook rice",
        "find videos of cats on youtube", "what is the weather today", "google the news",
        "search the internet for python tutorials", "i want to watch funny videos",
    ],
    "volume_up": ["volume up", "make it louder", "turn it up", "i can't hear anything", "increase the sound"],
    "volume_down": ["volume down", "make it quieter", "turn it down", "it's too loud", "lower the sound"],
    "mute": ["mute", "silence the sound", "turn off the audio", "unmute", "bring the sound back"],
    "lock": ["lock the pc", "lock my computer", "i'm stepping away secure the computer", "lock the screen"],
    "screenshot": ["take a screenshot", "capture the screen", "save a picture of my screen", "snap the screen"],
    "quit": ["exit", "stop listening", "goodbye", "turn yourself off", "shut down stwcli"],
}

STOP = FILLER | {
    "i", "i'm", "im", "want", "wanna", "see", "need", "let", "can", "could", "would", "you", "look", "at",
    "bring", "fire", "show", "open", "launch", "start", "find", "get", "go", "take", "where", "is", "are",
    "what", "whats", "some", "of", "on", "in", "with", "it", "that", "this", "just", "pull", "play",
    "search", "lookup", "close", "shut", "down", "kill", "exit", "rid", "done", "stop", "and", "about",
    "watch", "internet", "web", "files",
}


class Embedder:
    def __init__(self):
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        model_path = hf_hub_download(MODEL_REPO, "onnx/model_quantized.onnx")
        self.tokenizer = Tokenizer.from_file(hf_hub_download(MODEL_REPO, "tokenizer.json"))
        self.tokenizer.enable_padding()
        self.tokenizer.enable_truncation(128)
        self.session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        self.input_names = {i.name for i in self.session.get_inputs()}

    def embed(self, texts):
        encoded = self.tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.input_names:
            feed["token_type_ids"] = np.zeros_like(ids)
        tokens = self.session.run(None, feed)[0]
        # mean-pool over real tokens only, then normalise so a dot product is cosine similarity
        weights = mask[..., None].astype(np.float32)
        pooled = (tokens * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)


def _known_names(cfg):
    names = set(cfg.folders) | set(cfg.apps) | set(cfg.websites)
    for aliases, _, _ in KNOWN_FOLDERS.values():
        names.update(aliases)
    return sorted(names, key=len, reverse=True)


def _find_name(text, names):
    for name in names:
        if re.search(rf"\b{re.escape(name)}\b", text):
            return name
    for word in text.split():
        for name in names:
            if " " not in name and len(name) >= 4 and difflib.SequenceMatcher(None, word, name).ratio() >= 0.85:
                return name
    return None


def _leftover(text, also_drop=()):
    return " ".join(w for w in text.split() if w not in STOP and w not in also_drop)


class IntentMatcher:
    def __init__(self, threshold=0.5):
        self.threshold = threshold
        self.embedder = Embedder()
        pairs = [(intent, s) for intent, examples in INTENTS.items() for s in examples]
        self.labels = [p[0] for p in pairs]
        self.vectors = self.embedder.embed([p[1] for p in pairs])

    def classify(self, text):
        scores = self.vectors @ self.embedder.embed([text])[0]
        best = int(np.argmax(scores))
        return self.labels[best], float(scores[best])

    def parse(self, text, cfg):
        t = normalize(text)
        if not t:
            return None, 0.0
        intent, score = self.classify(t)
        if score < self.threshold:
            return None, score
        return self._to_command(intent, t, cfg), score

    def _to_command(self, intent, t, cfg):
        simple = {
            "volume_up": Command("volume", "up"),
            "volume_down": Command("volume", "down"),
            "mute": Command("volume", "mute"),
            "lock": Command("lock"),
            "screenshot": Command("screenshot"),
            "quit": Command("quit"),
        }
        if intent in simple:
            return simple[intent]

        if intent == "web":
            site = next((s for s in cfg.search if re.search(rf"\b{re.escape(s)}\b", t)), "google")
            m = re.search(r"\b(?:for|about)\s+(.+)$", t)
            query = _leftover(m.group(1) if m else t, also_drop={site})
            return Command("web", site, query=query) if query else None

        target = _find_name(t, _known_names(cfg)) or _leftover(t)
        return Command(intent, target) if target else None


_matcher = None
_failed = False


def get_matcher():
    global _matcher, _failed
    if _matcher is None and not _failed:
        try:
            _matcher = IntentMatcher()
        except Exception as e:
            _failed = True
            print(f"Meaning matching is off ({e}). Only exact command wording will work.")
    return _matcher
