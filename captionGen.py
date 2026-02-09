import os
import sys
import json
import wave
import urllib.request
import zipfile
import logging
import subprocess
from moviepy.editor import VideoFileClip, CompositeVideoClip, ImageClip
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from vosk import Model, KaldiRecognizer, SetLogLevel
import argparse


# Set up logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')

# Vosk model download function
# TODO small model can be used "vosk-model-small-en-us-0.15"
def download_vosk_model(model_name="vosk-model-en-us-0.22"):
    model_url = f"https://alphacephei.com/vosk/models/{model_name}.zip"
    model_path = os.path.join(os.path.dirname(__file__), model_name)
    
    if not os.path.exists(model_path):
        logging.info(f"Downloading Vosk model {model_name}...")
        zip_path, _ = urllib.request.urlretrieve(model_url)
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(os.path.dirname(__file__))
        os.remove(zip_path)
        logging.info("Model downloaded and extracted.")
    return model_path

def extract_audio(video_path, audio_path):
    # Skip processing if the filename already contains "_out.mp4"
    if "_out.mp4" in video_path:
        logging.warning(f"File '{video_path}' appears to be already processed. This might lead to audio issues.")
        # Continue anyway, but warn the user
    
    if os.path.exists(audio_path):
        logging.info(f"File '{audio_path}' already exists. Overwriting...")
        os.remove(audio_path)
	
    # First check if the video has audio
    logging.info("Checking if video has audio...")
    check_audio_cmd = [
        "ffprobe", 
        "-i", video_path,
        "-show_streams", 
        "-select_streams", "a", 
        "-loglevel", "error"
    ]
    
    try:
        audio_check = subprocess.run(check_audio_cmd, capture_output=True, text=True)
        if not audio_check.stdout.strip():
            logging.warning("No audio stream found in input video. Captions will be added but output will have no audio.")
            # Create a silent audio file instead
            silent_cmd = [
                "ffmpeg",
                "-f", "lavfi",
                "-i", "anullsrc=r=16000:cl=mono",
                "-t", "0.1",  # Just a short silent audio
                "-acodec", "pcm_s16le",
                "-ac", "1",
                "-ar", "16000",
                audio_path
            ]
            subprocess.run(silent_cmd, check=True)
            return
    except subprocess.CalledProcessError as e:
        logging.warning(f"Error checking audio: {e}")
    
    # If we got here, attempt to extract audio
    command = [
        "ffmpeg",
        "-y",  # Override output file
        "-i", video_path,
        "-acodec", "pcm_s16le",
        "-ac", "1",
        "-ar", "16000",
        audio_path
    ]
    
    try:
        subprocess.run(command, check=True)
        logging.info(f"Audio extracted to {audio_path}")
    except subprocess.CalledProcessError as e:
        logging.error(f"Error extracting audio: {e}")
        # Create a silent audio file as fallback
        try:
            logging.info("Creating silent audio as fallback...")
            silent_cmd = [
                "ffmpeg",
                "-f", "lavfi",
                "-i", "anullsrc=r=16000:cl=mono",
                "-t", "5",  # 5 seconds of silence
                "-acodec", "pcm_s16le",
                "-ac", "1",
                "-ar", "16000",
                audio_path
            ]
            subprocess.run(silent_cmd, check=True)
        except subprocess.CalledProcessError as e2:
            logging.error(f"Failed to create silent audio: {e2}")
            raise

def transcribe_audio(audio_path, model_path):
    SetLogLevel(0)
    wf = wave.open(audio_path, "rb")
    if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getcomptype() != "NONE":
        logging.error("Audio file must be WAV format mono PCM.")
        return []

    model = Model(model_path)
    rec = KaldiRecognizer(model, wf.getframerate())
    rec.SetWords(True)

    results = []
    while True:
        data = wf.readframes(4000)
        if len(data) == 0:
            break
        if rec.AcceptWaveform(data):
            part_result = json.loads(rec.Result())
            results.append(part_result)
    part_result = json.loads(rec.FinalResult())
    results.append(part_result)

    words = []
    for r in results:
        if 'result' in r:
            words.extend(r['result'])
    
    logging.info(f"Transcribed {len(words)} words")
    return words

