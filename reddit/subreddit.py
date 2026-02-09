import re

import praw
from praw.models import MoreComments
from prawcore.exceptions import ResponseException

from utils import settings
from utils.ai_methods import sort_by_similarity
from utils.console import print_step, print_substep
from utils.posttextparser import posttextparser
from utils.subreddit import get_subreddit_undone
from utils.videos import check_done
from utils.voice import sanitize_text


def get_subreddit_threads(POST_ID: str):
    """
    Returns a list of threads from the AskReddit subreddit.
    """

    print_substep("Logging into Reddit.")

    content = {}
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
    except ResponseException as e:
        if e.response.status_code == 401:
            print("Invalid credentials - please check them in config.toml")
    except:
        print("Something went wrong...")

    # Ask user for subreddit input
    print_step("Getting subreddit threads...")
    similarity_score = 0
    if not settings.config["reddit"]["thread"][
        "subreddit"
    ]:  # note to user. you can have multiple subreddits via reddit.subreddit("redditdev+learnpython")
        try:
            subreddit = reddit.subreddit(
                re.sub(r"r\/", "", input("What subreddit would you like to pull from? "))
                # removes the r/ from the input
            )
        except ValueError:
            subreddit = reddit.subreddit("askreddit")
            print_substep("Subreddit not defined. Using AskReddit.")
    else:
        sub = settings.config["reddit"]["thread"]["subreddit"]
        print_substep(f"Using subreddit: r/{sub} from TOML config")
        subreddit_choice = sub
        if str(subreddit_choice).casefold().startswith("r/"):  # removes the r/ from the input
            subreddit_choice = subreddit_choice[2:]
        subreddit = reddit.subreddit(subreddit_choice)

    if POST_ID:  # would only be called if there are multiple queued posts
        submission = reddit.submission(id=POST_ID)

    elif (
        settings.config["reddit"]["thread"]["post_id"]
        and len(str(settings.config["reddit"]["thread"]["post_id"]).split("+")) == 1
    ):
        submission = reddit.submission(id=settings.config["reddit"]["thread"]["post_id"])
    elif settings.config["ai"]["ai_similarity_enabled"]:  # ai sorting based on comparison
        threads = subreddit.hot(limit=50)
        keywords = settings.config["ai"]["ai_similarity_keywords"].split(",")
        keywords = [keyword.strip() for keyword in keywords]
        # Reformat the keywords for printing
        keywords_print = ", ".join(keywords)
        print(f"Sorting threads by similarity to the given keywords: {keywords_print}")
        threads, similarity_scores = sort_by_similarity(threads, keywords)
        submission, similarity_score = get_subreddit_undone(
            threads, subreddit, similarity_scores=similarity_scores
        )
    else:
        threads = subreddit.hot(limit=25)
        submission = get_subreddit_undone(threads, subreddit)

    if submission is None:
        print_substep("No suitable submissions found. Exiting.", style="bold red")
        import sys
        sys.exit(0)  # Exit gracefully
    elif not submission.num_comments and settings.config["settings"]["storymode"] == "false":
        print_substep("No comments found. Skipping.")
        exit()

    # Skip the check_done step if post_id is specified in config
    if not settings.config["reddit"]["thread"]["post_id"]:
        # Check if we've already done this submission
        checked_submission = check_done(submission)
        if checked_submission is None:
            # If check_done says we've already done this, try to find another
            print_substep("This post has already been processed. Finding an alternative...")
            threads = subreddit.hot(limit=25)
            # Try to find another submission, excluding the one we just found
            alt_submissions = [s for s in threads if s.id != submission.id]
            if alt_submissions:
                submission = get_subreddit_undone(alt_submissions, subreddit)
                if submission is None:
                    print_substep("No more suitable submissions found. Exiting.", style="bold red")
                    import sys
                    sys.exit(0)
            else:
                print_substep("No alternative submissions found. Using original despite being already done.")
        else:
            submission = checked_submission

    upvotes = submission.score
    ratio = submission.upvote_ratio * 100
    num_comments = submission.num_comments
    threadurl = f"https://new.reddit.com/{submission.permalink}"

    print_substep(f"Video will be: {submission.title} :thumbsup:", style="bold green")
    print_substep(f"Thread url is: {threadurl} :thumbsup:", style="bold green")
    print_substep(f"Thread has {upvotes} upvotes", style="bold blue")
    print_substep(f"Thread has a upvote ratio of {ratio}%", style="bold blue")
    print_substep(f"Thread has {num_comments} comments", style="bold blue")
    if similarity_score:
        print_substep(
            f"Thread has a similarity score up to {round(similarity_score * 100)}%",
            style="bold blue",
        )

    content["thread_url"] = threadurl
    content["thread_title"] = submission.title
    content["thread_id"] = submission.id
    content["is_nsfw"] = submission.over_18
    content["comments"] = []
    content["subreddit"] = subreddit.display_name  # Add subreddit name to prevent KeyError
    
    if settings.config["settings"]["storymode"]:
        if settings.config["settings"]["storymodemethod"] == 1:
            content["thread_post"] = posttextparser(submission.selftext)
        else:
            content["thread_post"] = submission.selftext
    else:
        # Get more comments for longer videos - expand comment limit to 30
        comment_count = 0
        max_comments = 100  # Increase max comments for longer videos (1-2 minutes)
        
        print_substep(f"Fetching up to {max_comments} comments...")
        
        # Force loading more comments than the default
        submission.comments.replace_more(limit=40)  # Load more MoreComments objects
        
        # Sort comments by score (upvotes) to get the best ones
        all_comments = list(submission.comments)
        all_comments.sort(key=lambda comment: comment.score if hasattr(comment, 'score') else 0, reverse=True)
        
        # Iterate through all comments, including replies if needed
        for top_level_comment in all_comments:
            if comment_count >= max_comments:
                break
                
            if isinstance(top_level_comment, MoreComments):
                continue

            if top_level_comment.body in ["[removed]", "[deleted]"]:
                continue  # # see https://github.com/JasonLovesDoggo/RedditVideoMakerBot/issues/78
            
            if not top_level_comment.stickied:
                sanitised = sanitize_text(top_level_comment.body)
                if not sanitised or sanitised == " ":
                    continue
                
                # Check length constraints
                if len(top_level_comment.body) <= int(
                    settings.config["reddit"]["thread"]["max_comment_length"]
                ):
                    if len(top_level_comment.body) >= int(
                        settings.config["reddit"]["thread"]["min_comment_length"]
                    ):
                        if (
                            top_level_comment.author is not None
                            and sanitize_text(top_level_comment.body) is not None
                        ):
                            content["comments"].append(
                                {
                                    "comment_body": top_level_comment.body,
                                    "comment_url": top_level_comment.permalink,
                                    "comment_id": top_level_comment.id,
                                }
                            )
                            comment_count += 1
                            
                            # Optionally include some replies to make video more engaging
                            if comment_count < max_comments and hasattr(top_level_comment, 'replies') and len(top_level_comment.replies) > 0:
                                # Get up to 2 good replies for each top comment
                                reply_count = 0
                                for reply in top_level_comment.replies:
                                    if reply_count >= 2 or comment_count >= max_comments:
                                        break
                                        
                                    if isinstance(reply, MoreComments) or reply.body in ["[removed]", "[deleted]"]:
                                        continue
                                        
                                    sanitised_reply = sanitize_text(reply.body)
                                    if not sanitised_reply or sanitised_reply == " ":
                                        continue
                                        
                                    # Check length constraints for reply
                                    if (len(reply.body) <= int(settings.config["reddit"]["thread"]["max_comment_length"]) and
                                        len(reply.body) >= int(settings.config["reddit"]["thread"]["min_comment_length"]) and
                                        reply.author is not None):
                                        
                                        content["comments"].append(
                                            {
                                                "comment_body": reply.body,
                                                "comment_url": reply.permalink,
                                                "comment_id": reply.id,
                                                "is_reply": True,  # Mark as reply for handling in UI
                                                "parent_id": top_level_comment.id
                                            }
                                        )
                                        comment_count += 1
                                        reply_count += 1

    print_substep(f"Fetched {len(content['comments'])} comments.", style="bold green")
    print_substep("Received subreddit threads Successfully.", style="bold green")
    return content
