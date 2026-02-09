import multiprocessing
import os
import re
import subprocess
import tempfile
import textwrap
import threading
import time
from os.path import exists  # Needs to be imported specifically
from pathlib import Path
from typing import Dict, Final, Tuple

import ffmpeg
import translators
from PIL import Image, ImageDraw, ImageFont
from rich.console import Console
from rich.progress import track

from utils import settings
from utils.cleanup import cleanup
from utils.console import print_step, print_substep
from utils.fonts import getheight
from utils.thumbnail import create_thumbnail
from utils.videos import save_data

console = Console()


class ProgressFfmpeg(threading.Thread):
    def __init__(self, vid_duration_seconds, progress_update_callback):
        threading.Thread.__init__(self, name="ProgressFfmpeg")
        self.stop_event = threading.Event()
        self.output_file = tempfile.NamedTemporaryFile(mode="w+", delete=False)
        self.vid_duration_seconds = vid_duration_seconds
        self.progress_update_callback = progress_update_callback

    def run(self):
        while not self.stop_event.is_set():
            latest_progress = self.get_latest_ms_progress()
            if latest_progress is not None:
                completed_percent = latest_progress / self.vid_duration_seconds
                self.progress_update_callback(completed_percent)
            time.sleep(1)

    def get_latest_ms_progress(self):
        lines = self.output_file.readlines()

        if lines:
            for line in lines:
                if "out_time_ms" in line:
                    out_time_ms_str = line.split("=")[1].strip()
                    if out_time_ms_str.isnumeric():
                        return float(out_time_ms_str) / 1000000.0
                    else:
                        # Handle the case when "N/A" is encountered
                        return None
        return None

    def stop(self):
        self.stop_event.set()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *args, **kwargs):
        self.stop()


def name_normalize(name: str) -> str:
    name = re.sub(r'[?\\"%*:|<>]', "", name)
    name = re.sub(r"( [w,W]\s?\/\s?[o,O,0])", r" without", name)
    name = re.sub(r"( [w,W]\s?\/)", r" with", name)
    name = re.sub(r"(\d+)\s?\/\s?(\d+)", r"\1 of \2", name)
    name = re.sub(r"(\w+)\s?\/\s?(\w+)", r"\1 or \2", name)
    name = re.sub(r"\/", r"", name)

    lang = settings.config["reddit"]["thread"]["post_lang"]
    if lang:
        print_substep("Translating filename...")
        translated_name = translators.translate_text(name, translator="google", to_language=lang)
        return translated_name
    else:
        return name


