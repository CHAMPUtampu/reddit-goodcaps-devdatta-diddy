#!/usr/bin/env python
import math
import sys
import os
from os import name
from pathlib import Path
from subprocess import Popen
from typing import NoReturn

from prawcore import ResponseException

from reddit.subreddit import get_subreddit_threads
from utils import settings
from utils.cleanup import cleanup
from utils.console import print_markdown, print_step, print_substep
from utils.ffmpeg_install import ffmpeg_install
from utils.id import id
from utils.version import checkversion
from video_creation.background import (
    chop_background,
    download_background_audio,
    download_background_video,
    get_background_config,
)
from video_creation.final_video import make_final_video
from video_creation.screenshot_downloader import get_screenshots_of_reddit_posts
from video_creation.voices import save_text_to_mp3
from utils.better_screenshots import capture_clean_screenshots

__VERSION__ = "3.3.0"

print(
    """
██████╗ ███████╗██████╗ ██████╗ ██╗████████╗    ██╗   ██╗██╗██████╗ ███████╗ ██████╗     ███╗   ███╗ █████╗ ██╗  ██╗███████╗██████╗
██╔══██╗██╔════╝██╔══██╗██╔══██╗██║╚══██╔══╝    ██║   ██║██║██╔══██╗██╔════╝██╔═══██╗    ████╗ ████║██╔══██╗██║ ██╔╝██╔════╝██╔══██╗
██████╔╝█████╗  ██║  ██║██║  ██║██║   ██║       ██║   ██║██║██║  ██║█████╗  ██║   ██║    ██╔████╔██║███████║█████╔╝ █████╗  ██████╔╝
██╔══██╗██╔══╝  ██║  ██║██║  ██║██║   ██║       ╚██╗ ██╔╝██║██║  ██║██╔══╝  ██║   ██║    ██║╚██╔╝██║██╔══██║██╔═██╗ ██╔══╝  ██╔══██╗
██║  ██║███████╗██████╔╝██████╔╝██║   ██║        ╚████╔╝ ██║██████╔╝███████╗╚██████╔╝    ██║ ╚═╝ ██║██║  ██║██║  ██╗███████╗██║  ██║
╚═╝  ╚═╝╚══════╝╚═════╝ ╚═════╝ ╚═╝   ╚═╝         ╚═══╝  ╚═╝╚═════╝ ╚══════╝ ╚═════╝     ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝
"""
)
print_markdown(
    "### Thanks for using this tool! Feel free to contribute to this project on GitHub! If you have any questions, feel free to join my Discord server or submit a GitHub issue. You can find solutions to many common problems in the documentation: https://reddit-video-maker-bot.netlify.app/"
)
checkversion(__VERSION__)


def use_local_background_video(reddit_id): 
    """Uses a locally saved video instead of downloading from YouTube.""" 
    print_step("Using locally saved background video...") 
    
    # Create necessary directories 
    Path(f"assets/temp/{reddit_id}").mkdir(parents=True, exist_ok=True) 
    Path("assets/backgrounds/video/").mkdir(parents=True, exist_ok=True) 
    
    # Path to the local video 
    local_video_path = "assets/backgrounds/video/steep.mp4" 
    
    # Check if the local video exists 
    if not os.path.exists(local_video_path): 
        print_substep(f"Local video not found at {local_video_path}. Please make sure the file exists.", style="bold red") 
        sys.exit(1) 
    
    print_substep(f"Using local video: {local_video_path}", style="bold green") 
    
    # Create a symbolic link or copy the file to the expected location 
    # This ensures the rest of the code can find the background video 
    import shutil 
    shutil.copy(local_video_path, f"assets/temp/{reddit_id}/background.mp4") 
    
    print_substep("Local background video set up successfully!", style="bold green") 

def use_local_background_audio(reddit_id): 
    """Uses a locally saved audio file instead of downloading from YouTube.""" 
    print_step("Using locally saved background audio...") 
    
    # Create necessary directories 
    Path(f"assets/temp/{reddit_id}").mkdir(parents=True, exist_ok=True) 
    Path("assets/backgrounds/audio/").mkdir(parents=True, exist_ok=True) 
    
    # Path to the local audio 
    local_audio_path = "assets/backgrounds/audio/lofi-local.mp3" 
    
    # Check if the local audio exists 
    if not os.path.exists(local_audio_path): 
        print_substep(f"Local audio not found at {local_audio_path}. Please make sure the file exists.", style="bold red") 
        sys.exit(1) 
    
    print_substep(f"Using local audio: {local_audio_path}", style="bold green") 
    
    # Copy the file to the expected location 
    import shutil 
    shutil.copy(local_audio_path, f"assets/temp/{reddit_id}/background.mp3") 
    
    print_substep("Local background audio set up successfully!", style="bold green") 


