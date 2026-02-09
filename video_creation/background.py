import json
import random
import re
from pathlib import Path
from random import randrange
from typing import Any, Dict, Tuple
import math

import yt_dlp
from moviepy.editor import AudioFileClip, VideoFileClip
from moviepy.video.io.ffmpeg_tools import ffmpeg_extract_subclip

from utils import settings
from utils.console import print_step, print_substep


def load_background_options():
    background_options = {}
    # Load background videos
    with open("./utils/background_videos.json") as json_file:
        background_options["video"] = json.load(json_file)

    # Load background audios
    with open("./utils/background_audios.json") as json_file:
        background_options["audio"] = json.load(json_file)

    # Remove "__comment" from backgrounds
    del background_options["video"]["__comment"]
    del background_options["audio"]["__comment"]

    for name in list(background_options["video"].keys()):
        pos = background_options["video"][name][3]

        if pos != "center":
            background_options["video"][name][3] = lambda t: ("center", pos + t)

    return background_options


def get_start_and_end_times(video_length, background_length):
    """
    Gets a random start and end time for the background video.
    """
    try:
        # If video length is longer than background, loop the background
        if video_length >= background_length:
            print(f"Video length ({video_length}s) is longer than background ({background_length}s)")
            print("Using the full background and it will be looped during final rendering")
            return 0, background_length
        
        # Only calculate random times when background is longer than video
        random_time = random.randint(0, int(background_length) - int(video_length))
        return random_time, random_time + video_length
    except Exception as e:
        print(f"Error getting start and end times: {e}")
        # If we can't calculate random times, use the beginning of the background
        if video_length >= background_length:
            # For longer videos, loop the background
            return 0, background_length
        else:
            return 0, video_length


def get_background_config(mode: str):
    """Fetch the background/s configuration"""
    try:
        choice = str(settings.config["settings"]["background"][f"background_{mode}"]).casefold()
    except AttributeError:
        print_substep("No background selected. Picking random background'")
        choice = None

    # Handle default / not supported background using default option.
    # Default : pick random from supported background.
    if not choice or choice not in background_options[mode]:
        choice = random.choice(list(background_options[mode].keys()))

    return background_options[mode][choice]


