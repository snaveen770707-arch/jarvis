from __future__ import annotations

import argparse
import json
import os
import queue
import random
import re
import time
import webbrowser
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

try:
    import pyttsx3
except ImportError:
    pyttsx3 = None

try:
    import sounddevice as sd
except ImportError:
    sd = None

try:
    from vosk import KaldiRecognizer, Model, SetLogLevel as _vosk_set_log_level
except ImportError:
    KaldiRecognizer = None
    Model = None
    _vosk_set_log_level = None

try:
    import speech_recognition as sr
except ImportError:
    sr = None
except Exception:
    sr = None


def set_log_level(level: int) -> None:
    if _vosk_set_log_level is None:
        return
    _vosk_set_log_level(level)


@dataclass(slots=True)
class AssistantConfig:
    model_path: Path = Path(__file__).with_name("model")
    sample_rate: int = 16000
    wake_phrase: str = "hey jarvis"
    active_window_seconds: float = 20.0
    duplicate_window_seconds: float = 1.5


@dataclass(slots=True)
class SessionMemory:
    last_command: str | None = None
    last_command_keyword: str | None = None
    last_action: str | None = None
    last_target: str | None = None
    last_query: str | None = None
    last_response: str | None = None
    preferred_language: str = "mix"
    name: str | None = None
    preferences: dict[str, str] = field(default_factory=dict)
    frequent_commands: Counter[str] = field(default_factory=Counter)


@dataclass(slots=True)
class CommandIntent:
    keyword: str
    raw_text: str
    target: str | None = None
    query: str | None = None
    tone: str = "neutral"


