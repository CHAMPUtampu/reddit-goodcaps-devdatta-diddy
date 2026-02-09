#!/bin/bash

echo "Installing Reddit Video Maker with Kokoro TTS & Auto Captions"
echo "=============================================================="

# Check Python version
python_version=$(python3 --version 2>&1 | awk '{print $2}' | cut -d. -f1,2)
echo "Python version: $python_version"

if [[ "$python_version" != "3.10" && "$python_version" != "3.11" && "$python_version" != "3.12" && "$python_version" != "3.13" ]]; then
    echo "Error: Python 3.10-3.13 required. Current version: $python_version"
    exit 1
fi

# Install FFmpeg
echo ""
echo "Installing FFmpeg..."
if [[ "$OSTYPE" == "darwin"* ]]; then
    # macOS
    if ! command -v brew &> /dev/null; then
        echo "Homebrew not found. Please install from https://brew.sh"
        exit 1
    fi
    brew uninstall ffmpeg 2>/dev/null || true
    brew install ffmpeg-full
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    # Linux
    sudo apt-get update
    sudo apt-get install -y ffmpeg
else
    echo "Please install FFmpeg manually for your operating system"
fi

# Create virtual environment
echo ""
echo "Creating virtual environment..."
python3 -m venv venv
source venv/bin/activate

# Install Python packages
echo ""
echo "Installing Python packages..."
pip install --upgrade pip
pip install -r requirements.txt
pip install kokoro

# Download Vosk model
echo ""
echo "Downloading Vosk speech recognition model..."
if [ ! -d "vosk-model-en-us-0.22" ]; then
    wget https://alphacephei.com/vosk/models/vosk-model-en-us-0.22.zip
    unzip vosk-model-en-us-0.22.zip
    rm vosk-model-en-us-0.22.zip
    echo "Vosk model downloaded successfully"
else
    echo "Vosk model already exists"
fi

# Create directories
echo ""
echo "Creating directories..."
mkdir -p assets/backgrounds/video
mkdir -p assets/backgrounds/audio
mkdir -p assets/temp
mkdir -p results
mkdir -p logs

# Copy config template
if [ ! -f "config.toml" ]; then
    echo ""
    echo "Creating config.toml from template..."
    cp config.toml.example config.toml
    echo ""
    echo "⚠️  IMPORTANT: Edit config.toml and add your Reddit API credentials"
    echo "    Visit https://www.reddit.com/prefs/apps to create an app"
fi

echo ""
echo "=============================================================="
echo "Installation complete!"
echo ""
echo "Next steps:"
echo "1. Edit config.toml with your Reddit API credentials"
echo "2. Add background media to assets/backgrounds/"
echo "3. Run: ./RUN_BOT.sh"
echo ""
echo "For help, see README.md"
