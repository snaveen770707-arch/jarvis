"""
Speech recognition helper for Windows.

This module uses the optional ``speech_recognition`` package when available
and degrades gracefully when the dependency or microphone backend is missing.
"""

from __future__ import annotations

from typing import Optional

try:
    import speech_recognition as sr
except ImportError:
    sr = None
except Exception:
    sr = None


class WindowsSpeechRecognizer:
    """Wrapper around ``speech_recognition`` with safe runtime checks."""

    def __init__(self, sample_rate: int = 16000):
        if sr is None:
            raise RuntimeError("speech_recognition is not installed")

        self.recognizer = sr.Recognizer()
        self.sample_rate = sample_rate
        self.microphone = None

    def _get_microphone(self):
        if sr is None:
            raise RuntimeError("speech_recognition is not installed")

        if self.microphone is None:
            self.microphone = sr.Microphone(sample_rate=self.sample_rate)

        return self.microphone

    def listen_for_command(self, timeout: float = 5.0) -> Optional[str]:
        """
        Listen for audio input and convert it to text.

        Returns the recognized text or ``None`` when speech is unavailable or
        when no valid speech was detected.
        """
        if sr is None:
            print("[mic] speech_recognition is not installed", flush=True)
            return None

        try:
            microphone = self._get_microphone()
            with microphone as source:
                print("[mic] Listening...", flush=True)
                self.recognizer.adjust_for_ambient_noise(source, duration=0.2)
                audio = self.recognizer.listen(source, timeout=timeout, phrase_time_limit=10)

            try:
                recognize_google = getattr(self.recognizer, "recognize_google", None)
                if not callable(recognize_google):
                    print("[mic] Google recognizer is unavailable", flush=True)
                    return None

                text = recognize_google(audio)
                if not isinstance(text, str):
                    print("[mic] Speech service returned an unexpected result", flush=True)
                    return None

                print(f"[mic] Heard: {text}", flush=True)
                return text
            except sr.UnknownValueError:
                print("[mic] Could not understand audio", flush=True)
                return None
            except sr.RequestError as exc:
                print(f"[mic] Error with speech service: {exc}", flush=True)
                return None

        except (OSError, RuntimeError, ValueError) as exc:
            print(f"[mic] Microphone error: {exc}", flush=True)
            return None
        except Exception as exc:
            print(f"[mic] Error: {exc}", flush=True)
            return None

    def is_available(self) -> bool:
        """Check whether speech recognition and microphone access are usable."""
        if sr is None:
            return False

        try:
            microphone = self._get_microphone()
            with microphone as source:
                self.recognizer.adjust_for_ambient_noise(source, duration=0.1)
            return True
        except Exception:
            return False


def setup_windows_speech() -> Optional[WindowsSpeechRecognizer]:
    """Create and validate the speech recognizer."""
    if sr is None:
        print("[setup] speech_recognition is not installed", flush=True)
        return None

    try:
        recognizer = WindowsSpeechRecognizer()
        print("[setup] Testing Windows speech recognition...", flush=True)
        if recognizer.is_available():
            print("[setup] Windows speech recognition ready!", flush=True)
            return recognizer

        print("[setup] Microphone not available", flush=True)
        return None
    except Exception as exc:
        print(f"[setup] Speech recognition setup failed: {exc}", flush=True)
        return None
