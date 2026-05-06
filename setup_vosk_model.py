#!/usr/bin/env python3
"""
Download and set up the Vosk speech recognition model.
"""

from __future__ import annotations

import shutil
import urllib.request
import zipfile
from pathlib import Path


MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
MODEL_ARCHIVE_DIRNAME = "vosk-model-small-en-us-0.15"
MODEL_PARTS = ("am", "conf", "graph")


def download_vosk_model() -> bool:
    """Download the English Vosk model for speech recognition."""
    project_dir = Path(__file__).parent
    model_dir = project_dir / "model"
    temp_zip = project_dir / "vosk_model.zip"
    extract_dir = project_dir / MODEL_ARCHIVE_DIRNAME

    if all((model_dir / item).exists() for item in MODEL_PARTS):
        print("[setup] Vosk model is already set up.")
        return True

    print("[setup] Downloading Vosk English model...")
    print("[setup] This may take a few minutes on first run...")

    try:
        print(f"[setup] Downloading from {MODEL_URL}")
        urllib.request.urlretrieve(MODEL_URL, temp_zip)
        print("[setup] Download complete. Extracting...")

        with zipfile.ZipFile(temp_zip, "r") as zip_ref:
            zip_ref.extractall(project_dir)

        for item in MODEL_PARTS:
            src = extract_dir / item
            dst = model_dir / item
            if src.exists():
                if dst.exists():
                    shutil.rmtree(dst)
                src.rename(dst)
                print(f"[setup] Extracted {item}/")

        if extract_dir.exists():
            shutil.rmtree(extract_dir)
        if temp_zip.exists():
            temp_zip.unlink()

        print("[setup] Vosk model setup complete.")
        print("[setup] Voice recognition is now enabled.")
        return True

    except Exception as exc:
        print(f"[setup] Failed to download model: {exc}")
        print("[setup] You can download manually from: https://alphacephei.com/vosk/models")
        return False


if __name__ == "__main__":
    download_vosk_model()