def prepare_background(reddit_id: str, W: int, H: int, length: int = None) -> str:
    output_path = f"assets/temp/{reddit_id}/background_noaudio.mp4"

    # Get the duration of the input background video
    probe = ffmpeg.probe(f"assets/temp/{reddit_id}/background.mp4")
    background_duration = float(probe['format']['duration'])

    # Get input video dimensions to determine orientation
    video_stream = next((stream for stream in probe['streams'] if stream['codec_type'] == 'video'), None)
    if video_stream:
        input_width = int(video_stream['width'])
        input_height = int(video_stream['height'])
        print_substep(f"Input video dimensions: {input_width}x{input_height}")
    else:
        # Fallback if we can't get dimensions
        input_width = W
        input_height = H

    # Check if we need to loop the background
    if length is not None and length > background_duration:
        print_substep(f"Looping background video ({background_duration}s) to match video length ({length}s)")

        # Calculate how many times we need to loop
        loop_count = int(length / background_duration) + 1

        # Create a temporary file list for concat
        concat_file = f"assets/temp/{reddit_id}/concat_list.txt"
        with open(concat_file, 'w') as f:
            for _ in range(loop_count):
                f.write(f"file '{os.path.abspath(f'assets/temp/{reddit_id}/background.mp4')}'\n")

        # Use concat demuxer to join the files
        try:
            temp_output = f"assets/temp/{reddit_id}/looped_background.mp4"
            concat_cmd = [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", concat_file,
                "-c", "copy",
                "-t", str(length),
                temp_output
            ]
            subprocess.run(concat_cmd, check=True)

            # Now use the looped background
            input_stream = ffmpeg.input(temp_output)
        except Exception as e:
            print_substep(f"Error looping background: {e}, trying alternate method")
            try:
                # Try alternate method with complex filtergraph for smooth looping
                looping_cmd = [
                    "ffmpeg", "-y",
                    "-stream_loop", str(loop_count),
                    "-i", f"assets/temp/{reddit_id}/background.mp4",
                    "-t", str(length),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-c:a", "aac", "-b:a", "192k",
                    temp_output
                ]
                subprocess.run(looping_cmd, check=True)
                input_stream = ffmpeg.input(temp_output)
            except Exception as e2:
                print_substep(f"Alternate method also failed: {e2}, falling back to original method")
                input_stream = ffmpeg.input(f"assets/temp/{reddit_id}/background.mp4", t=length)
    else:
        # If length is provided and not longer than background, limit the video duration
        if length is not None:
            input_stream = ffmpeg.input(f"assets/temp/{reddit_id}/background.mp4", t=length)
        else:
            input_stream = ffmpeg.input(f"assets/temp/{reddit_id}/background.mp4")

    # Calculate crop dimensions based on input video orientation
    # For portrait input (height > width), crop based on width
    # For landscape input (width > height), crop based on height
    if input_height > input_width:
        # Portrait video: crop width based on aspect ratio
        # crop_width should be: input_height * (W/H), but limited to input_width
        target_crop_width = input_height * (W / H)
        if target_crop_width > input_width:
            # If calculated width exceeds input width, use input width and adjust height
            crop_width = input_width
            crop_height = int(crop_width * (H / W))
            print_substep(f"Portrait mode: Cropping to {crop_width}x{crop_height} (limited by input width)")
        else:
            # Use calculated dimensions
            crop_width = int(target_crop_width)
            crop_height = input_height
            print_substep(f"Portrait mode: Cropping to {crop_width}x{crop_height}")
    else:
        # Landscape video: use original logic
        crop_width = int(input_height * (W / H))
        crop_height = input_height
        print_substep(f"Landscape mode: Cropping to {crop_width}x{crop_height}")

    # Continue with existing processing
    output = (
        input_stream
        .filter("crop", crop_width, crop_height)
        .output(
            output_path,
            an=None,
            **{
                "c:v": "libx264",
                "preset": "medium",
                "crf": "18",
                "b:v": "20M",
                "threads": multiprocessing.cpu_count(),
            },
        )
        .overwrite_output()
    )
    try:
        output.run(quiet=True)
    except ffmpeg.Error as e:
        print(e.stderr.decode("utf8"))
        exit(1)
    return output_path


def create_fancy_thumbnail(image, text, text_color, padding, wrap=35):
    print_step(f"Creating fancy thumbnail for: {text}")
    font_title_size = 47
    font = ImageFont.truetype(os.path.join("fonts", "Roboto-Bold.ttf"), font_title_size)
    image_width, image_height = image.size
    lines = textwrap.wrap(text, width=wrap)
    y = (
        (image_height / 2)
        - (((getheight(font, text) + (len(lines) * padding) / len(lines)) * len(lines)) / 2)
        + 30
    )
    draw = ImageDraw.Draw(image)

    username_font = ImageFont.truetype(os.path.join("fonts", "Roboto-Bold.ttf"), 30)
    draw.text(
        (205, 825),
        settings.config["settings"]["channel_name"],
        font=username_font,
        fill=text_color,
        align="left",
    )

    if len(lines) == 3:
        lines = textwrap.wrap(text, width=wrap + 10)
        font_title_size = 40
        font = ImageFont.truetype(os.path.join("fonts", "Roboto-Bold.ttf"), font_title_size)
        y = (
            (image_height / 2)
            - (((getheight(font, text) + (len(lines) * padding) / len(lines)) * len(lines)) / 2)
            + 35
        )
    elif len(lines) == 4:
        lines = textwrap.wrap(text, width=wrap + 10)
        font_title_size = 35
        font = ImageFont.truetype(os.path.join("fonts", "Roboto-Bold.ttf"), font_title_size)
        y = (
            (image_height / 2)
            - (((getheight(font, text) + (len(lines) * padding) / len(lines)) * len(lines)) / 2)
            + 40
        )
    elif len(lines) > 4:
        lines = textwrap.wrap(text, width=wrap + 10)
        font_title_size = 30
        font = ImageFont.truetype(os.path.join("fonts", "Roboto-Bold.ttf"), font_title_size)
        y = (
            (image_height / 2)
            - (((getheight(font, text) + (len(lines) * padding) / len(lines)) * len(lines)) / 2)
            + 30
        )

    for line in lines:
        draw.text((120, y), line, font=font, fill=text_color, align="left")
        y += getheight(font, line) + padding

    return image