class JarvisAssistant:
    WEB_TARGETS = {
        "youtube": "https://www.youtube.com",
        "youtube music": "https://music.youtube.com",
        "google": "https://www.google.com",
        "gmail": "https://mail.google.com",
        "spotify": "https://open.spotify.com",
        "chatgpt": "https://chat.openai.com",
        "browser": "https://www.google.com",
    }

    APP_TARGETS = {
        "notepad": "notepad.exe",
        "calculator": "calc.exe",
        "paint": "mspaint.exe",
        "file explorer": "explorer.exe",
        "explorer": "explorer.exe",
        "chrome": "chrome.exe",
        "edge": "msedge.exe",
    }

    TARGET_ALIASES = {
        "yt": "youtube",
        "mail": "gmail",
        "music": "youtube music",
        "files": "file explorer",
    }

    DISPLAY_NAMES = {
        "youtube": "YouTube",
        "youtube music": "YouTube Music",
        "google": "Google",
        "gmail": "Gmail",
        "spotify": "Spotify",
        "chatgpt": "ChatGPT",
        "browser": "browser",
        "notepad": "Notepad",
        "calculator": "Calculator",
        "paint": "Paint",
        "file explorer": "File Explorer",
        "explorer": "File Explorer",
        "chrome": "Chrome",
        "edge": "Edge",
    }

    TAMIL_HINTS = {
        "enna",
        "venum",
        "venuma",
        "sollu",
        "sollunga",
        "pannu",
        "pannunga",
        "pannalama",
        "paatu",
        "konjam",
        "inga",
        "irukken",
        "ippo",
        "seri",
        "sari",
        "vera",
        "edhavathu",
    }

    TONE_HINTS = {
        "tired": (
            "tired",
            "sleepy",
            "exhausted",
            "drained",
            "worn out",
            "romba tired",
            "sorva",
            "sorvaa",
        ),
        "excited": (
            "excited",
            "awesome",
            "super",
            "semma",
            "lets go",
            "pumped",
            "nice",
        ),
        "frustrated": (
            "frustrated",
            "annoyed",
            "irritated",
            "stuck",
            "not working",
            "problem",
            "broken",
            "error",
            "fail",
            "sariya illa",
        ),
    }

    ACTION_WORDS = {
        "open",
        "play",
        "search",
        "google",
        "shutdown",
        "lock",
        "time",
        "date",
        "stop",
        "exit",
        "repeat",
        "volume",
        "call",
        "name",
        "music",
    }

    def __init__(
        self,
        config: AssistantConfig | None = None,
        *,
        force_text_mode: bool = False,
        dry_run: bool = False,
        enable_tts: bool = True,
    ) -> None:
        self.config = config or AssistantConfig()
        self.force_text_mode = force_text_mode
        self.dry_run = dry_run
        self.memory = SessionMemory()
        self.audio_queue: queue.Queue[bytes] = queue.Queue()
        self.tts_engine = self._build_tts_engine() if enable_tts else None
        self.model: Any | None = None
        self.recognizer: Any | None = None
        self.speech_recognizer: Any | None = None  # For Google Speech Recognition
        self.microphone: Any | None = None  # Microphone for Google Speech Recognition
        self.running = True
        self.active_until = 0.0
        self.ignore_audio_until = 0.0
        self.last_processed_text = ""
        self.last_processed_at = 0.0
        self.command_count = 0
        self.last_suggestion_at = 0.0

    def _build_tts_engine(self) -> Any | None:
        if pyttsx3 is None:
            return None

        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", 185)
            engine.setProperty("volume", 1.0)
            voices_property = engine.getProperty("voices")
            voices: list[Any] = []
            if voices_property and hasattr(voices_property, "__iter__"):
                try:
                    voices = list(voices_property)  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    voices = []
            preferred_keywords = ("heera", "zira", "david", "mark", "india", "english")
            selected_voice = None

            if voices:
                for keyword in preferred_keywords:
                    for voice in voices:
                        voice_text = f"{voice.id} {voice.name}".lower()
                        if keyword in voice_text:
                            selected_voice = voice.id
                            break
                    if selected_voice:
                        break

            if selected_voice:
                engine.setProperty("voice", selected_voice)

            return engine
        except Exception:
            return None

    def normalize_text(self, text: str) -> str:
        cleaned = text.lower().strip()
        cleaned = re.sub(r"[^a-z0-9\u0b80-\u0bff\s]", " ", cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()

    def detect_language(self, text: str) -> str:
        normalized = self.normalize_text(text)
        if not normalized:
            return self.memory.preferred_language

        if re.search(r"[\u0b80-\u0bff]", normalized):
            return "ta"

        if set(normalized.split()) & self.TAMIL_HINTS:
            return "mix"

        return "en"

    def detect_tone(self, text: str) -> str:
        normalized = self.normalize_text(text)

        for tone, hints in self.TONE_HINTS.items():
            if any(hint in normalized for hint in hints):
                return tone

        return "neutral"

    def pick_line(self, options: dict[str, list[str]], language: str) -> str:
        selected = options.get(language) or options.get("mix") or next(iter(options.values()))
        return random.choice(selected)

    def speak(self, text: str) -> None:
        if not text:
            return

        self.memory.last_response = text
        print(f"Jarvis: {text}", flush=True)
        self.ignore_audio_until = time.monotonic() + 1.2

        if self.tts_engine is None:
            return

        try:
            self.tts_engine.say(text)
            self.tts_engine.runAndWait()
        except Exception:
            self.tts_engine = None
        finally:
            self._drain_audio_queue()

    def _drain_audio_queue(self) -> None:
        while not self.audio_queue.empty():
            try:
                self.audio_queue.get_nowait()
            except queue.Empty:
                return

    def build_startup_greeting(self, now: datetime | None = None) -> str:
        moment = now or datetime.now()
        hour = moment.hour

        if 5 <= hour < 12:
            return random.choice(
                [
                    "Good morning! System online. Ready for the day ah?",
                    "Morning. All systems green. Enna start pannalam?",
                    "Good morning. Jarvis active. First move enna?",
                ]
            )
        if 12 <= hour < 17:
            return random.choice(
                [
                    "Good afternoon! Everything running smoothly.",
                    "Afternoon. Systems steady. Enna help venum?",
                    "Good afternoon. Jarvis online. What's next?",
                ]
            )
        return random.choice(
            [
                "Good evening! System active. Relax mode ah?",
                "Evening. All set here. Work continue pannalama?",
                "Good evening. Systems are up. Sollunga.",
            ]
        )

    def build_activation_reply(self) -> str:
        return random.choice(["Yes, I'm here.", "Sollunga.", "At your service."])

    def model_is_ready(self) -> bool:
        for folder_name in ("am", "conf", "graph"):
            folder = self.config.model_path / folder_name
            if not folder.is_dir():
                return False

            if not any(entry.name != ".gitkeep" for entry in folder.iterdir()):
                return False

        return True

    def setup_voice(self) -> bool:
        if self.force_text_mode:
            return False

        if Model is not None and KaldiRecognizer is not None and sd is not None:
            if self.model_is_ready():
                try:
                    set_log_level(-1)
                    self.model = Model(str(self.config.model_path))
                    self.recognizer = KaldiRecognizer(self.model, self.config.sample_rate)
                    print(f"[setup] ✅ Vosk voice mode ready!", flush=True)
                    return True
                except Exception:
                    self.model = None
                    self.recognizer = None
        
        if sr is not None and sd is not None:
            try:
                self.speech_recognizer = sr.Recognizer()
                print(f"[setup] ✅ Google Speech Recognition ready!", flush=True)
                return True
            except Exception:
                self.speech_recognizer = None
                return False
        
        return False

    def activate(self, duration: float | None = None) -> None:
        active_seconds = duration if duration is not None else self.config.active_window_seconds
        self.active_until = time.monotonic() + active_seconds

    def deactivate(self) -> None:
        self.active_until = 0.0

    def is_active(self) -> bool:
        return time.monotonic() < self.active_until

    def strip_wake_phrase(self, text: str) -> str:
        pattern = rf"\b{re.escape(self.config.wake_phrase)}\b"
        stripped = re.sub(pattern, " ", text, count=1, flags=re.IGNORECASE)
        return re.sub(r"\s+", " ", stripped).strip()

    def extract_wake_command(self, text: str) -> tuple[bool, str]:
        pattern = rf"\b{re.escape(self.config.wake_phrase)}\b"
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if not match:
            return False, text

        return True, self.strip_wake_phrase(text)

    def _audio_callback(self, indata: Any, frames: int, audio_time: Any, status: Any) -> None:
        del frames, audio_time, status
        self.audio_queue.put(bytes(indata))

    def run(self) -> None:
        self.speak(self.build_startup_greeting())

        voice_ready = self.setup_voice()
        if voice_ready:
            if self.run_voice_mode():
                return
            print("[voice] Falling back to text mode.", flush=True)
        elif not self.force_text_mode:
            if not self.model_is_ready():
                print(
                    f"[setup] Voice model is incomplete in {self.config.model_path}. "
                    "Copy the full Vosk model there. Using text mode for now.",
                    flush=True,
                )
            else:
                print("[setup] Voice dependencies are missing. Using text mode for now.", flush=True)

        self.run_text_mode()

    def run_voice_mode(self) -> bool:
        # Use Vosk if available
        if self.recognizer is not None and sd is not None:
            return self._run_vosk_mode()
        
        # Fall back to Google Speech Recognition
        if self.speech_recognizer is not None:
            return self._run_google_speech_mode()
        
        return False
    
    def _run_vosk_mode(self) -> bool:
        """Run voice mode using Vosk offline speech recognition"""
        try:
            if sd is None or self.recognizer is None:
                return False
                
            with sd.RawInputStream(
                samplerate=self.config.sample_rate,
                blocksize=8000,
                dtype="int16",
                channels=1,
                callback=self._audio_callback,
            ):
                while self.running:
                    data = self.audio_queue.get()
                    if time.monotonic() < self.ignore_audio_until:
                        continue

                    if self.recognizer.AcceptWaveform(data):
                        result = json.loads(self.recognizer.Result())
                        transcript = result.get("text", "").strip()
                        if transcript:
                            self.process_transcript(transcript)
            return True
        except KeyboardInterrupt:
            print("\nJarvis: Session closed.", flush=True)
            return True
        except Exception as exc:
            print(f"[voice] {exc}", flush=True)
            return False
    
    def _run_google_speech_mode(self) -> bool:
        """Run voice mode using Google Speech Recognition with sounddevice"""
        if sr is None or sd is None or self.speech_recognizer is None:
            print("[voice] Google Speech Recognition not available (missing dependencies)", flush=True)
            return False
            
        try:
            print("[voice] 🎤 Listening for 'Hey Jarvis'...", flush=True)
            
            while self.running:
                try:
                    print("[voice] Listening... (speak now)", flush=True)
                    # Record audio using sounddevice
                    import numpy as np
                    duration = 10  # Record up to 10 seconds
                    sample_rate = 16000
                    
                    audio_data = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1, dtype='int16')
                    sd.wait()
                    
                    # Convert to AudioData format for speech_recognition
                    audio_bytes = audio_data.tobytes()
                    audio = sr.AudioData(audio_bytes, sample_rate, 2)
                    
                    try:
                        print("[voice] Processing...", flush=True)
                        transcript = self.speech_recognizer.recognize_google(audio)
                        if transcript:
                            print(f"[voice] Heard: {transcript}", flush=True)
                            self.process_transcript(transcript)
                    except sr.UnknownValueError:
                        print("[voice] Could not understand audio", flush=True)
                    except sr.RequestError as e:
                        print(f"[voice] Speech service error: {e}", flush=True)
                
                except KeyboardInterrupt:
                    break
                except Exception as e:
                    print(f"[voice] Recording error: {e}", flush=True)
                    time.sleep(1)
            
            print("\nJarvis: Session closed.", flush=True)
            return True
        except Exception as exc:
            print(f"[voice] {exc}", flush=True)
            return False

    def run_text_mode(self) -> None:
        print("[startup] Waiting for wake word: Hey Jarvis", flush=True)
        print("\n" + "="*50, flush=True)
        print("[text mode] Say or type 'Hey Jarvis' to activate.", flush=True)
        print("="*50, flush=True)
        print("\nExample commands:", flush=True)
        print("  • Hey Jarvis, what time is it?", flush=True)
        print("  • Hey Jarvis, open Chrome", flush=True)
        print("  • Hey Jarvis, search Google for Python tutorial", flush=True)
        print("  • Hey Jarvis, play music", flush=True)
        print("  • Hey Jarvis, open Notepad", flush=True)
        print("\nType 'exit' or 'stop' to quit\n", flush=True)

        while self.running:
            try:
                user_text = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("", flush=True)
                return

            if user_text.lower() in {"exit", "quit", "stop"}:
                self.running = False
                print("Jarvis: Alright. Going silent. Call me when you need me.", flush=True)
                return

            if user_text:
                self.process_transcript(user_text)

    def process_transcript(self, transcript: str) -> None:
        normalized = self.normalize_text(transcript)
        if not normalized:
            return

        now = time.monotonic()
        if (
            normalized == self.last_processed_text
            and now - self.last_processed_at < self.config.duplicate_window_seconds
        ):
            return

        self.last_processed_text = normalized
        self.last_processed_at = now

        woke, inline_command = self.extract_wake_command(normalized)
        if woke:
            self.activate()
            self.speak(self.build_activation_reply())
            if inline_command:
                self.handle_command(inline_command)
            return

        if self.is_active():
            self.handle_command(normalized)

    def parse_command(self, command: str) -> CommandIntent:
        normalized = self.normalize_text(self.strip_wake_phrase(command))
        tone = self.detect_tone(normalized)

        if name := self.extract_name(normalized):
            return CommandIntent("SET_NAME", normalized, query=name, tone=tone)

        if preference := self.extract_preference(normalized):
            key, value = preference
            return CommandIntent("SET_PREFERENCE", normalized, target=key, query=value, tone=tone)

        if normalized in {"stop", "go silent", "be silent", "sleep"}:
            return CommandIntent("EXIT", normalized, tone=tone)

        if normalized in {
            "shutdown system",
            "shut down system",
            "shutdown pc",
            "shut down pc",
            "turn off system",
            "turn off pc",
            "power off system",
        }:
            return CommandIntent("SYSTEM_SHUTDOWN", normalized, tone=tone)

        if normalized in {
            "lock system",
            "lock pc",
            "lock computer",
            "lock workstation",
            "lock the system",
        }:
            return CommandIntent("LOCK_WORKSTATION", normalized, tone=tone)

        if normalized in {
            "volume up",
            "increase volume",
            "raise volume",
            "sound up",
            "increase sound",
        }:
            return CommandIntent("VOLUME_UP", normalized, tone=tone)

        if normalized in {"exit", "quit", "shutdown", "close jarvis"}:
            return CommandIntent("SHUTDOWN", normalized, tone=tone)

        if normalized in {"repeat that", "say that again"}:
            return CommandIntent("REPEAT_RESPONSE", normalized, tone=tone)

        if "time" in normalized:
            return CommandIntent("GET_TIME", normalized, tone=tone)

        if "date" in normalized or "what day" in normalized or "today s date" in normalized:
            return CommandIntent("GET_DATE", normalized, tone=tone)

        if normalized in {"open it", "open that", "open previous"}:
            return CommandIntent("OPEN_LAST", normalized, tone=tone)

        if normalized.startswith("open "):
            target = self.clean_target(normalized[5:].strip())
            return CommandIntent(self.build_open_keyword(target), normalized, target=target, tone=tone)

        if normalized in {"play music", "play some music", "play songs", "play something"}:
            return CommandIntent("PLAY_MUSIC", normalized, target="youtube", query="music", tone=tone)

        if normalized.startswith("play "):
            query = normalized[5:].strip()
            if query in {"music", "some music", "songs"}:
                return CommandIntent("PLAY_MUSIC", normalized, target="youtube", query="music", tone=tone)
            return CommandIntent("PLAY_MEDIA", normalized, target="youtube", query=query, tone=tone)

        if normalized.startswith("search youtube for "):
            query = normalized[len("search youtube for ") :].strip()
            return CommandIntent("SEARCH_YOUTUBE", normalized, target="youtube", query=query, tone=tone)

        if normalized.startswith("search google for "):
            query = normalized[len("search google for ") :].strip()
            return CommandIntent("SEARCH_GOOGLE", normalized, target="google", query=query, tone=tone)

        if normalized.startswith("search on youtube "):
            query = normalized[len("search on youtube ") :].strip()
            return CommandIntent("SEARCH_YOUTUBE", normalized, target="youtube", query=query, tone=tone)

        if normalized.startswith("search on google "):
            query = normalized[len("search on google ") :].strip()
            return CommandIntent("SEARCH_GOOGLE", normalized, target="google", query=query, tone=tone)

        if normalized.startswith("search for "):
            return self.build_search_intent(normalized, normalized[11:].strip(), tone)

        if normalized.startswith("search "):
            return self.build_search_intent(normalized, normalized[7:].strip(), tone)

        if normalized.startswith("google "):
            query = normalized[7:].strip()
            return CommandIntent("SEARCH_GOOGLE", normalized, target="google", query=query, tone=tone)

        if tone != "neutral" and self.is_emotion_only(normalized):
            return CommandIntent("CHECK_IN", normalized, tone=tone)

        return CommandIntent("UNKNOWN", normalized, tone=tone)

    def build_search_intent(self, raw_text: str, query: str, tone: str) -> CommandIntent:
        if self.memory.last_action in {"play", "search"} and self.memory.last_target == "youtube":
            return CommandIntent("SEARCH_YOUTUBE", raw_text, target="youtube", query=query, tone=tone)
        return CommandIntent("SEARCH_GOOGLE", raw_text, target="google", query=query, tone=tone)

    def is_emotion_only(self, normalized: str) -> bool:
        tokens = set(normalized.split())
        return not tokens & self.ACTION_WORDS

    def extract_name(self, normalized: str) -> str | None:
        for pattern in (r"\bmy name is ([a-z ]+)$", r"\bcall me ([a-z ]+)$"):
            match = re.search(pattern, normalized)
            if match:
                return self.format_name(match.group(1))
        return None

    def extract_preference(self, normalized: str) -> tuple[str, str] | None:
        favorite_match = re.search(r"\bmy favorite ([a-z ]+) is ([a-z0-9 ]+)$", normalized)
        if favorite_match:
            key = self.preference_key(favorite_match.group(1))
            value = favorite_match.group(2).strip()
            return key, value

        for prefix in ("i like ", "i prefer "):
            if normalized.startswith(prefix):
                value = normalized[len(prefix) :].strip()
                if value:
                    key = "music" if any(word in value for word in ("music", "song", "lofi", "jazz")) else "general"
                    return key, value

        return None

    def preference_key(self, label: str) -> str:
        normalized = self.normalize_text(label)
        return re.sub(r"\s+", "_", normalized) or "general"

    def format_name(self, text: str) -> str:
        parts = [part.capitalize() for part in text.split() if part]
        return " ".join(parts[:2])

    def build_open_keyword(self, target: str) -> str:
        if target in self.WEB_TARGETS or target in self.APP_TARGETS:
            slug = re.sub(r"[^a-z0-9]+", "_", target).strip("_").upper()
            return f"OPEN_{slug}"
        return "OPEN_GENERIC"

    def handle_command(self, command: str) -> None:
        language = self.detect_language(command)
        intent = self.parse_command(command)

        self.memory.preferred_language = language
        self.memory.last_command = command
        self.memory.last_command_keyword = intent.keyword
        self.command_count += 1

        if intent.keyword not in {"UNKNOWN", "CHECK_IN"}:
            self.memory.frequent_commands[intent.keyword] += 1

        self.execute_intent(intent, language)

    def execute_intent(self, intent: CommandIntent, language: str) -> None:
        keyword = intent.keyword

        if keyword == "SET_NAME":
            self.memory.name = intent.query
            self.speak(self.add_name("Noted."))
            return

        if keyword == "SET_PREFERENCE":
            if intent.target and intent.query:
                self.memory.preferences[intent.target] = intent.query
            self.speak(self.compose_reply("Preference saved.", language, intent.tone))
            return

        if keyword == "EXIT":
            self.deactivate()
            self.memory.last_action = "silent"
            self.speak("Alright. Going silent. Call me when you need me.")
            return

        if keyword == "SYSTEM_SHUTDOWN":
            self.memory.last_action = "system_shutdown"
            self.speak(self.compose_reply("Shutting the system down in five seconds...", language, intent.tone))
            if not self.run_system_command('shutdown /s /t 5'):
                self.speak(self.error_reply(language, intent.tone))
            else:
                self.running = False
            return

        if keyword == "LOCK_WORKSTATION":
            self.memory.last_action = "lock_workstation"
            self.speak(self.compose_reply("Locking the workstation...", language, intent.tone))
            if not self.run_system_command("rundll32.exe user32.dll,LockWorkStation"):
                self.speak(self.error_reply(language, intent.tone))
            return

        if keyword == "VOLUME_UP":
            self.memory.last_action = "volume_up"
            self.speak(self.compose_reply("Turning the volume up...", language, intent.tone))
            if not self.run_system_command("nircmd.exe changesysvolume 2000"):
                self.speak(self.error_reply(language, intent.tone))
            return

        if keyword == "SHUTDOWN":
            self.running = False
            self.memory.last_action = "shutdown"
            self.speak(self.compose_reply("Shutting down for now.", language, intent.tone))
            return

        if keyword == "REPEAT_RESPONSE":
            if self.memory.last_response:
                self.speak(self.memory.last_response)
            else:
                self.speak(self.compose_reply("Nothing to repeat yet.", language, intent.tone))
            return

        if keyword == "GET_TIME":
            current_time = datetime.now().strftime("%I:%M %p").lstrip("0")
            reply = self.pick_line(
                {
                    "en": [f"It's {current_time}."],
                    "mix": [f"Ippo {current_time}."],
                    "ta": [f"Ippo neram {current_time}."],
                },
                language,
            )
            self.speak(self.compose_reply(reply, language, intent.tone))
            return

        if keyword == "GET_DATE":
            today = datetime.now().strftime("%B %d, %Y")
            reply = self.pick_line(
                {
                    "en": [f"Today is {today}."],
                    "mix": [f"Innikki {today}."],
                    "ta": [f"Innikki date {today}."],
                },
                language,
            )
            self.speak(self.compose_reply(reply, language, intent.tone))
            return

        if keyword == "CHECK_IN":
            self.speak(self.tone_check_in(language, intent.tone))
            return

        if keyword == "OPEN_LAST":
            self.reopen_last_target(language, intent.tone)
            return

        if keyword.startswith("OPEN_"):
            self.handle_open(intent.target or "", language, intent.tone, intent.keyword)
            return

        if keyword == "PLAY_MUSIC":
            self.play_default_music(language, intent.tone)
            return

        if keyword == "PLAY_MEDIA":
            self.handle_play(intent.query or "", language, intent.tone)
            return

        if keyword == "SEARCH_YOUTUBE":
            self.handle_search(intent.query or "", language, intent.tone, target="youtube")
            return

        if keyword == "SEARCH_GOOGLE":
            self.handle_search(intent.query or "", language, intent.tone, target="google")
            return

        self.speak(self.error_reply(language, intent.tone))

    def tone_check_in(self, language: str, tone: str) -> str:
        if tone == "tired":
            return self.pick_line(
                {
                    "en": ["Take it easy... I've got this."],
                    "mix": ["Take it easy... I've got this."],
                    "ta": ["Take it easy... naan handle panren."],
                },
                language,
            )

        if tone == "excited":
            return self.pick_line(
                {
                    "en": ["Nice! Let's do it."],
                    "mix": ["Nice! Let's do it."],
                    "ta": ["Nice! Polam."],
                },
                language,
            )

        if tone == "frustrated":
            return self.pick_line(
                {
                    "en": ["Relax... we'll fix it."],
                    "mix": ["Relax... we'll fix it."],
                    "ta": ["Relax... fix pannidalaam."],
                },
                language,
            )

        return self.compose_reply("System ready. Enna help venum?", language, tone)

    def tone_prefix(self, language: str, tone: str) -> str:
        if tone == "tired":
            return self.pick_line(
                {
                    "en": ["Take it easy..."],
                    "mix": ["Take it easy..."],
                    "ta": ["Take it easy..."],
                },
                language,
            )

        if tone == "excited":
            return self.pick_line(
                {
                    "en": ["Nice!"],
                    "mix": ["Nice!"],
                    "ta": ["Nice!"],
                },
                language,
            )

        if tone == "frustrated":
            return self.pick_line(
                {
                    "en": ["Relax..."],
                    "mix": ["Relax..."],
                    "ta": ["Relax..."],
                },
                language,
            )

        return ""

    def compose_reply(
        self,
        base_text: str,
        language: str,
        tone: str = "neutral",
        *,
        personalize: bool = False,
    ) -> str:
        reply = base_text

        if personalize and self.should_use_name():
            reply = self.add_name(reply)

        prefix = self.tone_prefix(language, tone)
        if prefix:
            reply = f"{prefix} {reply}"

        return reply

    def should_use_name(self) -> bool:
        return bool(self.memory.name and self.command_count % 2 == 0)

    def add_name(self, text: str) -> str:
        if not self.memory.name:
            return text

        name = self.memory.name
        if text.endswith("..."):
            return f"{text[:-3]}, {name}..."
        if text.endswith("."):
            return f"{text[:-1]}, {name}."
        if text.endswith("?"):
            return f"{text[:-1]}, {name}?"
        return f"{text}, {name}."

    def error_reply(self, language: str, tone: str) -> str:
        if tone == "frustrated":
            return self.pick_line(
                {
                    "en": ["Relax... we'll fix it. Try again."],
                    "mix": ["Relax... we'll fix it. Try pannalaam again."],
                    "ta": ["Relax... fix pannidalaam. Try pannalaam again."],
                },
                language,
            )

        return self.pick_line(
            {
                "en": ["Hmm... something didn't go right."],
                "mix": ["Try pannalaam again."],
                "ta": ["Hmm... something didn't go right."],
            },
            language,
        )

    def clean_target(self, target: str) -> str:
        cleaned = target.strip().removeprefix("the ").strip()
        return self.TARGET_ALIASES.get(cleaned, cleaned)

    def display_name(self, target: str) -> str:
        return self.DISPLAY_NAMES.get(target, target.title())

    def reopen_last_target(self, language: str, tone: str) -> None:
        if not self.memory.last_target:
            self.speak(self.compose_reply("Nothing recent to reopen yet.", language, tone))
            return

        if self.memory.last_action == "open":
            self.handle_open(self.memory.last_target, language, tone, "OPEN_LAST")
            return

        if self.memory.last_action == "play" and self.memory.last_query == "music":
            self.play_default_music(language, tone)
            return

        if self.memory.last_action == "play" and self.memory.last_target == "youtube" and self.memory.last_query:
            self.handle_play(self.memory.last_query, language, tone)
            return

        if self.memory.last_action == "search" and self.memory.last_query:
            target = "youtube" if self.memory.last_target == "youtube" else "google"
            self.handle_search(self.memory.last_query, language, tone, target=target)
            return

        self.handle_open(self.memory.last_target, language, tone, "OPEN_LAST")

    def handle_open(self, target: str, language: str, tone: str, keyword: str) -> None:
        cleaned_target = self.clean_target(target)
        if not cleaned_target:
            self.speak(self.compose_reply("Enna open pannanum?", language, tone))
            return

        try:
            if cleaned_target in self.WEB_TARGETS:
                self.open_url(self.WEB_TARGETS[cleaned_target])
                self.memory.last_action = "open"
                self.memory.last_target = cleaned_target
                self.memory.last_query = None
                reply = f"Opening {self.display_name(cleaned_target)}..."
                self.speak(self.compose_reply(reply, language, tone, personalize=keyword != "OPEN_LAST"))
                self.maybe_offer_suggestion(language)
                return

            if cleaned_target in self.APP_TARGETS:
                fallback_url = self.WEB_TARGETS["browser"] if cleaned_target in {"chrome", "edge"} else None
                opened_target = self.open_app(
                    self.APP_TARGETS[cleaned_target],
                    logical_target=cleaned_target,
                    fallback_url=fallback_url,
                    fallback_target="browser",
                )
                self.memory.last_action = "open"
                self.memory.last_target = opened_target
                self.memory.last_query = None
                if opened_target == cleaned_target:
                    reply = f"Opening {self.display_name(cleaned_target)}..."
                else:
                    reply = "Opening browser instead..."
                self.speak(self.compose_reply(reply, language, tone, personalize=True))
                self.maybe_offer_suggestion(language)
                return

            self.handle_search(cleaned_target, language, tone, target="google")
        except Exception:
            self.speak(self.error_reply(language, tone))

    def handle_play(self, query: str, language: str, tone: str) -> None:
        cleaned_query = query.strip()
        if not cleaned_query:
            self.play_default_music(language, tone)
            return

        try:
            self.open_url(f"https://www.youtube.com/results?search_query={quote_plus(cleaned_query)}")
            self.memory.last_action = "play"
            self.memory.last_target = "youtube"
            self.memory.last_query = cleaned_query
            self.speak(
                self.compose_reply(
                    f"Playing {cleaned_query} on YouTube...",
                    language,
                    tone,
                    personalize=True,
                )
            )
            self.maybe_offer_suggestion(language)
        except Exception:
            self.speak(self.error_reply(language, tone))

    def play_default_music(self, language: str, tone: str) -> None:
        try:
            self.open_url(self.WEB_TARGETS["youtube music"])
            self.memory.last_action = "play"
            self.memory.last_target = "youtube"
            self.memory.last_query = "music"
            self.speak(self.compose_reply("Playing music now...", language, tone, personalize=True))
            self.maybe_offer_suggestion(language)
        except Exception:
            self.speak(self.error_reply(language, tone))

    def handle_search(self, query: str, language: str, tone: str, *, target: str) -> None:
        cleaned_query = query.strip()
        if not cleaned_query:
            self.speak(self.compose_reply("Enna search pannanum?", language, tone))
            return

        try:
            if target == "youtube":
                url = f"https://www.youtube.com/results?search_query={quote_plus(cleaned_query)}"
                reply = f"Searching YouTube for {cleaned_query}..."
                self.memory.last_action = "search"
                self.memory.last_target = "youtube"
            else:
                url = f"https://www.google.com/search?q={quote_plus(cleaned_query)}"
                reply = f"Searching for {cleaned_query}..."
                self.memory.last_action = "search"
                self.memory.last_target = "google"

            self.open_url(url)
            self.memory.last_query = cleaned_query
            self.speak(self.compose_reply(reply, language, tone, personalize=True))
            self.maybe_offer_suggestion(language)
        except Exception:
            self.speak(self.error_reply(language, tone))

    def open_url(self, url: str) -> None:
        if self.dry_run:
            return
        if not webbrowser.open(url):
            raise RuntimeError(f"Could not open URL: {url}")

    def run_system_command(self, command: str) -> bool:
        if self.dry_run:
            return True
        return os.system(command) == 0

    def open_app(
        self,
        application: str,
        logical_target: str,
        fallback_url: str | None = None,
        fallback_target: str = "browser",
    ) -> str:
        if self.dry_run:
            return logical_target

        try:
            os.startfile(application)  # type: ignore[attr-defined]
            return logical_target
        except OSError:
            if fallback_url:
                self.open_url(fallback_url)
                return fallback_target
            raise

    def maybe_offer_suggestion(self, language: str) -> None:
        if self.command_count < 4 or self.command_count % 4 != 0:
            return

        now = time.monotonic()
        if now - self.last_suggestion_at < 900 or random.random() > 0.25:
            return

        self.last_suggestion_at = now
        music_preference = self.memory.preferences.get("music")
        top_command = self.memory.frequent_commands.most_common(1)

        if music_preference:
            line = f"Shall I play {music_preference}?"
        elif top_command and top_command[0][0].startswith("PLAY"):
            line = "Shall I play music?"
        elif top_command and top_command[0][0] == "OPEN_CHROME":
            line = "Want me to open Chrome?"
        else:
            line = random.choice(
                [
                    "You've been working a while... break venuma?",
                    "Shall I play something?",
                    "Want me to open something?",
                ]
            )

        self.speak(line)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Local JARVIS voice assistant")
    parser.add_argument("--text", action="store_true", help="Force text mode instead of microphone input.")
    parser.add_argument("--dry-run", action="store_true", help="Skip opening apps and websites.")
    parser.add_argument("--intent", metavar="TEXT", help="Translate text into a system command keyword and exit.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.intent:
        assistant = JarvisAssistant(force_text_mode=True, dry_run=True, enable_tts=False)
        print(assistant.parse_command(args.intent).keyword)
        return 0

    assistant = JarvisAssistant(force_text_mode=args.text, dry_run=args.dry_run)
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