def download_background_video(background_config: Tuple[str, str, str, Any]):
    """Downloads the background/s video from YouTube."""
    Path("./assets/backgrounds/video/").mkdir(parents=True, exist_ok=True)
    # note: make sure the file name doesn't include an - in it
    uri, filename, credit, _ = background_config
    if Path(f"assets/backgrounds/video/{credit}-{filename}").is_file():
        return
    print_step(
        "We need to download the backgrounds videos. they are fairly large but it's only done once. 😎"
    )
    print_substep("Downloading the backgrounds videos... please be patient 🙏 ")
    print_substep(f"Downloading {filename} from {uri}")
    ydl_opts = {
        "format": "bestvideo[height<=1080][ext=mp4]",
        "outtmpl": f"assets/backgrounds/video/{credit}-{filename}",
        "retries": 10,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download(uri)
    print_substep("Background video downloaded successfully! 🎉", style="bold green")


def download_background_audio(background_config: Tuple[str, str, str]):
    """Downloads the background/s audio from YouTube."""
    Path("./assets/backgrounds/audio/").mkdir(parents=True, exist_ok=True)
    # note: make sure the file name doesn't include an - in it
    uri, filename, credit = background_config
    if Path(f"assets/backgrounds/audio/{credit}-{filename}").is_file():
        return
    print_step(
        "We need to download the backgrounds audio. they are fairly large but it's only done once. 😎"
    )
    print_substep("Downloading the backgrounds audio... please be patient 🙏 ")
    print_substep(f"Downloading {filename} from {uri}")
    ydl_opts = {
        "outtmpl": f"./assets/backgrounds/audio/{credit}-{filename}",
        "format": "bestaudio/best",
        "extract_audio": True,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([uri])

    print_substep("Background audio downloaded successfully! 🎉", style="bold green")


def chop_background(background_config: Dict[str, Tuple], video_length: int, reddit_object: dict):
    """Generates the background audio and footage to be used in the video and writes it to assets/temp/background.mp3 and assets/temp/background.mp4

    Args:
        background_config (Dict[str,Tuple]]) : Current background configuration
        video_length (int): Length of the clip where the background footage is to be taken out of
    """
    id = re.sub(r"[^\w\s-]", "", reddit_object["thread_id"])
    
    # Create necessary directories
    Path(f"assets/temp/{id}").mkdir(parents=True, exist_ok=True)
    
    # Check if we're using local files (they will already be in the assets/temp/{id}/ directory)
    local_audio_file = f"assets/temp/{id}/background.mp3"
    local_video_file = f"assets/temp/{id}/background.mp4"
    
    # If audio volume is not 0, process the audio file
    if settings.config["settings"]["background"][f"background_audio_volume"] == 0:
        print_step("Volume was set to 0. Skipping background audio creation . . .")
    else:
        print_step("Processing background audio...")
        # Check if we're using a local audio file that's already copied to temp directory
        if Path(local_audio_file).exists():
            try:
                # Load the background audio
                background_audio = AudioFileClip(local_audio_file)
                
                # Handle case where video length is longer than background audio
                if video_length > background_audio.duration:
                    print_substep(f"Video length ({video_length}s) is longer than background audio ({background_audio.duration}s)")
                    print_substep("Creating extended audio by looping the background")
                    
                    # Calculate how many loops we need
                    loops_needed = math.ceil(video_length / background_audio.duration)
                    print_substep(f"Need to loop audio {loops_needed} times")
                    
                    # Use ffmpeg directly for more reliable audio looping
                    import subprocess
                    temp_audio_file = f"assets/temp/{id}/temp_background.mp3"
                    
                    # Create a file with repeated entries for concatenation
                    concat_file = f"assets/temp/{id}/concat.txt"
                    with open(concat_file, "w") as f:
                        for _ in range(loops_needed):
                            f.write(f"file '{os.path.abspath(local_audio_file)}'\n")
                    
                    # Use ffmpeg to concatenate the audio files with proper handling
                    subprocess.run([
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "concat", "-safe", "0",
                        "-i", concat_file,
                        "-c", "copy",
                        temp_audio_file
                    ], check=True)
                    
                    # Load the extended audio
                    extended_audio = AudioFileClip(temp_audio_file)
                    
                    # Trim to exact length needed
                    background_audio = extended_audio.subclip(0, video_length)
                    
                    # Write back to the original location
                    background_audio.write_audiofile(local_audio_file)
                    
                    # Clean up temporary files
                    os.remove(temp_audio_file)
                    os.remove(concat_file)
                else:
                    # Get a portion of the audio that matches our video length
                    start_time_audio, end_time_audio = get_start_and_end_times(
                        video_length, background_audio.duration
                    )
                    background_audio = background_audio.subclip(start_time_audio, end_time_audio)
                    # Write back to same location
                    background_audio.write_audiofile(local_audio_file)
            except Exception as e:
                print_substep(f"Error processing audio: {e}", style="bold red")
                # Try alternative method with direct ffmpeg commands
                print_substep("Trying alternative method for audio processing...")
                try:
                    import subprocess
                    # Get duration of the original audio
                    result = subprocess.run(
                        ["ffprobe", "-v", "error", "-show_entries", "format=duration", 
                         "-of", "default=noprint_wrappers=1:nokey=1", local_audio_file],
                        capture_output=True, text=True, check=True
                    )
                    audio_duration = float(result.stdout.strip())
                    
                    # Create a loop with direct ffmpeg command
                    if video_length > audio_duration:
                        loops = math.ceil(video_length / audio_duration)
                        temp_file = f"assets/temp/{id}/temp_audio.mp3"
                        
                        # Create complex filter for proper looping
                        filter_str = f"[0:a]aloop=loop={loops-1}:size={int(audio_duration*44100)}[out]"
                        
                        subprocess.run([
                            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                            "-i", local_audio_file, 
                            "-filter_complex", filter_str,
                            "-map", "[out]", 
                            "-t", str(video_length),
                            temp_file
                        ], check=True)
                        
                        # Replace original with looped version
                        os.replace(temp_file, local_audio_file)
                except Exception as e2:
                    print_substep(f"Alternative method failed: {e2}", style="bold red")
        else:
            # Fall back to original method if local file doesn't exist
            audio_choice = f"{background_config['audio'][2]}-{background_config['audio'][1]}"
            background_audio = AudioFileClip(f"assets/backgrounds/audio/{audio_choice}")
            start_time_audio, end_time_audio = get_start_and_end_times(
                video_length, background_audio.duration
            )
            background_audio = background_audio.subclip(start_time_audio, end_time_audio)
            background_audio.write_audiofile(local_audio_file)

    print_step("Processing background video...")
    # Check if we're using a local video file that's already copied to temp directory
    if Path(local_video_file).exists():
        background_video = VideoFileClip(local_video_file)
        
        # Handle case where video length is longer than background video
        if video_length > background_video.duration:
            print_substep(f"Video length ({video_length}s) is longer than background video ({background_video.duration}s)")
            print_substep("We'll handle this by looping during final video rendering")
            # Just use the full video - it will be looped in the final video creation
            start_time_video, end_time_video = 0, background_video.duration
        else:
            # Get only a portion of the video that matches our video length
            start_time_video, end_time_video = get_start_and_end_times(
                video_length, background_video.duration
            )
            
        # Extract to a temporary file then move back to original location
        temp_output = f"assets/temp/{id}/background_temp.mp4"
        try:
            # Extract portion of video
            with background_video.subclip(start_time_video, end_time_video) as clip:
                clip.write_videofile(temp_output)
            # Replace original with chopped version
            import os
            os.replace(temp_output, local_video_file)
        except (OSError, IOError):
            print_substep("Issue with video processing. Trying alternative method...")
            with VideoFileClip(local_video_file) as video:
                new = video.subclip(start_time_video, end_time_video)
                new.write_videofile(temp_output)
            os.replace(temp_output, local_video_file)
    else:
        # Fall back to original method if local file doesn't exist
        video_choice = f"{background_config['video'][2]}-{background_config['video'][1]}"
        background_video = VideoFileClip(f"assets/backgrounds/video/{video_choice}")
        start_time_video, end_time_video = get_start_and_end_times(
            video_length, background_video.duration
        )
        # Extract video subclip
        try:
            ffmpeg_extract_subclip(
                f"assets/backgrounds/video/{video_choice}",
                start_time_video,
                end_time_video,
                targetname=local_video_file,
            )
        except (OSError, IOError):  # ffmpeg issue see #348
            print_substep("FFMPEG issue. Trying again...")
            with VideoFileClip(f"assets/backgrounds/video/{video_choice}") as video:
                new = video.subclip(start_time_video, end_time_video)
                new.write_videofile(local_video_file)
                
    print_substep("Background video and audio processed successfully!", style="bold green")
    return background_config["video"][2]


# Create a tuple for downloads background (background_audio_options, background_video_options)
background_options = load_background_options()