def main(POST_ID=None) -> None:
    global redditid, reddit_object
    reddit_object = get_subreddit_threads(POST_ID)
    redditid = id(reddit_object)
    
    # Get the minimum comments value from config
    min_comments = int(settings.config["reddit"]["thread"]["min_comments"])
    print_substep(f"Target minimum comments: {min_comments}")
    
    # Get actual number of comments in the post
    actual_comments = len(reddit_object["comments"])
    print_substep(f"Post has {actual_comments} comments")
    
    # Get the TTS audio for title and comments
    length, number_of_comments = save_text_to_mp3(reddit_object)
    length = math.ceil(length)
    
    # Make sure we have enough comments
    print_substep(f"Generated audio for {number_of_comments} comments with total length of {length} seconds")
    
    # Calculate appropriate video length
    # - If audio is already 180+ seconds, use that length
    # - If audio is shorter, extend to at least 180 seconds (3 minutes)
    # - Cap at 300 seconds (5 minutes) unless content is longer
    min_length = 180  # 3 minutes minimum
    max_length = 300  # 5 minutes maximum
    
    if length < min_length:
        print_substep(f"Audio length ({length}s) is less than minimum ({min_length}s), will extend background")
        target_length = min_length
    elif length > max_length and number_of_comments <= min_comments:
        # If we have fewer comments than desired but they're long, use the actual length
        print_substep(f"Using actual audio length of {length}s despite having fewer comments")
        target_length = length
    else:
        # Use either the actual length or cap at max_length
        target_length = min(length, max_length)
        
    print_substep(f"Final video will be approximately {target_length} seconds long (targeting 3-5 minute videos)")
    
    # Set the number of screenshots to capture - use actual comment count
    screenshot_num = number_of_comments
    
    # Use improved screenshot function to capture screenshots
    try:
        print_step(f"Using improved screenshot functionality to capture {screenshot_num} comments...")
        capture_clean_screenshots(reddit_object, screenshot_num=screenshot_num)
    except Exception as e:
        print_substep(f"Error with improved screenshots: {e}", style="bold red")
        # Fall back to original screenshot method if there's an error
        print_substep("Falling back to original screenshot method...", style="yellow")
        get_screenshots_of_reddit_posts(reddit_object, screenshot_num)
    
    bg_config = {
        "video": get_background_config("video"),
        "audio": get_background_config("audio"),
    }
    
    # Use local background video instead of downloading
    use_local_background_video(redditid)
    
    # Use local background audio instead of downloading
    if settings.config["settings"]["background"]["background_audio_volume"] != 0:
        use_local_background_audio(redditid)
    
    # Chop the background to match the TTS duration
    chop_background(bg_config, target_length, reddit_object)
    
    # Make sure we're passing the correct number of comments to make_final_video
    print_step(f"Creating final video with {number_of_comments} comments and {target_length} seconds duration")
    make_final_video(number_of_comments, target_length, reddit_object, bg_config)
    
    # Automatically run captionGen.py on the generated video
    print_step("Adding captions to the video...")
    
    # Get the path to the generated video file - Fix the path construction to avoid KeyError
    try:
        # Get directory for outputs (example: "results/Boruto")
        output_dir = None
        for root, dirs, files in os.walk("results"):
            if len(dirs) > 0:
                # Use the first directory found instead of hardcoding an index
                output_dir = os.path.join("results", dirs[2])
                break
            
        # Find the most recently created MP4 file in the output directory
        if output_dir:
            mp4_files = [f for f in os.listdir(output_dir) if f.endswith('.mp4') and not f.endswith('_out.mp4')]
            if mp4_files:
                # Sort by creation time (newest first)
                mp4_files.sort(key=lambda x: os.path.getmtime(os.path.join(output_dir, x)), reverse=True)
                output_path = os.path.join(output_dir, mp4_files[0])
                
                # Get the absolute path to the font file
                font_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts/Roboto-Black.ttf")
                
                # Check if the font exists, otherwise use Rubik-Black.ttf
                if not os.path.exists(font_path):
                    font_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts/Rubik-Black.ttf")
                    if not os.path.exists(font_path):
                        font_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Rubik-Black.ttf")
                
                # Command to run captionGen.py
                import subprocess

                # Use venv Python instead of sys.executable to ensure dependencies are available
                venv_python = os.path.join(os.path.dirname(os.path.abspath(__file__)), "venv", "bin", "python3")
                python_cmd = venv_python if os.path.exists(venv_python) else sys.executable

                caption_cmd = [
                    python_cmd,
                    "captionGen.py",
                    os.path.abspath(output_path),
                    "--output_video", os.path.abspath(output_path.replace(".mp4", "_captioned.mp4")),
                    "--font",
                    font_path
                ]
                
                try:
                    print_substep(f"Running caption generator on {output_path}...")
                    result = subprocess.run(caption_cmd, check=True, capture_output=True, text=True)
                    if result.stdout:
                        print(result.stdout)
                    print_substep("Captions added successfully!", style="bold green")
                    # Delete the uncaptioned video, keep only the captioned version
                    try:
                        if os.path.exists(output_path):
                            os.remove(output_path)
                            print_substep(f"Removed uncaptioned video (keeping captioned version only)", style="bold green")
                    except Exception as del_err:
                        print_substep(f"Warning: Could not delete uncaptioned video: {del_err}", style="yellow")
                except subprocess.CalledProcessError as e:
                    print_substep(f"Error adding captions: {e}", style="bold red")
                    if e.stderr:
                        print(f"Error details: {e.stderr}")
                    print_substep("Continuing without captions...", style="yellow")
            else:
                print_substep("No MP4 files found in the output directory (or only previously processed files found)", style="bold red")
        else:
            print_substep("No output directory found", style="bold red")
    except Exception as e:
        print_substep(f"Error when trying to add captions: {e}", style="bold red")
        print_substep("Continuing without captions...", style="yellow")


