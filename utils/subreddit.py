import json
import os.path
from os.path import exists
import praw

from utils import settings
from utils.ai_methods import sort_by_similarity
from utils.console import print_substep
from utils.videos import already_done

import re
import random

# Initialize the Reddit API connection
reddit = None
def get_reddit_instance():
    global reddit
    if reddit is None:
        # Initialize Reddit API connection
        if settings.config["reddit"]["creds"]["2fa"]:
            print("\nEnter your two-factor authentication code from your authenticator app.\n")
            code = input("> ")
            print()
            pw = settings.config["reddit"]["creds"]["password"]
            passkey = f"{pw}:{code}"
        else:
            passkey = settings.config["reddit"]["creds"]["password"]
        username = settings.config["reddit"]["creds"]["username"]
        if str(username).casefold().startswith("u/"):
            username = username[2:]
        try:
            reddit = praw.Reddit(
                client_id=settings.config["reddit"]["creds"]["client_id"],
                client_secret=settings.config["reddit"]["creds"]["client_secret"],
                user_agent="Accessing Reddit threads",
                username=username,
                passkey=passkey,
                check_for_async=False,
            )
        except Exception as e:
            print(f"Error initializing Reddit: {e}")
            raise
    return reddit

def get_subreddit_undone(submissions: list, subreddit, times_checked=0, similarity_scores=None):
    """_summary_

    Args:
        submissions (list): List of posts to check if already done.
        subreddit (_type_): The subreddit object.
        times_checked (int, optional): Number of times this function is recursively called. Defaults to 0.
        similarity_scores (_type_, optional): List of similarity scores for the submissions. Defaults to None.

    Returns:
        _type_: _description_
    """
    # Convert ListingGenerator to a list if needed
    if not isinstance(submissions, list):
        submissions = list(submissions)
        
    if similarity_scores is None:
        similarity_scores = [0] * len(submissions)  # Just for compatibility
    if times_checked >= 10:
        print_substep("Couldn't find any more posts to get. You may have to delete videos from done.txt.")
        return None

    print_substep("Checking for posts we've already done...")

    # Make sure done.txt exists
    done_file_path = "./video_creation/data/done.txt"
    if not os.path.exists(done_file_path):
        # Create directory if needed
        os.makedirs(os.path.dirname(done_file_path), exist_ok=True)
        # Create empty file
        with open(done_file_path, "w") as f:
            pass
        print_substep("Created empty done.txt file")

    done_vids = set()
    done_videos = open(done_file_path, "r").read().splitlines()

    for video_id in done_videos:
        video_id = video_id.split(".")[0].strip()
        if video_id != "":
            done_vids.add(video_id)

    # Track posts with too few comments but still usable as a fallback
    fallback_submissions = []

    for i, submission in enumerate(submissions):
        if already_done(done_videos, submission):
            continue
        if submission.over_18:
            try:
                if not settings.config["settings"]["allow_nsfw"]:
                    print_substep("NSFW Post Detected. Skipping...")
                    continue
            except AttributeError:
                print_substep("NSFW settings not defined. Skipping NSFW post...")
        if submission.stickied:
            print_substep("This post was pinned by moderators. Skipping...")
            continue
        
        # Check for minimum comments but save the post as a fallback if needed
        min_comments_required = int(settings.config["reddit"]["thread"]["min_comments"])
        if (submission.num_comments < min_comments_required and not settings.config["settings"]["storymode"]):
            print_substep(
                f'This post has under the specified minimum of comments ({min_comments_required}). Adding to fallback list...'
            )
            # Still add to fallbacks if it has enough comments to be interesting (at least 5)
            if submission.num_comments >= 5:
                fallback_submissions.append((submission, similarity_scores[i]))
            continue
            
        if settings.config["settings"]["storymode"]:
            if not submission.selftext:
                print_substep("You are trying to use story mode on post with no post text")
                continue
            else:
                # Check for the length of the post text
                if len(submission.selftext) > (
                    settings.config["settings"]["storymode_max_length"] or 2000
                ):
                    print_substep(
                        f"Post is too long ({len(submission.selftext)}), try with a different post. ({settings.config['settings']['storymode_max_length']} character limit)"
                    )
                    continue
                elif len(submission.selftext) < 30:
                    continue
        if settings.config["settings"]["storymode"] and not submission.is_self:
            continue
        if similarity_scores[i] > 0:
            print_substep(
                f"Using submission: {submission.title} with similarity score: {round(similarity_scores[i] * 100)}%"
            )
        else:
            print_substep(f"Using submission: {submission.title}")
        if (
            submission.selftext and submission.selftext != ""
        ):  # If it's not a link post (image, or video, etc)
            selftext_clean = str(submission.selftext.encode("utf-8").decode("utf-8"))
            print_substep(f"Post text: {selftext_clean[:100]}")  # Print only first 100 characters for brevity
        return submission

    # If we've gone through all submissions but didn't find a suitable one, check if we have fallbacks
    if fallback_submissions:
        # Sort fallbacks by comment count (highest first)
        fallback_submissions.sort(key=lambda x: x[0].num_comments, reverse=True)
        best_fallback, score = fallback_submissions[0]
        
        print_substep(f"Using fallback submission: {best_fallback.title} with {best_fallback.num_comments} comments")
        if score > 0:
            print_substep(f"Similarity score: {round(score * 100)}%")
            
        return best_fallback

    # If no suitable posts found, try checking the next batch of submissions
    if times_checked < 5:  # Limit recursive depth
        print_substep("all submissions have been done going by top submission order")
        if str(settings.config["reddit"]["thread"]["subreddit"]).casefold().startswith("r/"):
            subreddit_name = settings.config["reddit"]["thread"]["subreddit"][2:]
        else:
            subreddit_name = settings.config["reddit"]["thread"]["subreddit"]
        # Use the get_reddit_instance to get the authenticated client
        reddit_client = get_reddit_instance()
        submissions = list(reddit_client.subreddit(subreddit_name).hot(limit=25))
        if not submissions:
            print_substep("No submissions found. Exiting...")
            return None
        return get_subreddit_undone(submissions, subreddit, times_checked=times_checked + 1)
    
    print_substep("All submissions have been done.")
    return None


def already_done(done_videos: list, submission) -> bool:
    """Checks to see if the given submission is in the list of videos

    Args:
        done_videos (list): Finished videos
        submission (Any): The submission

    Returns:
        Boolean: Whether the video was found in the list
    """
    # Check if post ID exists in done_videos list
    for video_id in done_videos:
        video_id = video_id.split(".")[0].strip()
        if video_id == submission.id:
            return True
    return False
