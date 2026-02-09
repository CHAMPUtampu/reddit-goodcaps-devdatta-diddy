# Reddit Video Maker with Kokoro TTS & Auto Captions

An automated Reddit video maker that creates engaging short-form videos (1080x1920) with:
- **Kokoro TTS** for natural-sounding voice synthesis
- **Automatic captions** using Vosk speech recognition
- **Clean screenshots** of Reddit posts and comments
- **Background video/audio** support

Perfect for creating Reddit story videos for YouTube Shorts, TikTok, and Instagram Reels.

## ✨ Features

- 🎙️ **Kokoro TTS Integration** - High-quality, natural-sounding text-to-speech
- 📝 **Auto Caption Generation** - Vosk-powered word-level timed captions
- 🎬 **Portrait Video Format** - 1080x1920 resolution optimized for shorts
- 📱 **Clean Screenshots** - Professional-looking Reddit post captures
- 🎵 **Background Media** - Customizable background video and audio
- ⚙️ **Flexible Configuration** - Easy TOML-based settings
- 🚀 **Fast Setup** - Streamlined installation process

## 📋 Requirements

- Python 3.10, 3.11, 3.12, or 3.13
- FFmpeg (with full codec support)
- macOS, Linux, or Windows

## 🚀 Quick Start

### 1. Clone the Repository

```bash
git clone https://github.com/CHAMPUtampu/reddit-goodcaps-devdatta-diddy.git
cd reddit-goodcaps-devdatta-diddy
```

### 2. Install Dependencies

```bash
# Install FFmpeg with full codec support (macOS)
brew uninstall ffmpeg
brew install ffmpeg-full

# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install Python packages
pip install -r requirements.txt

# Install Kokoro TTS
pip install kokoro
```

### 3. Download Vosk Model

```bash
# Download the English speech recognition model
wget https://alphacephei.com/vosk/models/vosk-model-en-us-0.22.zip
unzip vosk-model-en-us-0.22.zip
rm vosk-model-en-us-0.22.zip
```

### 4. Configure Reddit API

1. Go to https://www.reddit.com/prefs/apps
2. Click "Create App" or "Create Another App"
3. Fill in the form:
   - **name**: Your app name
   - **App type**: Select "script"
   - **redirect uri**: http://localhost:8080
4. Copy the `client_id` (under the app name) and `client_secret`

### 5. Set Up Configuration

```bash
cp config.toml.example config.toml
```

Edit `config.toml` and add your Reddit credentials:

```toml
[reddit.creds]
client_id = "YOUR_REDDIT_CLIENT_ID"
client_secret = "YOUR_REDDIT_CLIENT_SECRET"
username = "YOUR_REDDIT_USERNAME"
password = "YOUR_REDDIT_PASSWORD"

[reddit.thread]
subreddit = "AskReddit"  # Change to your preferred subreddit
min_comments = 20        # Minimum comments to generate
```

### 6. Add Background Media

Place your background files in:
- Video: `assets/backgrounds/video/steep.mp4`
- Audio: `assets/backgrounds/audio/lofi-local.mp3`

Or use the included sample files.

### 7. Run the Bot

```bash
source venv/bin/activate
./RUN_BOT.sh
```

Or run directly:

```bash
python main.py
```

## 📁 Project Structure

```
reddit-goodcaps-devdatta-diddy/
├── main.py                 # Main bot orchestration
├── captionGen.py          # Caption generation with Vosk
├── config.toml.example    # Configuration template
├── requirements.txt       # Python dependencies
├── RUN_BOT.sh            # Quick start script
├── assets/
│   └── backgrounds/      # Background media files
├── fonts/                # Font files for captions
├── TTS/                  # Kokoro TTS integration
│   └── kokoro.py        # TTS engine wrapper
├── video_creation/       # Video rendering pipeline
│   ├── final_video.py   # Video composition
│   ├── background.py    # Background media handling
│   └── voices.py        # TTS generation
├── reddit/              # Reddit API integration
├── utils/               # Utility functions
└── results/             # Generated videos (gitignored)
```

## ⚙️ Configuration

### Video Settings

```toml
[settings]
resolution_w = 1080      # Video width
resolution_h = 1920      # Video height (portrait)
times_to_run = 1         # Number of videos to generate
```

### TTS Settings

```toml
[settings.tts]
voice_choice = "Kokoro"
kokoro_voice = "am_michael"  # Available: am_michael, af_sarah, etc.
kokoro_speed = 1.0           # Speech speed multiplier
silence_duration = 0.3       # Pause between comments (seconds)
```

### Reddit Settings

```toml
[reddit.thread]
subreddit = "AskReddit"
min_comments = 20
max_comment_length = 500
min_comment_length = 10
```

## 🎨 Customization

### Changing TTS Voice

Available Kokoro voices:
- `am_michael` - American Male
- `af_sarah` - American Female
- `bf_emma` - British Female
- `bm_lewis` - British Male

Edit `config.toml`:
```toml
kokoro_voice = "af_sarah"
```

### Caption Styling

Edit `captionGen.py` to customize:
- Font size (default: 60px)
- Font family (default: Rubik-Black)
- Caption position (default: 75% from top)
- Background opacity

## 🔧 Troubleshooting

### FFmpeg Errors

If you see "No such filter: 'drawtext'":
```bash
brew uninstall ffmpeg
brew install ffmpeg-full
```

### Vosk Model Not Found

Download the model:
```bash
wget https://alphacephei.com/vosk/models/vosk-model-en-us-0.22.zip
unzip vosk-model-en-us-0.22.zip
```

### Caption Generation Fails

Ensure you're using the virtual environment Python:
```bash
source venv/bin/activate
python main.py
```

### Reddit API Errors

- Verify your credentials in `config.toml`
- Check if you have 2FA enabled (set `2fa = true`)
- Ensure your Reddit account has sufficient karma

## 📝 Usage Examples

### Generate from specific post:
```toml
[reddit.thread]
post_id = "abc123"  # Reddit post ID
```

### Generate multiple videos:
```toml
[settings]
times_to_run = 5
```

### Use random posts:
```toml
[reddit.thread]
random = true
```

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

## 📄 License

This project is licensed under the MIT License - see the LICENSE file for details.

## 🙏 Acknowledgments

- [Kokoro TTS](https://huggingface.co/hexgrad/Kokoro-82M) - High-quality text-to-speech
- [Vosk](https://alphacephei.com/vosk/) - Speech recognition for captions
- [PRAW](https://praw.readthedocs.io/) - Python Reddit API Wrapper
- Original Reddit Video Maker Bot community

## 📧 Support

For issues, questions, or suggestions:
- Open an issue on GitHub
- Check existing issues for solutions

## 🎥 Sample Output

Generated videos include:
- 1080x1920 portrait format
- Kokoro TTS narration
- Word-level timed captions
- Background video/audio
- Clean Reddit screenshots

Perfect for YouTube Shorts, TikTok, and Instagram Reels!

---

**Note**: This bot is for educational purposes. Always respect Reddit's Terms of Service and API usage guidelines.
