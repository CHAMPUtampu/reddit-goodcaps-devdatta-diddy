import multiprocessing
import os
import re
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
    
    # Check if we need to loop the background
    if length is not None and length > background_duration:
        print(f"Looping background video ({background_duration}s) to match video length ({length}s)")
        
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
            os.system(f"ffmpeg -f concat -safe 0 -i {concat_file} -c copy {temp_output} -y")
            
            # Now use the looped background
            input_stream = ffmpeg.input(temp_output, t=length)
        except Exception as e:
            print(f"Error looping background: {e}, falling back to original method")
            input_stream = ffmpeg.input(f"assets/temp/{reddit_id}/background.mp4", t=length)
    else:
        # If length is provided and not longer than background, limit the video duration
        if length is not None:
            input_stream = ffmpeg.input(f"assets/temp/{reddit_id}/background.mp4", t=length)
        else:
            input_stream = ffmpeg.input(f"assets/temp/{reddit_id}/background.mp4")
    
    # Continue with existing processing
    output = (
        input_stream
        .filter("crop", f"ih*({W}/{H})", "ih")
        .output(
            output_path,
            an=None,
            **{
                "c:v": "h264",
                "b:v": "20M",
                "b:a": "192k",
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
        
        # Add a small buffer (2 seconds) to ensure all content is included
        final_length = audio_duration + 2
        
        # If length parameter is provided, use the minimum of the two
        if length is not None:
            final_length = min(final_length, length)
            
        print_substep(f"Setting video length to {final_length} seconds based on audio content")
        
        # Limit background audio duration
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

    reddit_id = re.sub(r"[^\w\s-]", "", reddit_obj["thread_id"])

    allowOnlyTTSFolder: bool = (
        settings.config["settings"]["background"]["enable_extra_audio"]
        and settings.config["settings"]["background"]["background_audio_volume"] != 0
    )

    print_step("Creating the final video 🎥")

    background_clip = ffmpeg.input(prepare_background(reddit_id, W=W, H=H, length=length))

    # Gather all audio clips
    audio_clips = list()
    audio_clips_durations = []
    available_comments = 0
    
    # Verify the title audio exists
    title_audio_path = f"assets/temp/{reddit_id}/mp3/title.mp3"
    if not os.path.exists(title_audio_path):
        print_substep("Title audio file not found. This is unexpected, but we'll continue.", style="yellow")
        # Create a silent file as fallback
        create_silent_audio(title_audio_path, duration=1.0)
    
    # Check which comment audio files actually exist
    if number_of_clips > 0 and settings.config["settings"]["storymode"] == False:
        actual_comments = []
        for i in range(number_of_clips):
            comment_path = f"assets/temp/{reddit_id}/mp3/{i}.mp3"
            if os.path.exists(comment_path):
                actual_comments.append(i)
                available_comments += 1
        
        print_substep(f"Found {available_comments} comment audio files out of {number_of_clips}")
        
        # If we don't have any comments, add at least one silent comment
        if available_comments == 0 and number_of_clips > 0:
            dummy_path = f"assets/temp/{reddit_id}/mp3/0.mp3"
            create_silent_audio(dummy_path, duration=3.0)
            actual_comments.append(0)
            available_comments = 1
            print_substep("Created a silent comment audio as fallback")
        
        # Use only the available comments to build audio clips
        audio_clips = [ffmpeg.input(f"assets/temp/{reddit_id}/mp3/{i}.mp3") for i in actual_comments]
        audio_clips.insert(0, ffmpeg.input(title_audio_path))
        
        # Safely calculate durations
        try:
            # Get durations for available comment files
            audio_clips_durations = []
            for i in actual_comments:
                try:
                    duration = float(ffmpeg.probe(f"assets/temp/{reddit_id}/mp3/{i}.mp3")["format"]["duration"])
                    audio_clips_durations.append(duration)
                except Exception as e:
                    print_substep(f"Error getting duration for comment {i}: {e}", style="yellow")
                    # Add a default duration
                    audio_clips_durations.append(3.0)
            
            # Add title duration
            try:
                title_duration = float(ffmpeg.probe(title_audio_path)["format"]["duration"])
            except Exception:
                title_duration = 2.0  # Default title duration
                print_substep("Using default title duration", style="yellow")
                
            audio_clips_durations.insert(0, title_duration)
        except Exception as e:
            print_substep(f"Error calculating audio durations: {e}", style="red")
            # If we can't get proper durations, use default values
            audio_clips_durations = [2.0] + [3.0] * available_comments
            print_substep("Using default audio durations", style="yellow")
    elif settings.config["settings"]["storymode"]:
        # Story mode handling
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
        print(
            "No audio clips to gather. Please use a different TTS or post."
        )
        exit()
    
    # Create concatenated audio
    audio_concat = ffmpeg.concat(*audio_clips, a=1, v=0)
    ffmpeg.output(
        audio_concat, f"assets/temp/{reddit_id}/audio.mp3", **{"b:a": "192k"}
    ).overwrite_output().run(quiet=True)
    
    # Calculate actual audio duration
    try:
        actual_audio_duration = float(ffmpeg.probe(f"assets/temp/{reddit_id}/audio.mp3")["format"]["duration"])
    except Exception:
        print_substep("Could not determine audio duration. Using the specified length.", style="yellow")
        actual_audio_duration = length
    
    # Add a small buffer (2 seconds)
    final_length = min(length, actual_audio_duration + 2)
    
    console.log(f"[bold green] Video Will Be: {final_length} Seconds Long (based on audio content)")

    screenshot_width = int((W * 45) // 100)
    audio = ffmpeg.input(f"assets/temp/{reddit_id}/audio.mp3")
    final_audio = merge_background_audio(audio, reddit_id, final_length)

    image_clips = list()

    Path(f"assets/temp/{reddit_id}/png").mkdir(parents=True, exist_ok=True)

    # Credits to tim (beingbored)
    # get the title_template image and draw a text in the middle part of it with the title of the thread
    title_template = Image.open("assets/title_template.png")

    title = reddit_obj["thread_title"]

    title = name_normalize(title)

    font_color = "#000000"
    padding = 5

    # create_fancy_thumbnail(image, text, text_color, padding
    title_img = create_fancy_thumbnail(title_template, title, font_color, padding)

    title_img.save(f"assets/temp/{reddit_id}/png/title.png")

    if settings.config["settings"]["show_Reddit_Title"]:
        image_clips.insert(
            0,
            ffmpeg.input(f"assets/temp/{reddit_id}/png/title.png")["v"].filter(
                "scale", screenshot_width, -1
            ),
        )

    current_time = 0
    if settings.config["settings"]["storymode"]:
        # Story mode handling
        try:
            audio_clips_durations = [
                float(
                    ffmpeg.probe(f"assets/temp/{reddit_id}/mp3/postaudio-{i}.mp3")["format"]["duration"]
                )
                for i in range(number_of_clips)
            ]
            audio_clips_durations.insert(
                0,
                float(ffmpeg.probe(f"assets/temp/{reddit_id}/mp3/title.mp3")["format"]["duration"]),
            )
        except Exception as e:
            print_substep(f"Error with story mode audio durations: {e}", style="red")
            # Create default durations
            audio_clips_durations = [2.0] + [5.0] * number_of_clips
        
        # Create a transparent image for other clips
        transparent_image = Image.new('RGBA', (screenshot_width, screenshot_width), (0, 0, 0, 0))
        transparent_image.save(f"assets/temp/{reddit_id}/png/transparent.png")
    
        if settings.config["settings"]["storymodemethod"] == 0:
            # Create a new image clip for story content
            story_content_clip = ffmpeg.input(f"assets/temp/{reddit_id}/png/story_content.png").filter(
                "scale", screenshot_width, -1
            )
            image_clips.insert(1, story_content_clip)
            
            # Create a new image clip for title to prevent reusing filters
            title_clip = ffmpeg.input(f"assets/temp/{reddit_id}/png/title.png").filter(
                "scale", screenshot_width, -1
            )
            # Use title_clip directly instead of image_clips[0]
            background_clip = background_clip.overlay(
                title_clip,
                enable=f"between(t,{current_time},{current_time + audio_clips_durations[0]})",
                x="(main_w-overlay_w)/2",
                y="(main_h-overlay_h)/2",
            )
            current_time += audio_clips_durations[0]
        elif settings.config["settings"]["storymodemethod"] == 1:
            for i in track(range(0, number_of_clips + 1), "Collecting the image files..."):
                # Create a transparent image for other clips
                transparent_image = Image.new('RGBA', (screenshot_width, screenshot_width), (0, 0, 0, 0))
                transparent_image.save(f"assets/temp/{reddit_id}/png/trs{i}.png")

                # Create a NEW input for each image to prevent filter reuse
                image_clip = ffmpeg.input(f"assets/temp/{reddit_id}/png/trs{i}.png")["v"].filter(
                    "scale", screenshot_width, -1
                )
                image_clips.append(image_clip)
                
                background_clip = background_clip.overlay(
                    image_clip,  # Use image_clip directly instead of image_clips[i]
                    enable=f"between(t,{current_time},{current_time + audio_clips_durations[i]})",
                    x="(main_w-overlay_w)/2",
                    y="(main_h-overlay_h)/2",
                )
                current_time += audio_clips_durations[i]
    else:
        # Regular mode (non-story mode)
        if available_comments == 0:
            # If no comments are available, just show the title for the whole video
            image_overlay = image_clips[0].filter("colorchannelmixer", aa=opacity)
            background_clip = background_clip.overlay(
                image_overlay,
                enable=f"between(t,0,{final_length})",
                x="(main_w-overlay_w)/2",
                y="(main_h-overlay_h)/2",
            )
        else:
            # Process title and available comments
            for i, idx in enumerate([0] + actual_comments):
                # Use i for image_clips index, idx for file paths
                png_path = f"assets/temp/{reddit_id}/png/title.png" if idx == 0 else f"assets/temp/{reddit_id}/png/comment_{idx}.png"
                
                # Check if the screenshot exists
                if not os.path.exists(png_path):
                    print_substep(f"Screenshot not found: {png_path}, creating blank image", style="yellow")
                    # Create a blank image as fallback
                    blank_img = Image.new('RGBA', (screenshot_width, screenshot_width), (255, 255, 255, 128))
                    blank_img.save(png_path)
                
                # Create a NEW input for each image to prevent filter reuse
                image_clip = ffmpeg.input(png_path)["v"].filter("scale", screenshot_width, -1)
                image_clips.append(image_clip)
                
                # Apply opacity filter (create a NEW filter instance each time)
                image_overlay = image_clip.filter("colorchannelmixer", aa=opacity)
                
                background_clip = background_clip.overlay(
                    image_overlay,
                    enable=f"between(t,{current_time},{current_time + audio_clips_durations[i]})",
                    x="(main_w-overlay_w)/2",
                    y="(main_h-overlay_h)/2",
                )
                current_time += audio_clips_durations[i]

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

# Helper function for creating silent audio
def create_silent_audio(output_path, duration=1.0):
    """Create a silent audio file"""
    try:
        silence = AudioClip(
            make_frame=lambda t: np.sin(440 * 2 * np.pi * t),
            duration=duration,
            fps=44100,
        )
        silence = volumex(silence, 0)
        silence.write_audiofile(output_path, fps=44100, verbose=False, logger=None)
        return True
    except Exception as e:
        print(f"Error creating silent audio: {e}")
        return False
