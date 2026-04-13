"""
MoneyMachine Publisher — Multi-channel YouTube upload via Selenium.
All channels share the same Google account / Firefox profile.
Before uploading, switches to the correct YouTube channel.
"""

import os
import re
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.firefox import GeckoDriverManager


# YouTube Studio selectors
YT_TEXTBOX_ID = "textbox"
YT_NOT_MADE_FOR_KIDS_NAME = "VIDEO_MADE_FOR_KIDS_NOT_MFK"
YT_NEXT_BUTTON_ID = "next-button"
YT_DONE_BUTTON_ID = "done-button"
YT_RADIO_BUTTON_XPATH = "//*[@id='radioLabel']"


def create_browser(firefox_profile: str, headless: bool = False) -> webdriver.Firefox:
    """Create a Firefox browser with the given profile."""
    options = Options()
    if headless:
        options.add_argument("--headless")
    options.add_argument("-profile")
    options.add_argument(firefox_profile)

    # Use local geckodriver first, fallback to webdriver_manager
    import glob
    local = glob.glob(os.path.expanduser("~/.wdm/drivers/geckodriver/win64/*/geckodriver.exe"))
    if local:
        service = Service(sorted(local)[-1])  # Latest version
    else:
        service = Service(GeckoDriverManager().install())
    return webdriver.Firefox(service=service, options=options)


def switch_youtube_channel(browser: webdriver.Firefox, channel_name: str) -> bool:
    """
    Switch to the correct YouTube channel within the same Google account.

    Steps:
    1. Go to YouTube Studio
    2. Click account switcher (profile icon)
    3. Find and click the target channel by name

    Returns True if switch was successful or already on correct channel.
    """
    try:
        browser.get("https://studio.youtube.com")
        time.sleep(4)

        # Check if we're already on the right channel
        # The channel name appears in the studio header
        try:
            current_name = browser.find_element(By.CSS_SELECTOR, "#channel-title, .channel-name, [id*='channel-name']").text
            if channel_name.lower() in current_name.lower():
                print(f"    Already on channel: {channel_name}")
                return True
        except Exception:
            pass

        # Click the account/profile icon to open switcher
        try:
            # Try the avatar button in top right
            avatar = WebDriverWait(browser, 10).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, "#avatar-btn, img.ytd-topbar-menu-button-renderer, button[aria-label*='Account'], #account-button"))
            )
            avatar.click()
            time.sleep(2)
        except Exception:
            print(f"    Could not find account switcher button")
            return False

        # Look for "Switch account" or channel list
        try:
            # Try to find "Switch account" link
            switch_links = browser.find_elements(By.XPATH, "//*[contains(text(), 'Switch account') or contains(text(), 'Cambiar de cuenta') or contains(text(), 'Switch channel')]")
            if switch_links:
                switch_links[0].click()
                time.sleep(3)
        except Exception:
            pass

        # Now look for the target channel name in the list
        try:
            # Find all account/channel entries
            entries = browser.find_elements(By.CSS_SELECTOR, ".channel-container, [role='menuitem'], .account-item, yt-multi-page-menu-section-renderer ytd-account-item-renderer")

            for entry in entries:
                entry_text = entry.text.lower()
                if channel_name.lower() in entry_text:
                    entry.click()
                    time.sleep(4)
                    print(f"    Switched to channel: {channel_name}")
                    return True

            # Fallback: look for any clickable element containing the channel name
            all_elements = browser.find_elements(By.XPATH, f"//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{channel_name.lower()}')]")
            for el in all_elements:
                if el.is_displayed():
                    el.click()
                    time.sleep(4)
                    print(f"    Switched to channel: {channel_name}")
                    return True

        except Exception as e:
            print(f"    Channel switch error: {e}")

        print(f"    WARNING: Could not find channel '{channel_name}' in switcher")
        return False

    except Exception as e:
        print(f"    Channel switch failed: {e}")
        return False


