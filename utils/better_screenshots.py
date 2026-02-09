#!/usr/bin/env python
import os
import re
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, ViewportSize
from rich.progress import track

from utils.console import print_step, print_substep
from utils import settings

def capture_clean_screenshots(reddit_object, screenshot_num=10, output_dir=None):
    """Capture clean screenshots of Reddit comments without background.
    
    Args:
        reddit_object (dict): Reddit object containing thread information
        screenshot_num (int): Number of comments to capture
        output_dir (str): Directory to save screenshots, defaults to assets/temp/{thread_id}/png
    """
    thread_id = reddit_object["thread_id"]
    thread_url = reddit_object["thread_url"]
    
    # Create output directory if not provided
    if not output_dir:
        output_dir = f"assets/temp/{thread_id}/png"
    
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    
    # Configuration - use environment variables or settings from config file
    W = int(settings.config["settings"]["resolution_w"]) 
    H = int(settings.config["settings"]["resolution_h"])
    
    print_step(f"Capturing higher quality Reddit screenshots for {W}x{H} video...")
    
    with sync_playwright() as p:
        # Launch browser
        browser = p.chromium.launch(
            headless=True,
            slow_mo=50
        )
        
        # Determine optimal device scale factor based on resolution
        if W >= 1920:  # For 1080p or higher
            dsf = 3.0  # Higher quality for horizontal videos
        elif W >= 1280:  # For 720p
            dsf = 2.5
        else:
            dsf = 2.0  # Minimum scale factor for good quality
            
        # Determine optimal viewport size
        if W > H:  # Horizontal video
            viewport_width = min(1920, W)  # Reasonable width
            viewport_height = min(1080, H)  # Matching height
        else:  # Vertical video
            viewport_width = W
            viewport_height = H
            
        print_substep(f"Using viewport {viewport_width}x{viewport_height} with scale factor {dsf}")
        
        # Create a new browser context
        context = browser.new_context(
            viewport=ViewportSize(width=viewport_width, height=viewport_height),
            device_scale_factor=dsf,  # Higher resolution screenshots
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        )
        
        # Set a reasonable timeout
        context.set_default_timeout(30000)  # 30 seconds
        
        # Load dark mode cookies to make screenshots look better
        try:
            with open("./video_creation/data/cookie-dark-mode.json", encoding="utf-8") as f:
                cookies = json.load(f)
                context.add_cookies(cookies)
        except Exception as e:
            print_substep(f"Could not load cookies: {e}", style="yellow")
            # Create a basic dark mode cookie
            context.add_cookies([
                {"name": "USER_NIGHTMODE", "value": "1", "domain": ".reddit.com", "path": "/"}
            ])
        
        # Create a new page
        page = context.new_page()
        
        # Navigate to the post URL
        print_step(f"Loading Reddit post: {thread_url}")
        try:
            page.goto(thread_url)
            page.wait_for_load_state("domcontentloaded")
            
            # Wait for the page to settle
            page.wait_for_timeout(2000)
            
            # Handle over 18 NSFW content warning if present
            if page.locator('button:has-text("Yes")').is_visible():
                print_substep("Handling NSFW content warning")
                page.locator('button:has-text("Yes")').click()
                page.wait_for_timeout(1000)
            
            # Take screenshot of the title/post first
            print_step("Capturing title/post...")
            title_selectors = [
                'shreddit-post',
                'div[data-testid="post-container"]',
                'h1[data-testid="post-title"]',
                'h1.title',
                '[data-adclicklocation="title"]'
            ]
            
            title_captured = False
            for selector in title_selectors:
                try:
                    if page.locator(selector).count() > 0:
                        title_element = page.locator(selector).first
                        if title_element.is_visible():
                            print_substep(f"Found title with selector: {selector}")
                            title_element.scroll_into_view_if_needed()
                            page.wait_for_timeout(500)
                            
                            # Take screenshot
                            title_file = f"{output_dir}/title.png"
                            title_element.screenshot(path=title_file)
                            print_substep(f"Saved title screenshot to {title_file}")
                            title_captured = True
                            break
                except Exception as e:
                    print_substep(f"Error capturing title with selector {selector}: {e}", style="yellow")
            
            if not title_captured:
                print_substep("Could not capture title with selectors, trying full post", style="yellow")
                try:
                    selector = 'div[data-testid="post-container"]'
                    if page.locator(selector).is_visible():
                        page.locator(selector).screenshot(path=f"{output_dir}/title.png")
                        title_captured = True
                    else:
                        print_substep("Post container not visible", style="red")
                except Exception as e:
                    print_substep(f"Error capturing post container: {e}", style="red")
            
            # Now capture comments from the URLs in the reddit_object
            if 'comments' in reddit_object and len(reddit_object['comments']) > 0:
                max_comments = min(screenshot_num, len(reddit_object['comments']))
                print_step(f"Capturing {max_comments} comments...")
                
                for i, comment_data in enumerate(track(reddit_object['comments'][:max_comments], description="Capturing comments")):
                    try:
                        comment_url = f"https://new.reddit.com{comment_data['comment_url']}"
                        print_substep(f"Loading comment: {comment_url}")
                        
                        page.goto(comment_url)
                        page.wait_for_load_state("domcontentloaded")
                        page.wait_for_timeout(1000)
                        
                        # Try different comment selectors
                        comment_selectors = [
                            f'shreddit-comment[thingid="t1_{comment_data["comment_id"]}"]',
                            f'div#t1_{comment_data["comment_id"]}-comment-rtjson-content',
                            f'div[id="t1_{comment_data["comment_id"]}"]'
                        ]
                        
                        comment_captured = False
                        for selector in comment_selectors:
                            try:
                                if page.locator(selector).count() > 0 and page.locator(selector).is_visible():
                                    comment_element = page.locator(selector).first
                                    comment_element.scroll_into_view_if_needed()
                                    page.wait_for_timeout(500)
                                    
                                    # Take screenshot
                                    comment_file = f"{output_dir}/comment_{i}.png"
                                    comment_element.screenshot(path=comment_file)
                                    print_substep(f"Saved comment screenshot to {comment_file}")
                                    comment_captured = True
                                    break
                            except Exception as e:
                                print_substep(f"Error with selector {selector}: {e}", style="yellow")
                        
                        if not comment_captured:
                            print_substep(f"Could not capture comment {i}, trying alternative approach", style="yellow")
                            # Alternative: Try to make it visible with JS
                            for selector in comment_selectors:
                                try:
                                    page.evaluate(f"""
                                        (() => {{
                                            const element = document.querySelector('{selector}');
                                            if (element) {{
                                                element.style.display = 'block';
                                                element.style.visibility = 'visible';
                                                return true;
                                            }}
                                            return false;
                                        }})()
                                    """)
                                    page.wait_for_timeout(500)
                                    
                                    if page.locator(selector).is_visible():
                                        comment_element = page.locator(selector).first
                                        comment_element.screenshot(path=f"{output_dir}/comment_{i}.png")
                                        print_substep(f"Saved comment {i} with JS visibility fix")
                                        comment_captured = True
                                        break
                                except Exception:
                                    pass
                            
                            if not comment_captured:
                                print_substep(f"Failed to capture comment {i}", style="red")
                    
                    except Exception as e:
                        print_substep(f"Error processing comment {i}: {e}", style="red")
            else:
                print_substep("No comments found in reddit_object", style="yellow")
            
            print_step("Screenshot capture complete!")
        
        except Exception as e:
            print_substep(f"Error: {e}", style="red")
        
        finally:
            browser.close()
    
    print_substep("Screenshots captured successfully.", style="bold green")
    return output_dir

if __name__ == "__main__":
    # This can be used as a standalone script for testing
    import sys
    import json
    
    if len(sys.argv) < 2:
        print("Usage: python better_screenshots.py <reddit_post_id>")
        sys.exit(1)
    
    post_id = sys.argv[1]
    
    # Create a minimal reddit_object
    reddit_object = {
        "thread_id": post_id,
        "thread_url": f"https://www.reddit.com/comments/{post_id}/",
        "comments": []
    }
    
    # Test with the minimal object
    capture_clean_screenshots(reddit_object, screenshot_num=5, output_dir=f"screenshots/{post_id}") 