def run_many(times) -> None:
    for x in range(1, times + 1):
        print_step(
            f'on the {x}{("th", "st", "nd", "rd", "th", "th", "th", "th", "th", "th")[x % 10]} iteration of {times}'
        )  # correct 1st 2nd 3rd 4th 5th....
        main()
        Popen("cls" if name == "nt" else "clear", shell=True).wait()


def shutdown() -> NoReturn:
    if "redditid" in globals():
        print_markdown("## Clearing temp files")
        cleanup(redditid)

    print("Exiting...")
    sys.exit()


if __name__ == "__main__":
    if sys.version_info.major != 3 or sys.version_info.minor not in [10, 11, 12, 13]:
        print(
            "Hey! Congratulations, you've made it so far (which is pretty rare with no Python 3.10). Unfortunately, this program only works on Python 3.10-3.13. Please install Python 3.10 or later and try again."
        )
        sys.exit()
    ffmpeg_install()
    directory = Path().absolute()
    config = settings.check_toml(
        f"{directory}/utils/.config.template.toml", f"{directory}/config.toml"
    )
    config is False and sys.exit()

    if (
        not settings.config["settings"]["tts"]["tiktok_sessionid"]
        or settings.config["settings"]["tts"]["tiktok_sessionid"] == ""
    ) and config["settings"]["tts"]["voice_choice"] == "tiktok":
        print_substep(
            "TikTok voice requires a sessionid! Check our documentation on how to obtain one.",
            "bold red",
        )
        sys.exit()
    try:
        if config["reddit"]["thread"]["post_id"]:
            for index, post_id in enumerate(config["reddit"]["thread"]["post_id"].split("+")):
                index += 1
                print_step(
                    f'on the {index}{("st" if index % 10 == 1 else ("nd" if index % 10 == 2 else ("rd" if index % 10 == 3 else "th")))} post of {len(config["reddit"]["thread"]["post_id"].split("+"))}'
                )
                main(post_id)
                Popen("cls" if name == "nt" else "clear", shell=True).wait()
        elif config["settings"]["times_to_run"]:
            run_many(config["settings"]["times_to_run"])
        else:
            main()
    except KeyboardInterrupt:
        shutdown()
    except ResponseException:
        print_markdown("## Invalid credentials")
        print_markdown("Please check your credentials in the config.toml file")
        shutdown()
    except Exception as err:
        config["settings"]["tts"]["tiktok_sessionid"] = "REDACTED"
        config["settings"]["tts"]["elevenlabs_api_key"] = "REDACTED"
        print_step(
            f"Sorry, something went wrong with this version! Try again, and feel free to report this issue at GitHub or the Discord community.\n"
            f"Version: {__VERSION__} \n"
            f"Error: {err} \n"
            f'Config: {config["settings"]}'
        )
        raise err