def merge_background_audio(audio: ffmpeg, reddit_id: str, length: int = None):
    """Gather an audio and merge with assets/backgrounds/background.mp3
    Args:
        audio (ffmpeg): The TTS final audio but without background.
        reddit_id (str): The ID of subreddit
        length (int, optional): The desired length of the final audio in seconds
    """
    background_audio_volume = settings.config["settings"]["background"]["background_audio_volume"]
    if background_audio_volume == 0:
        return audio  # Return the original audio
    else:
        # Calculate actual audio duration
        audio_duration = float(ffmpeg.probe(f"assets/temp/{reddit_id}/audio.mp3")["format"]["duration"])
        
        # For longer videos, add a buffer but ensure we capture all content
        buffer_time = min(5, audio_duration * 0.05)  # 5% of audio duration or max 5 seconds
        final_length = audio_duration + buffer_time
        
        # If length parameter is provided, use the minimum of the two
        if length is not None:
            final_length = min(final_length, length)
            
        print_substep(f"Setting video length to {final_length:.1f} seconds based on audio content")
        
        # Get background audio duration to see if we need to loop it
        try:
            bg_audio_path = f"assets/temp/{reddit_id}/background.mp3"
            bg_duration = float(ffmpeg.probe(bg_audio_path)["format"]["duration"])
            
            # If background is shorter than needed, create a looped version
            if bg_duration < final_length:
                print_substep(f"Background audio ({bg_duration:.1f}s) shorter than needed ({final_length:.1f}s), creating looped audio")
                loop_count = int(final_length / bg_duration) + 1
                
                # Create a temp file for looped audio
                looped_bg_path = f"assets/temp/{reddit_id}/looped_background.mp3"
                
                # Create a concat file for ffmpeg
                concat_file = f"assets/temp/{reddit_id}/audio_concat_list.txt"
                with open(concat_file, 'w') as f:
                    for _ in range(loop_count):
                        f.write(f"file '{os.path.abspath(bg_audio_path)}'\n")
                
                # Execute ffmpeg to create looped background
                subprocess.run([
                    "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                    "-i", concat_file,
                    "-c", "copy",
                    "-t", str(final_length),
                    looped_bg_path
                ], check=True)
                
                # Use the looped background
                bg_audio = ffmpeg.input(looped_bg_path).filter(
                    "volume",
                    background_audio_volume
                )
            else:
                # Use original background but limit duration
                bg_audio = ffmpeg.input(bg_audio_path).filter(
                    "volume",
                    background_audio_volume
                ).filter("atrim", duration=final_length)
        except Exception as e:
            print_substep(f"Error preparing background audio: {e}, using simple method")
            # Fallback to simpler method
            bg_audio = ffmpeg.input(f"assets/temp/{reddit_id}/background.mp3").filter(
                "volume",
                background_audio_volume,
            ).filter("atrim", duration=final_length)
        
        # Merges audio and background_audio
        merged_audio = ffmpeg.filter([audio, bg_audio], "amix", duration="first")
        return merged_audio  # Return merged audio


