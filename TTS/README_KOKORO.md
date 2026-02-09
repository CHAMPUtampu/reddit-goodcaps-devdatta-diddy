# Kokoro TTS Integration

This directory contains the Kokoro TTS integration for the RedditVideoMakerBot.

## Overview

Kokoro TTS is a high-quality text-to-speech system that provides natural-sounding voices. This integration allows you to use Kokoro TTS to generate audio for your Reddit videos.

## Setup

1. The integration should work out of the box - the first time you use it, it will automatically download the required models and voice files.

2. Configure Kokoro TTS in your `config.toml` file:
   ```toml
   [settings.tts]
   voice_choice = "Kokoro"
   random_voice = true  # Set to false to use a specific voice
   kokoro_voice = "af_bella"  # Voice to use if random_voice is false
   kokoro_speed = 1.0  # Speech speed (0.5-2.0)
   ```

## Available Voices

Kokoro TTS comes with over 50 voices covering multiple languages and accents. Here are some of the available voices:

### American Female Voices
- af_bella, af_heart, af_alloy, af_aoede, af_jessica, af_kore, af_nicole, af_nova, af_river, af_sarah, af_sky

### American Male Voices
- am_adam, am_echo, am_eric, am_fenrir, am_liam, am_michael, am_onyx, am_puck, am_santa

### British Female Voices
- bf_alice, bf_emma, bf_isabella, bf_lily

### British Male Voices
- bm_daniel, bm_fable, bm_george, bm_lewis

### Other Languages
- Japanese: jf_alpha, jf_gongitsune, jf_nezumi, jf_tebukuro, jm_kumo
- Mandarin Chinese: zf_xiaobei, zf_xiaoni, zf_xiaoxiao, zf_xiaoyi, zm_yunjian, zm_yunxi, zm_yunxia, zm_yunyang
- Spanish: ef_dora, em_alex, em_santa
- French: ff_siwis
- Hindi: hf_alpha, hf_beta, hm_omega, hm_psi
- Italian: if_sara, im_nicola
- Brazilian Portuguese: pf_dora, pm_alex, pm_santa

## Troubleshooting

If you encounter issues with Kokoro TTS:

1. Make sure you have the required Python packages installed:
   ```
   pip install torch soundfile huggingface_hub
   ```

2. Check if voice files are correctly downloaded:
   ```
   ls -la Kokoro-TTS-Local-master/voices/
   ```

3. Try running the Kokoro CLI directly to test:
   ```
   python Kokoro-TTS-Local-master/kokoro_cli.py --text "This is a test." --voice af_bella --output test.wav
   ``` 