def upload_to_youtube(
    video_path: str,
    title: str,
    description: str,
    firefox_profile: str,
    youtube_channel_name: str = "",
    visibility: str = "public",
    headless: bool = False,
) -> dict:
    """
    Upload a video to YouTube via Selenium.
    If youtube_channel_name is provided, switches to that channel first.
    """
    browser = None
    try:
        # Kill any zombie Firefox/geckodriver from previous runs
        import subprocess as _sp
        _sp.run(["taskkill", "/F", "/IM", "geckodriver.exe"], capture_output=True, timeout=5)
        _sp.run(["taskkill", "/F", "/IM", "firefox.exe"], capture_output=True, timeout=5)
        time.sleep(2)

        print(f"  Opening Firefox...")
        browser = create_browser(firefox_profile, headless)
        browser.implicitly_wait(10)

        # Log helper
        try:
            from scheduler_status import log as slog
            _log = lambda msg: slog(msg, "step", "Publisher")
        except Exception:
            _log = lambda msg: print(f"  {msg}", flush=True)

        # Switch channel if specified
        if youtube_channel_name:
            _log(f"Switching to channel: {youtube_channel_name}")
            switched = switch_youtube_channel(browser, youtube_channel_name)
            if not switched:
                _log("WARNING: Could not switch channel")

        # Navigate to upload page
        _log("Opening YouTube upload page...")
        browser.get("https://www.youtube.com/upload")
        time.sleep(5)

        # Upload file
        _log(f"Uploading file: {os.path.basename(video_path)}")
        file_picker = browser.find_element(By.TAG_NAME, "ytcp-uploads-file-picker")
        file_input = file_picker.find_element(By.TAG_NAME, "input")
        file_input.send_keys(os.path.abspath(video_path))
        time.sleep(8)

        # Clean emojis from title/description (Selenium can't type them)
        import unicodedata
        clean_title = "".join(c for c in title if unicodedata.category(c) != "So")[:100].strip()
        clean_desc = "".join(c for c in description if unicodedata.category(c) != "So")[:5000].strip()

        # Wait until upload processing overlay is gone and form is interactive
        _log("Waiting for YouTube upload form...")
        time.sleep(5)
        for attempt in range(60):
            try:
                # Try to find and click the title textbox via JavaScript
                result = browser.execute_script("""
                    var boxes = document.querySelectorAll('#textbox');
                    if (boxes.length === 0) return 'no_textbox';
                    var scrim = document.querySelector('.dialog-scrim');
                    if (scrim && scrim.style.display !== 'none' && scrim.offsetParent !== null) return 'scrim_blocking';
                    var suggestion = document.querySelector('ytcp-hashtag-suggestion, ytcp-social-suggestions-dropdown');
                    if (suggestion && suggestion.offsetParent !== null) {
                        suggestion.style.display = 'none';
                    }
                    return 'ready';
                """)
                if result == 'ready':
                    break
            except Exception:
                pass
            time.sleep(1)

        time.sleep(2)

        # Set title entirely via JavaScript to avoid ALL click interception issues
        _log("Setting title...")
        browser.execute_script("""
            var boxes = document.querySelectorAll('#textbox');
            if (boxes.length > 0) {
                var titleBox = boxes[0];
                titleBox.focus();
                titleBox.textContent = arguments[0];
                titleBox.dispatchEvent(new Event('input', {bubbles: true}));
            }
        """, clean_title)
        time.sleep(2)

        # Set description entirely via JavaScript
        _log("Setting description...")
        browser.execute_script("""
            var boxes = document.querySelectorAll('#textbox');
            if (boxes.length > 1) {
                var descBox = boxes[boxes.length - 1];
                descBox.focus();
                descBox.textContent = arguments[0];
                descBox.dispatchEvent(new Event('input', {bubbles: true}));
            }
        """, clean_desc)
        time.sleep(2)

        # Dismiss any suggestion dropdowns
        browser.execute_script("""
            document.querySelectorAll('ytcp-hashtag-suggestion, ytcp-social-suggestions-dropdown').forEach(
                function(el) { el.style.display = 'none'; }
            );
        """)
        time.sleep(1)
        time.sleep(1)

        # Not made for kids
        _log("Setting audience: not made for kids")
        time.sleep(1)
        try:
            not_for_kids = browser.find_element(By.NAME, YT_NOT_MADE_FOR_KIDS_NAME)
            browser.execute_script("arguments[0].scrollIntoView(true);", not_for_kids)
            time.sleep(0.5)
            browser.execute_script("arguments[0].click();", not_for_kids)
            time.sleep(0.5)
        except Exception:
            _log("WARNING: Could not set 'not made for kids'")
        time.sleep(1)

        # Click Next 3 times
        _log("Navigating upload steps (3 pages)...")
        for _ in range(3):
            next_btn = browser.find_element(By.ID, YT_NEXT_BUTTON_ID)
            browser.execute_script("arguments[0].click();", next_btn)
            time.sleep(3)

        # Set visibility
        _log(f"Setting visibility: {visibility}")
        radio_buttons = browser.find_elements(By.XPATH, YT_RADIO_BUTTON_XPATH)
        vis_idx = {"private": 0, "unlisted": 1, "public": 2}.get(visibility, 2)
        browser.execute_script("arguments[0].click();", radio_buttons[vis_idx])
        time.sleep(2)

        # Done
        _log("Clicking publish...")
        done_btn = browser.find_element(By.ID, YT_DONE_BUTTON_ID)
        browser.execute_script("arguments[0].click();", done_btn)
        time.sleep(5)

        # Get video URL
        video_url = _extract_video_url(browser)

        browser.quit()
        print(f"  Done! URL: {video_url}")
        return {"success": True, "url": video_url, "error": None}

    except Exception as e:
        error_msg = str(e)[:200]
        print(f"  Upload failed: {error_msg}")
        try:
            from scheduler_status import log as slog
            slog(f"Upload error: {error_msg}", "error", "Publisher")
        except Exception:
            pass
        if browser:
            try:
                browser.quit()
            except Exception:
                pass
        return {"success": False, "url": None, "error": error_msg}


