import os
import random
import tempfile
import sys
import torch
import soundfile as sf
import numpy as np
from pathlib import Path
from utils import settings

class kokoro:
    def __init__(self):
        self.max_chars = 1000  # Maximum characters for a single TTS request
        self.sample_rate = 24000
        self.default_voice = "af_bella"
        self.pipeline = None
        self._initialize_kokoro()

    def _initialize_kokoro(self):
        """Initialize the Kokoro TTS model with error handling"""
        try:
            print("Initializing Kokoro TTS...")

            # Import the official Kokoro library
            from kokoro import KPipeline

            # Initialize the pipeline (will auto-download model if needed)
            print("Loading Kokoro model (this may download files on first run)...")
            self.pipeline = KPipeline('a')  # 'a' for American English

            print("✅ Kokoro TTS initialized successfully!")

        except ImportError as e:
            print(f"Error: kokoro library not installed: {e}")
            print("Please install it with: pip install kokoro")
            raise
        except Exception as e:
            print(f"Error initializing Kokoro TTS: {e}")
            import traceback
            traceback.print_exc()
            raise

    def _get_available_voices(self):
        """Get list of available voices"""
        # Kokoro voices (American English female/male, British English female/male)
        voices = [
            # American Female
            "af_bella", "af_sarah", "af_nicole", "af_sky",
            # American Male
            "am_michael", "am_adam", "am_eric",
            # British Female
            "bf_emma", "bf_isabella",
            # British Male
            "bm_george", "bm_lewis"
        ]
        return voices

    def run(self, text, filepath, random_voice=False):
        """Run the TTS on the given text and save to filepath"""
        try:
            if self.pipeline is None:
                raise ValueError("Kokoro TTS not initialized")

            # Always use the configured voice from config.toml
            voice = settings.config["settings"]["tts"].get("kokoro_voice", self.default_voice)
            available_voices = self._get_available_voices()

            if voice not in available_voices:
                print(f"Warning: Configured voice '{voice}' not available, using default '{self.default_voice}'")
                voice = self.default_voice

            # Get speed setting
            speed = settings.config["settings"]["tts"].get("kokoro_speed", 1.0)

            print(f"Generating speech with Kokoro TTS using voice '{voice}' at speed {speed}x")

            # Generate audio using Kokoro
            # The pipeline returns a generator that yields Result objects
            audio_generator = self.pipeline(text, voice=voice, speed=float(speed))

            # Collect all audio tensors from Result objects
            audio_tensors = []
            for result in audio_generator:
                # Extract the audio from the Result object
                audio = result.audio

                if audio is not None:
                    # Convert to torch.Tensor if not already
                    audio_tensor = audio if isinstance(audio, torch.Tensor) else torch.from_numpy(audio).float()

                    # Flatten to ensure 1D shape
                    audio_tensor = audio_tensor.flatten()

                    audio_tensors.append(audio_tensor)

            # Concatenate all audio tensors
            if len(audio_tensors) == 0:
                raise ValueError("No audio generated")

            # Use torch.cat for concatenation (handles different lengths better)
            final_audio = torch.cat(audio_tensors, dim=0)

            # Convert final torch tensor to numpy for saving
            audio = final_audio.cpu().numpy()

            # Save the audio file
            sf.write(filepath, audio, self.sample_rate)

            print(f"✅ Audio saved to {filepath}")
            return True

        except Exception as e:
            print(f"❌ Error generating speech with Kokoro TTS: {e}")
            import traceback
            traceback.print_exc()
            raise
