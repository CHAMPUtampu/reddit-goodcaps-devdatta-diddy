import json
import time
import os

from praw.models import Submission

from utils import settings
from utils.console import print_step


def already_done(done_videos, submission):
    """Check if the Reddit post has already been processed.
    
    Args:
        done_videos (list): List of already processed video IDs
        submission (Submission): Reddit submission object to check
        
    Returns:
        bool: True if the post has already been done, False otherwise
    """
    # Check if post ID exists in done_videos list
    for video_id in done_videos:
        video_id = video_id.split(".")[0].strip()
        if video_id == submission.id:
            return True
    return False


def check_done(
    redditobj: Submission,
) -> Submission:
    """Checks if the chosen post has already been generated

    Args:
        redditobj (Submission): Reddit object gotten from reddit/subreddit.py

    Returns:
        Submission|None: Reddit object in args or None if already done
    """
    # If we don't have a valid Reddit object, return None
    if redditobj is None:
        return None
        
    videos_json_path = "./video_creation/data/videos.json"
    
    # Make sure videos.json exists
    if not os.path.exists(videos_json_path):
        os.makedirs(os.path.dirname(videos_json_path), exist_ok=True)
        with open(videos_json_path, "w") as f:
            json.dump([], f)
        print_step("Created empty videos.json file")
        return redditobj  # If we just created the file, the post can't be in there
    
    with open(videos_json_path, "r", encoding="utf-8") as done_vids_raw:
        done_videos = json.load(done_vids_raw)
    for video in done_videos:
        if video["id"] == str(redditobj.id):  # Use redditobj.id to ensure we're comparing correctly
            if settings.config["reddit"]["thread"]["post_id"]:
                print_step(
                    "You already have done this video but since it was declared specifically in the config file the program will continue"
                )
                return redditobj
            print_step("Getting new post as the current one has already been done")
            return None
    return redditobj


def save_data(subreddit: str, filename: str, reddit_title: str, reddit_id: str, credit: str):
    """Saves the videos that have already been generated to a JSON file in video_creation/data/videos.json

    Args:
        filename (str): The finished video title name
        @param subreddit:
        @param filename:
        @param reddit_id:
        @param reddit_title:
    """
    videos_json_path = "./video_creation/data/videos.json"
    
    # Make sure videos.json exists
    if not os.path.exists(videos_json_path):
        os.makedirs(os.path.dirname(videos_json_path), exist_ok=True)
        with open(videos_json_path, "w") as f:
            json.dump([], f)
    
    # Also update the done.txt file
    done_txt_path = "./video_creation/data/done.txt"
    if not os.path.exists(done_txt_path):
        os.makedirs(os.path.dirname(done_txt_path), exist_ok=True)
        with open(done_txt_path, "w") as f:
            pass
    
    with open(videos_json_path, "r+", encoding="utf-8") as raw_vids:
        done_vids = json.load(raw_vids)
        if reddit_id in [video["id"] for video in done_vids]:
            return  # video already done but was specified to continue anyway in the config file
        payload = {
            "subreddit": subreddit,
            "id": reddit_id,
            "time": str(int(time.time())),
            "background_credit": credit,
            "reddit_title": reddit_title,
            "filename": filename,
        }
        done_vids.append(payload)
        raw_vids.seek(0)
        json.dump(done_vids, raw_vids, ensure_ascii=False, indent=4)
    
    # Update done.txt file with the new ID
    with open(done_txt_path, "a") as f:
        f.write(f"{reddit_id}\n")