def _extract_video_url(browser) -> str | None:
    """Try to extract the video URL after upload."""
    try:
        link_el = WebDriverWait(browser, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "a.ytcp-video-info"))
        )
        return link_el.get_attribute("href")
    except Exception:
        pass

    # Fallback: get latest video from Studio
    try:
        browser.get("https://studio.youtube.com")
        time.sleep(3)
        channel_id = browser.current_url.split("/channel/")[-1].split("/")[0]
        browser.get(f"https://studio.youtube.com/channel/{channel_id}/videos/short")
        time.sleep(3)
        videos = browser.find_elements(By.TAG_NAME, "ytcp-video-row")
        if videos:
            anchor = videos[0].find_element(By.TAG_NAME, "a")
            href = anchor.get_attribute("href")
            video_id = href.split("/")[-2]
            return f"https://www.youtube.com/shorts/{video_id}"
    except Exception:
        pass

    return None


def scrape_video_stats(video_url: str, firefox_profile: str, headless: bool = True) -> dict:
    """Scrape stats for a published YouTube video."""
    if not video_url:
        return {}

    # Extract video ID
    video_id = None
    for pattern in ["/watch?v=", "/shorts/", "youtu.be/"]:
        if pattern in video_url:
            video_id = video_url.split(pattern)[-1].split("&")[0].split("?")[0]
            break
    if not video_id:
        return {}

    browser = None
    try:
        browser = create_browser(firefox_profile, headless=headless)
        browser.implicitly_wait(8)

        stats = {"views": 0, "likes": 0, "comments": 0, "watch_time_hours": 0.0, "ctr": 0.0}

        # Get stats from YouTube Studio analytics
        browser.get(f"https://studio.youtube.com/video/{video_id}/analytics/tab-overview/period-default")
        time.sleep(5)

        try:
            metrics = browser.find_elements(By.CSS_SELECTOR, ".data-value, .metric-value, .ytcp-analytics-metric-value")
            for m in metrics:
                text = m.text.strip().replace(",", "").replace(".", "")
                parent_text = m.find_element(By.XPATH, "..").text.lower()
                if "view" in parent_text and text.isdigit():
                    stats["views"] = max(stats["views"], int(text))
                elif "watch" in parent_text:
                    try:
                        stats["watch_time_hours"] = float(text)
                    except ValueError:
                        pass
        except Exception:
            pass

        # Get likes/comments from public page
        try:
            browser.get(f"https://www.youtube.com/watch?v={video_id}")
            time.sleep(4)

            # Likes from aria-label
            try:
                like_btn = browser.find_element(By.CSS_SELECTOR, "#segmented-like-button button, like-button-view-model button")
                label = like_btn.get_attribute("aria-label") or ""
                numbers = re.findall(r"[\d,]+", label.replace(",", ""))
                if numbers:
                    stats["likes"] = int(numbers[0])
            except Exception:
                pass

            # Comments
            try:
                browser.execute_script("window.scrollTo(0, 600)")
                time.sleep(3)
                comments_header = browser.find_element(By.CSS_SELECTOR, "#count .count-text, #comments #title")
                numbers = re.findall(r"\d+", comments_header.text.replace(",", ""))
                if numbers:
                    stats["comments"] = int(numbers[0])
            except Exception:
                pass

        except Exception:
            pass

        browser.quit()
        return stats

    except Exception as e:
        print(f"  Stats scrape error: {e}")
        if browser:
            try:
                browser.quit()
            except Exception:
                pass
        return {}