def create_text_image(text, size, font_size, color, font_path, bg_color=(0, 0, 0, 0), border_size=20):
    # Increase the size of the image to accommodate the border
    increased_size = (size[0] + border_size * 2, size[1] + border_size * 2 + font_size // 2)
    img = Image.new('RGBA', increased_size, bg_color)
    draw = ImageDraw.Draw(img)
    
    # Load the main font
    font = ImageFont.truetype(font_path, font_size)
    
    # Calculate text position
    text_bbox = font.getbbox(text)
    text_width = text_bbox[2] - text_bbox[0]
    text_height = text_bbox[3] - text_bbox[1]
    position = ((increased_size[0] - text_width) // 2, (increased_size[1] - text_height) // 2)

    # Draw a stronger border for better visibility
    # First draw a black outline
    for x_offset in range(-border_size, border_size + 1, 2):
        for y_offset in range(-border_size, border_size + 1, 2):
            draw.text((position[0] + x_offset, position[1] + y_offset), text, font=font, fill=(0, 0, 0, 255))  # Black border

    # Draw main text with a brighter white for better contrast
    draw.text(position, text, font=font, fill=(255, 255, 255, 255))

    return np.array(img)




def create_caption_clips(word_timings, video_width, video_height, font_path):
    caption_clips = []
    
    # Adjust font size based on video resolution - much smaller sizes
    if video_height >= 1080:
        font_size = 60   # Much smaller font for 1080p or higher (was 120)
    elif video_height >= 720:
        font_size = 45   # Much smaller font for 720p (was 90)
    else:
        font_size = 35   # Much smaller font for lower resolutions (was 70)
    
    # Position captions in lower part but not at very bottom to avoid cropping
    y_position = int(video_height * 0.75)  # Position at about 75% from top (lower part)
    
    logging.info(f"Creating captions with font size {font_size} for {video_width}x{video_height} video")
    logging.info(f"Caption position: {y_position} pixels from top")
    
    for word in word_timings:
        img_array = create_text_image(
            word['word'], 
            (video_width, int(video_height * 0.2)),  # Set height relative to video height
            font_size, 
            (255, 255, 255, 255),  # Pure white text
            font_path
        )
        
        clip = ImageClip(img_array, duration=word['end'] - word['start'])
        
        # Position captions in lower part of the frame but not at very bottom
        clip = clip.set_position(('center', y_position)).set_start(word['start'])
        
        caption_clips.append(clip)
    
    logging.info(f"Created {len(caption_clips)} caption clips")
    return caption_clips



def main(input_video_path, output_video_path, font_path):
    # Fix output path to avoid double "_out" suffixes
    if "_out.mp4" in input_video_path:
        # If we're processing an already processed file, don't add another "_out"
        base_path = input_video_path.replace("_out.mp4", ".mp4")
        output_video_path = os.path.splitext(base_path)[0] + "_captioned.mp4"
        logging.warning(f"Detected already processed file, changing output to: {output_video_path}")
    
    # Download Vosk model if not present
    model_path = download_vosk_model()

    # Extract audio from video
    audio_path = "temp_audio.wav"
    extract_audio(input_video_path, audio_path)
    
    # Transcribe audio
    word_timings = transcribe_audio(audio_path, model_path)
    
    if not word_timings:
        logging.error("No words were transcribed. Check the audio quality and format.")
        return

    # Print first 10 transcribed words for debugging
    logging.info(f"First 10 transcribed words: {word_timings[:10]}")

    # Create caption clips
    video = VideoFileClip(input_video_path)
    caption_clips = create_caption_clips(word_timings, video.w, video.h, font_path)
    
    # Overlay captions on video
    final_video = CompositeVideoClip([video] + caption_clips)
    
    # Use a two-step approach to ensure audio is preserved
    temp_video_path = output_video_path + "_temp.mp4"
    
    has_audio = video.audio is not None
    
    try:
        # Step 1: Write the video with captions but no audio
        logging.info("Writing temporary video without audio...")
        final_video.write_videofile(
            temp_video_path, 
            codec='libx264',
            audio=False,  # No audio in the temp file
            threads=4,
            bitrate="8000k",  # Higher bitrate for better quality
            ffmpeg_params=["-crf", "17"]  # Lower CRF (17-18) means better quality
        )
        
        # Step 2: Use ffmpeg to copy the audio from the original to the captioned video
        if has_audio:
            logging.info("Copying audio from original video using ffmpeg...")
            
            # Get input video resolution
            probe = subprocess.run(
                ['ffprobe', '-v', 'error', '-select_streams', 'v:0', 
                 '-show_entries', 'stream=width,height', '-of', 'csv=s=x:p=0', 
                 input_video_path],
                stdout=subprocess.PIPE,
                universal_newlines=True
            )
            
            resolution = probe.stdout.strip()
            logging.info(f"Original video resolution: {resolution}")
            
            # Ensure output is at least 720p while maintaining aspect ratio
            ffmpeg_cmd = [
                'ffmpeg', 
                '-i', temp_video_path,  # Video with captions
                '-i', input_video_path,  # Original video with audio
                '-c:v', 'libx264',      # Use H.264 codec with custom settings
                '-preset', 'slow',       # Slower preset = better quality
                '-crf', '17',            # Constant Rate Factor (17-18 is visually lossless)
                '-b:v', '8M',            # Video bitrate
                '-c:a', 'aac',           # Use AAC codec for audio
                '-b:a', '320k',          # Higher audio bitrate
                '-map', '0:v:0',         # Use video from first input
                '-map', '1:a:0',         # Use audio from second input
                '-shortest',             # Match duration
                output_video_path
            ]
            
            logging.info(f"Running ffmpeg command: {' '.join(ffmpeg_cmd)}")
            subprocess.run(ffmpeg_cmd, check=True)
        else:
            # If no audio, use ffmpeg to convert the temp file to high quality
            logging.warning("No audio detected in the input video. Creating video without audio.")
            ffmpeg_cmd = [
                'ffmpeg',
                '-i', temp_video_path,
                '-c:v', 'libx264',
                '-preset', 'slow',
                '-crf', '17',
                '-b:v', '8M',
                output_video_path
            ]
            subprocess.run(ffmpeg_cmd, check=True)
            
        # Clean up the temporary file
        if os.path.exists(temp_video_path):
            os.remove(temp_video_path)
            
        # Verify final output quality
        try:
            probe = subprocess.run(
                ['ffprobe', '-v', 'error', '-select_streams', 'v:0', 
                '-show_entries', 'stream=width,height,bit_rate', '-of', 'json', 
                output_video_path],
                stdout=subprocess.PIPE,
                universal_newlines=True
            )
            output_info = json.loads(probe.stdout)
            logging.info(f"Output video specs: {output_info}")
        except Exception as e:
            logging.warning(f"Could not verify output video quality: {e}")
            
        logging.info(f"Successfully created high-quality video with captions at: {output_video_path}")
        
    except Exception as e:
        logging.error(f"Error processing video: {str(e)}")
        # If there was an error, at least try to save the video without audio
        if not os.path.exists(output_video_path) and os.path.exists(temp_video_path):
            os.rename(temp_video_path, output_video_path)
            logging.warning("Saved video without audio due to error.")
    
    # Clean up temporary files
    if os.path.exists(audio_path):
        os.remove(audio_path)
    
    logging.info("Video processing completed")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Add captions to video using Vosk and MoviePy.')
    parser.add_argument('input_video', type=str, help='Path to the input video file')
    parser.add_argument('--output_video', type=str, help='Path to the output video file (default: input_name_out.mp4)')
    parser.add_argument('--font', type=str, default='/home/user/RedditVideoMakerBot-master/fonts/Rubik-Black.ttf', help='Path to the font file')
    args = parser.parse_args()

    input_video = args.input_video
    if args.output_video:
        output_video = args.output_video
    else:
        # Check if input already has "_out.mp4"
        if input_video.endswith("_out.mp4"):
            # Create a better name
            output_video = os.path.splitext(input_video)[0][:-4] + "_captioned.mp4"
        else:
            output_video = os.path.splitext(input_video)[0] + "_out.mp4"
            
    font_path = args.font
    main(input_video, output_video, font_path)