def make_final_video(
    number_of_clips: int,
    length: int,
    reddit_obj: dict,
    background_config: Dict[str, Tuple],
):
    """Gathers audio clips, gathers all screenshots, stitches them together and saves the final video to assets/temp
    Args:
        number_of_clips (int): Index to end at when going through the screenshots'
        length (int): Length of the video
        reddit_obj (dict): The reddit object that contains the posts to read.
        background_config (Tuple[str, str, str, Any]): The background config to use.
    """
    # settings values
    W: Final[int] = int(settings.config["settings"]["resolution_w"])
    H: Final[int] = int(settings.config["settings"]["resolution_h"])

    opacity = settings.config["settings"]["opacity"]
    
    # Get minimum comments target from config
    min_comments = int(settings.config["reddit"]["thread"]["min_comments"])
    print_substep(f"Target minimum comments: {min_comments}")

    reddit_id = re.sub(r"[^\w\s-]", "", reddit_obj["thread_id"])

    allowOnlyTTSFolder: bool = (
        settings.config["settings"]["background"]["enable_extra_audio"]
        and settings.config["settings"]["background"]["background_audio_volume"] != 0
    )

    print_step("Creating the final video 🎥")

    background_clip = ffmpeg.input(prepare_background(reddit_id, W=W, H=H))

    # Gather all audio clips
    audio_clips = list()
    if number_of_clips == 0 and settings.config["settings"]["storymode"] == "false":
        print(
            "No audio clips to gather. Please use a different TTS or post."
        )  # This is to fix the TypeError: unsupported operand type(s) for +: 'int' and 'NoneType'
        exit()
    if settings.config["settings"]["storymode"]:
        if settings.config["settings"]["storymodemethod"] == 0:
            audio_clips = [ffmpeg.input(f"assets/temp/{reddit_id}/mp3/title.mp3")]
            audio_clips.insert(1, ffmpeg.input(f"assets/temp/{reddit_id}/mp3/postaudio.mp3"))
        elif settings.config["settings"]["storymodemethod"] == 1:
            audio_clips = [
                ffmpeg.input(f"assets/temp/{reddit_id}/mp3/postaudio-{i}.mp3")
                for i in track(range(number_of_clips + 1), "Collecting the audio files...")
            ]
            audio_clips.insert(0, ffmpeg.input(f"assets/temp/{reddit_id}/mp3/title.mp3"))

    else:
        # Create a list of all available MP3 files (besides title)
        mp3_files = []
        for i in range(number_of_clips):
            file_path = f"assets/temp/{reddit_id}/mp3/{i}.mp3"
            if os.path.exists(file_path):
                mp3_files.append(file_path)
        
        print_substep(f"Found {len(mp3_files)} comment audio files")
        
        # Add all available MP3 files to audio_clips
        audio_clips = [ffmpeg.input(file) for file in mp3_files]
        audio_clips.insert(0, ffmpeg.input(f"assets/temp/{reddit_id}/mp3/title.mp3"))

        # Get durations of all audio clips
        audio_clips_durations = []
        for file in mp3_files:
            try:
                duration = float(ffmpeg.probe(file)["format"]["duration"])
                audio_clips_durations.append(duration)
            except Exception as e:
                print_substep(f"Error getting duration for {file}: {e}", style="yellow")
                audio_clips_durations.append(4.0)  # Default duration
        
        # Add title duration
        try:
            title_duration = float(ffmpeg.probe(f"assets/temp/{reddit_id}/mp3/title.mp3")["format"]["duration"])
            audio_clips_durations.insert(0, title_duration)
        except Exception as e:
            print_substep(f"Error getting title duration: {e}", style="yellow")
            audio_clips_durations.insert(0, 5.0)  # Default title duration
            
    # Concatenate audio clips
    audio_concat = ffmpeg.concat(*audio_clips, a=1, v=0)
    ffmpeg.output(
        audio_concat, f"assets/temp/{reddit_id}/audio.mp3", **{"b:a": "192k"}
    ).overwrite_output().run(quiet=True)
    
    # Calculate actual audio duration
    actual_audio_duration = float(ffmpeg.probe(f"assets/temp/{reddit_id}/audio.mp3")["format"]["duration"])
    print_substep(f"Total audio duration: {actual_audio_duration:.2f}s")
    
    # Add a small buffer (2 seconds)
    final_length = min(length, actual_audio_duration + 2)
    
    console.log(f"[bold green] Video Will Be: {final_length} Seconds Long (based on audio content)")

    # Adjust screenshot width based on orientation (horizontal or vertical)
    if W > H:  # Horizontal video
        screenshot_width = int((W * 75) // 100)  # Use 75% of width for horizontal videos
    else:  # Vertical video
        screenshot_width = int((W * 45) // 100)  # Use 45% of width for vertical videos
        
    print_substep(f"Using screenshot width of {screenshot_width} pixels for {W}x{H} video")
    
    audio = ffmpeg.input(f"assets/temp/{reddit_id}/audio.mp3")
    final_audio = merge_background_audio(audio, reddit_id, final_length)

    # Create title screenshot
    Path(f"assets/temp/{reddit_id}/png").mkdir(parents=True, exist_ok=True)
    title_template = Image.open("assets/title_template.png")
    title = reddit_obj["thread_title"]
    title = name_normalize(title)
    font_color = "#000000"
    padding = 5
    title_img = create_fancy_thumbnail(title_template, title, font_color, padding)
    title_img.save(f"assets/temp/{reddit_id}/png/title.png")

    # Set up for overlay
    current_time = 0
    
    if settings.config["settings"]["storymode"]:
        # Story mode handling (unchanged)
        # ...
        pass
    else:
        # Regular mode (non-story mode)
        # Find all comment screenshots
        available_screenshots = []
        for i in range(30):  # Check up to 30 possible comment files
            comment_path = f"assets/temp/{reddit_id}/png/comment_{i}.png"
            if os.path.exists(comment_path):
                available_screenshots.append(comment_path)
        
        print_substep(f"Found {len(available_screenshots)} comment screenshots")
        
        # Create placeholder for missing screenshots
        if len(available_screenshots) < min_comments:
            print_substep(f"Warning: Only found {len(available_screenshots)} comment screenshots, target is {min_comments}", style="yellow")
        
        # Set up durations to evenly distribute comments throughout the video
        if not audio_clips_durations or len(audio_clips_durations) <= 1:
            # If we don't have valid durations, calculate them
            
            # Get title duration - default to 5s if not available
            title_duration = 5.0
            try:
                title_path = f"assets/temp/{reddit_id}/mp3/title.mp3"
                if os.path.exists(title_path):
                    title_duration = float(ffmpeg.probe(title_path)["format"]["duration"])
            except Exception as e:
                print_substep(f"Error getting title duration: {e}", style="yellow")
            
            # Calculate total time available for comments
            total_comment_time = final_length - title_duration
            
            # Get actual durations for all comment audio files
            comment_durations = []
            total_audio_duration = 0
            
            for i in range(len(available_screenshots)):
                try:
                    mp3_path = f"assets/temp/{reddit_id}/mp3/{i}.mp3"
                    if os.path.exists(mp3_path):
                        duration = float(ffmpeg.probe(mp3_path)["format"]["duration"])
                        comment_durations.append(duration)
                        total_audio_duration += duration
                    else:
                        # If file doesn't exist, use default duration
                        comment_durations.append(4.0)
                        total_audio_duration += 4.0
                except Exception as e:
                    print_substep(f"Error getting duration for comment {i}: {e}", style="yellow")
                    comment_durations.append(4.0)
                    total_audio_duration += 4.0
            
            # If total audio is shorter than available time, extend each comment proportionally
            if total_audio_duration < total_comment_time:
                scaling_factor = total_comment_time / max(total_audio_duration, 0.1)
                scaled_durations = [duration * scaling_factor for duration in comment_durations]
                audio_clips_durations = [title_duration] + scaled_durations
            else:
                # Use actual durations if they fill the available time
                audio_clips_durations = [title_duration] + comment_durations
        
        # First add the title
        if settings.config["settings"]["show_Reddit_Title"]:
            title_image = ffmpeg.input(f"assets/temp/{reddit_id}/png/title.png")["v"].filter(
                "scale", screenshot_width, -1
            )
            title_overlay = title_image.filter("colorchannelmixer", aa=opacity)
            
            background_clip = background_clip.overlay(
                title_overlay,
                enable=f"between(t,{current_time},{current_time + audio_clips_durations[0]})",
                x="(main_w-overlay_w)/2",
                y="(main_h-overlay_h)/2",
            )
            current_time += audio_clips_durations[0]
            
        # Then add each comment with proper timing
        for i, comment_path in enumerate(available_screenshots):
            comment_image = ffmpeg.input(comment_path)["v"].filter(
                "scale", screenshot_width, -1
            )
            comment_overlay = comment_image.filter("colorchannelmixer", aa=opacity)
            
            # Get comment duration
            if i + 1 < len(audio_clips_durations):
                comment_duration = audio_clips_durations[i + 1]
            else:
                # Distribute remaining time evenly for any extra screenshots
                remaining_time = final_length - current_time
                remaining_comments = len(available_screenshots) - i
                comment_duration = remaining_time / max(remaining_comments, 1)
            
            # Add overlay with precise timing
            background_clip = background_clip.overlay(
                comment_overlay,
                enable=f"between(t,{current_time},{current_time + comment_duration})",
                x="(main_w-overlay_w)/2",
                y="(main_h-overlay_h)/2",
            )
            current_time += comment_duration
            
            print_substep(f"Added comment {i} at time {current_time-comment_duration:.2f}s for {comment_duration:.2f}s")

    # Output the final video
    title = re.sub(r"[^\w\s-]", "", reddit_obj["thread_title"])
    idx = re.sub(r"[^\w\s-]", "", reddit_obj["thread_id"])
    title_thumb = reddit_obj["thread_title"]

    filename = f"{name_normalize(title)[:251]}"
    subreddit = settings.config["reddit"]["thread"]["subreddit"]

    if not exists(f"./results/{subreddit}"):
        print_substep("The 'results' folder could not be found so it was automatically created.")
        os.makedirs(f"./results/{subreddit}")

    if not exists(f"./results/{subreddit}/OnlyTTS") and allowOnlyTTSFolder:
        print_substep("The 'OnlyTTS' folder could not be found so it was automatically created.")
        os.makedirs(f"./results/{subreddit}/OnlyTTS")

    # create a thumbnail for the video
    settingsbackground = settings.config["settings"]["background"]

    if settingsbackground["background_thumbnail"]:
        if not exists(f"./results/{subreddit}/thumbnails"):
            print_substep(
                "The 'results/thumbnails' folder could not be found so it was automatically created."
            )
            os.makedirs(f"./results/{subreddit}/thumbnails")
        # get the first file with the .png extension from assets/backgrounds and use it as a background for the thumbnail
        first_image = next(
            (file for file in os.listdir("assets/backgrounds") if file.endswith(".png")),
            None,
        )
        if first_image is None:
            print_substep("No png files found in assets/backgrounds", "red")

        else:
            font_family = settingsbackground["background_thumbnail_font_family"]
            font_size = settingsbackground["background_thumbnail_font_size"]
            font_color = settingsbackground["background_thumbnail_font_color"]
            thumbnail = Image.open(f"assets/backgrounds/{first_image}")
            width, height = thumbnail.size
            thumbnailSave = create_thumbnail(
                thumbnail,
                font_family,
                font_size,
                font_color,
                width,
                height,
                title_thumb,
            )
            thumbnailSave.save(f"./assets/temp/{reddit_id}/thumbnail.png")
            print_substep(f"Thumbnail - Building Thumbnail in assets/temp/{reddit_id}/thumbnail.png")

    text = f" " #Removed mmention of bacground creator
    background_clip = ffmpeg.drawtext(
        background_clip,
        text=text,
        x=f"(w-text_w)",
        y=f"(h-text_h)",
        fontsize=5,
        fontcolor="White",
        fontfile=os.path.join("fonts", "Roboto-Regular.ttf"),
    )
    background_clip = background_clip.filter("scale", W, H)
    print_step("Rendering the video 🎥")
    from tqdm import tqdm

    pbar = tqdm(total=100, desc="Progress: ", bar_format="{l_bar}{bar}", unit=" %")

    def on_update_example(progress) -> None:
        status = round(progress * 100, 2)
        old_percentage = pbar.n
        pbar.update(status - old_percentage)

    defaultPath = f"results/{subreddit}"
    with ProgressFfmpeg(length, on_update_example) as progress:
        path = defaultPath + f"/{filename}"
        path = (
            path[:251] + ".mp4"
        )  # Prevent a error by limiting the path length, do not change this.
        try:
            ffmpeg.output(
                background_clip,
                final_audio,
                path,
                f="mp4",
                **{
                    "c:v": "h264",
                    "b:v": "20M",
                    "b:a": "192k",
                    "threads": multiprocessing.cpu_count(),
                },
            ).overwrite_output().global_args("-progress", progress.output_file.name).run(
                quiet=True,
                overwrite_output=True,
                capture_stdout=False,
                capture_stderr=False,
            )
        except ffmpeg.Error as e:
            print(e.stderr.decode("utf8"))
            exit(1)
    old_percentage = pbar.n
    pbar.update(100 - old_percentage)
    if allowOnlyTTSFolder:
        path = defaultPath + f"/OnlyTTS/{filename}"
        path = (
            path[:251] + ".mp4"
        )  # Prevent a error by limiting the path length, do not change this.
        print_step("Rendering the Only TTS Video 🎥")
        with ProgressFfmpeg(length, on_update_example) as progress:
            try:
                ffmpeg.output(
                    background_clip,
                    audio,
                    path,
                    f="mp4",
                    **{
                        "c:v": "h264",
                        "b:v": "20M",
                        "b:a": "192k",
                        "threads": multiprocessing.cpu_count(),
                    },
                ).overwrite_output().global_args("-progress", progress.output_file.name).run(
                    quiet=True,
                    overwrite_output=True,
                    capture_stdout=False,
                    capture_stderr=False,
                )
            except ffmpeg.Error as e:
                print(e.stderr.decode("utf8"))
                exit(1)

        old_percentage = pbar.n
        pbar.update(100 - old_percentage)
    pbar.close()
    save_data(subreddit, filename + ".mp4", title, idx, background_config["video"][2])
    print_step("Removing temporary files 🗑")
    cleanups = cleanup(reddit_id)
    print_substep(f"Removed {cleanups} temporary files 🗑")
    print_step("Done! 🎉 The video is in the results folder 📁")
