#!/usr/bin/env python3

"""
Enhanced TikTok to YouTube Shorts Uploader with Anti-Duplicate System
Automatically discovers trending TikTok videos and uploads to YouTube
Now with duplicate prevention and multiple source diversity
"""

import os
import sys
import time
import random
import re
import json
import asyncio
import hashlib
from pathlib import Path
from datetime import datetime, timedelta
import google_auth_oauthlib.flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

try:
    import yt_dlp
except ImportError:
    print("yt-dlp is not installed. Please install it using:")
    print("pip install yt-dlp google-auth-oauthlib google-api-python-client")
    sys.exit(1)

try:
    from playwright.async_api import async_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

# YouTube OAuth & API setup
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
CLIENT_SECRETS_FILE = "client_secret.json"

class DuplicateTracker:
    """Manages video history and prevents duplicates"""
    
    def __init__(self, history_file="video_history.json"):
        self.history_file = Path(history_file)
        self.processed_videos = self.load_history()
    
    def load_history(self):
        """Load processed video history from file"""
        if self.history_file.exists():
            try:
                with open(self.history_file, 'r') as f:
                    data = json.load(f)
                    # Clean old entries (older than 30 days)
                    cutoff_date = datetime.now() - timedelta(days=30)
                    cleaned_data = {}
                    
                    for video_id, info in data.items():
                        processed_date = datetime.fromisoformat(info.get('processed_date', '2020-01-01'))
                        if processed_date > cutoff_date:
                            cleaned_data[video_id] = info
                    
                    return cleaned_data
            except Exception as e:
                print(f"⚠️ Could not load history: {e}")
                return {}
        return {}
    
    def save_history(self):
        """Save processed video history to file"""
        try:
            with open(self.history_file, 'w') as f:
                json.dump(self.processed_videos, f, indent=2)
        except Exception as e:
            print(f"⚠️ Could not save history: {e}")
    
    def extract_video_id(self, url):
        """Extract TikTok video ID from URL"""
        # Handle different TikTok URL formats
        patterns = [
            r'/video/(\d+)',
            r'/(\d+)(?:\?|$)',
            r'vt\.tiktok\.com/(\w+)',
            r'vm\.tiktok\.com/(\w+)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        
        # Fallback: use URL hash
        return hashlib.md5(url.encode()).hexdigest()[:12]
    
    def is_duplicate(self, url):
        """Check if video has been processed recently"""
        video_id = self.extract_video_id(url)
        return video_id in self.processed_videos
    
    def mark_processed(self, url, title="", uploader=""):
        """Mark video as processed"""
        video_id = self.extract_video_id(url)
        self.processed_videos[video_id] = {
            'url': url,
            'title': title,
            'uploader': uploader,
            'processed_date': datetime.now().isoformat()
        }
        self.save_history()
    
    def get_stats(self):
        """Get processing statistics"""
        total = len(self.processed_videos)
        recent = sum(1 for info in self.processed_videos.values() 
                    if datetime.fromisoformat(info['processed_date']) > datetime.now() - timedelta(days=7))
        return total, recent

class EnhancedTikTokYouTubeBot:
    def __init__(self):
        self.youtube = None
        self.download_folder = Path("downloads")
        self.video_info_cache = {}
        self.duplicate_tracker = DuplicateTracker()
        self.setup()
    
    def setup(self):
        """Initialize the bot"""
        print("=" * 60)
        print("🤖 ENHANCED TIKTOK TO YOUTUBE UPLOADER v2.0")
        print("🛡️ NOW WITH DUPLICATE PREVENTION")
        print("=" * 60)
        
        # Show stats
        total, recent = self.duplicate_tracker.get_stats()
        print(f"📊 History: {total} total videos, {recent} in last 7 days")
        
        # Create download folder
        self.download_folder.mkdir(exist_ok=True)
        print(f"✓ Download folder ready: {self.download_folder.absolute()}")
        
        # Setup yt-dlp options
        self.ydl_opts = {
            'outtmpl': str(self.download_folder / '%(id)s.%(ext)s'),
            'format': 'best',
            'writeinfojson': True,
            'writesubtitles': False,
            'writeautomaticsub': False,
            'noplaylist': True,
            'quiet': True,
        }
        
        # Authenticate with YouTube
        print("\n🔐 Authenticating with YouTube...")
        try:
            self.youtube = self.get_authenticated_service()
            print("✅ YouTube authentication successful!")
        except Exception as e:
            print(f"❌ YouTube authentication failed: {e}")
            print("Make sure you have 'client_secret.json' in the same folder")
            exit(1)
        
        # Check Playwright availability
        if not HAS_PLAYWRIGHT:
            print("⚠️ Playwright not installed. Auto-discovery disabled.")
            print("Install with: pip install playwright && playwright install chromium")
        else:
            print("✅ Playwright available for auto-discovery")
        
        print("🎯 Bot ready! You can now enter TikTok URLs or use 'auto' mode")

    async def get_diverse_tiktoks(self, count=5):
        """Get diverse TikTok videos from multiple sources"""
        if not HAS_PLAYWRIGHT:
            print("❌ Auto mode requires Playwright.")
            return []
        
        print(f"\n🔍 Discovering {count} diverse TikTok videos...")
        all_urls = []
        
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/96.0.4664.110 Safari/537.36",
                viewport={"width": 1920, "height": 1080}
            )
            
            sources = [
                {
                    'name': 'Trending',
                    'url': 'https://www.tiktok.com/explore',
                    'selector': '[data-e2e="explore-item"]'
                },
                {
                    'name': 'For You',
                    'url': 'https://www.tiktok.com/foryou',
                    'selector': '[data-e2e="recommend-list-item"]'
                },
                {
                    'name': 'Music',
                    'url': 'https://www.tiktok.com/music',
                    'selector': '[data-e2e="music-item"]'
                }
            ]
            
            # Try each source
            for source in sources:
                try:
                    print(f"🎯 Checking {source['name']} page...")
                    page = await context.new_page()
                    
                    await page.goto(source['url'], timeout=60000)
                    await asyncio.sleep(3)
                    
                    # Scroll to load content
                    for _ in range(2):
                        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                        await asyncio.sleep(2)
                    
                    # Extract video links
                    try:
                        video_elements = await page.query_selector_all('a[href*="/video/"]')
                        for element in video_elements:
                            href = await element.get_attribute("href")
                            if href and "/video/" in href:
                                if href.startswith("http"):
                                    full_url = href
                                else:
                                    full_url = f"https://www.tiktok.com{href}"
                                
                                # Check for duplicates
                                if not self.duplicate_tracker.is_duplicate(full_url):
                                    all_urls.append(full_url)
                                    print(f"✅ Found new video from {source['name']}")
                                else:
                                    print(f"⏭️ Skipping duplicate from {source['name']}")
                    
                    except Exception as e:
                        print(f"⚠️ Error extracting from {source['name']}: {e}")
                    
                    await page.close()
                    
                    # Add delay between sources
                    await asyncio.sleep(2)
                    
                except Exception as e:
                    print(f"⚠️ Could not access {source['name']}: {e}")
                    continue
            
            await browser.close()
        
        # Remove duplicates and shuffle for diversity
        unique_urls = list(dict.fromkeys(all_urls))
        random.shuffle(unique_urls)
        
        # Return requested count
        result = unique_urls[:count]
        print(f"✅ Found {len(result)} unique videos from {len(unique_urls)} total discovered")
        return result

    async def get_hashtag_videos(self, hashtag, count=3):
        """Get videos from a specific hashtag with extensive debugging"""
        if not HAS_PLAYWRIGHT:
            return []
        
        print(f"🏷️ Searching hashtag: #{hashtag}")
        print(f"🔍 Debug: Starting hashtag search with count={count}")
        hashtag_urls = []
        
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080}
            )
            page = await context.new_page()
            
            # Enable request/response logging for debugging
            page.on("response", lambda response: print(f"🌐 Response: {response.status} - {response.url}") if response.status != 200 else None)
            
            try:
                url = f"https://www.tiktok.com/tag/{hashtag}"
                print(f"📍 Navigating to: {url}")
                
                await page.goto(url, timeout=60000)
                print(f"✅ Page loaded successfully")
                
                # Wait for initial content
                await asyncio.sleep(5)
                print(f"⏳ Initial wait completed")
                
                # Check if we hit any blocks or redirects
                current_url = page.url
                print(f"🔗 Current URL after load: {current_url}")
                
                if current_url != url:
                    print(f"⚠️ URL changed! Original: {url}, Current: {current_url}")
                
                # Check page title
                title = await page.title()
                print(f"📄 Page title: {title}")
                
                # Check if content is loading
                print(f"🔍 Checking for content indicators...")
                
                # Multiple selectors to try
                selectors_to_try = [
                    'a[href*="/video/"]',  # Primary selector
                    '[data-e2e="challenge-item"]',  # Alternative
                    '.video-feed-item',  # Alternative
                    '[data-e2e="recommend-list-item"]',  # Alternative
                    'div[data-e2e="challenge-item"] a',  # More specific
                    '.tiktok-x6y88p-DivItemContainerV2',  # CSS class selector
                ]
                
                for selector in selectors_to_try:
                    elements = await page.query_selector_all(selector)
                    print(f"🎯 Selector '{selector}': Found {len(elements)} elements")
                
                # Try scrolling and wait more
                print(f"📜 Scrolling to load more content...")
                for i in range(5):  # Increased scroll attempts
                    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    await asyncio.sleep(3)  # Longer wait between scrolls
                    print(f"   Scroll {i+1}/5 completed")
                    
                    # Check if new content loaded
                    elements = await page.query_selector_all('a[href*="/video/"]')
                    print(f"   Video elements after scroll {i+1}: {len(elements)}")
                
                # Try getting the full page content for debugging
                print(f"🔍 Analyzing page content...")
                page_content = await page.content()
                
                # Check for common error indicators
                if "not available" in page_content.lower():
                    print(f"⚠️ Page indicates content not available")
                if "error" in page_content.lower():
                    print(f"⚠️ Page contains error messages")
                if len(page_content) < 10000:
                    print(f"⚠️ Page content seems too short ({len(page_content)} chars)")
                
                # Count occurrences of "/video/" in the page
                video_mentions = page_content.count("/video/")
                print(f"📊 Found {video_mentions} mentions of '/video/' in page content")
                
                # Try alternative extraction methods
                print(f"🔍 Trying multiple extraction methods...")
                
                # Method 1: Standard selector
                video_elements = await page.query_selector_all('a[href*="/video/"]')
                print(f"📱 Method 1 - Standard selector: {len(video_elements)} elements")
                
                # Method 2: JavaScript extraction
                try:
                    js_links = await page.evaluate('''
                        () => {
                            const links = Array.from(document.querySelectorAll('a'));
                            return links
                                .map(a => a.href)
                                .filter(href => href && href.includes('/video/'))
                                .slice(0, 20);
                        }
                    ''')
                    print(f"📱 Method 2 - JavaScript extraction: {len(js_links)} links")
                    for i, link in enumerate(js_links[:5]):
                        print(f"   Link {i+1}: {link}")
                except Exception as e:
                    print(f"⚠️ JavaScript extraction failed: {e}")
                
                # Method 3: Look for data attributes
                try:
                    data_elements = await page.query_selector_all('[data-e2e*="item"], [data-e2e*="video"]')
                    print(f"📱 Method 3 - Data attributes: {len(data_elements)} elements")
                except Exception as e:
                    print(f"⚠️ Data attribute search failed: {e}")
                
                # Process found video elements
                all_found_urls = []
                
                for i, element in enumerate(video_elements):
                    try:
                        href = await element.get_attribute("href")
                        if href and "/video/" in href:
                            if href.startswith("http"):
                                full_url = href
                            else:
                                full_url = f"https://www.tiktok.com{href}"
                            
                            all_found_urls.append(full_url)
                            print(f"🎬 Found video {i+1}: {full_url}")
                            
                            if not self.duplicate_tracker.is_duplicate(full_url):
                                hashtag_urls.append(full_url)
                                print(f"✅ Added new video {len(hashtag_urls)}")
                                if len(hashtag_urls) >= count:
                                    break
                            else:
                                print(f"⏭️ Skipping duplicate")
                    except Exception as e:
                        print(f"⚠️ Error processing element {i}: {e}")
                
                print(f"📊 Total URLs found: {len(all_found_urls)}")
                print(f"📊 New URLs (non-duplicates): {len(hashtag_urls)}")
                
                # If still no results, try alternative hashtag formats
                if len(hashtag_urls) == 0:
                    print(f"🔄 No results with standard format, trying alternatives...")
                    
                    # Save a screenshot for debugging
                    try:
                        screenshot_path = f"debug_hashtag_{hashtag}.png"
                        await page.screenshot(path=screenshot_path, full_page=True)
                        print(f"📸 Screenshot saved: {screenshot_path}")
                    except Exception as e:
                        print(f"⚠️ Could not save screenshot: {e}")
                    
                    # Try with URL encoding
                    import urllib.parse
                    encoded_hashtag = urllib.parse.quote(hashtag)
                    if encoded_hashtag != hashtag:
                        alt_url = f"https://www.tiktok.com/tag/{encoded_hashtag}"
                        print(f"🔄 Trying encoded URL: {alt_url}")
                        await page.goto(alt_url, timeout=30000)
                        await asyncio.sleep(3)
                        
                        alt_elements = await page.query_selector_all('a[href*="/video/"]')
                        print(f"📱 Encoded URL found: {len(alt_elements)} elements")
                    
                    # Try different URL formats
                    alternative_urls = [
                        f"https://www.tiktok.com/tag/{hashtag.lower()}",
                        f"https://www.tiktok.com/discover/{hashtag}",
                        f"https://www.tiktok.com/search?q=%23{hashtag}",
                    ]
                    
                    for alt_url in alternative_urls:
                        try:
                            print(f"🔄 Trying alternative URL: {alt_url}")
                            await page.goto(alt_url, timeout=30000)
                            await asyncio.sleep(3)
                            
                            alt_elements = await page.query_selector_all('a[href*="/video/"]')
                            print(f"📱 Alternative URL found: {len(alt_elements)} elements")
                            
                            if len(alt_elements) > 0:
                                print(f"✅ Found videos with alternative URL!")
                                # Process these elements
                                for element in alt_elements[:count]:
                                    try:
                                        href = await element.get_attribute("href")
                                        if href and "/video/" in href:
                                            if href.startswith("http"):
                                                full_url = href
                                            else:
                                                full_url = f"https://www.tiktok.com{href}"
                                            
                                            if not self.duplicate_tracker.is_duplicate(full_url):
                                                hashtag_urls.append(full_url)
                                                print(f"✅ Added from alternative URL: {full_url}")
                                                if len(hashtag_urls) >= count:
                                                    break
                                    except Exception as e:
                                        print(f"⚠️ Error processing alternative element: {e}")
                                break
                        except Exception as e:
                            print(f"⚠️ Alternative URL failed: {e}")
                
            except Exception as e:
                print(f"⚠️ Hashtag search error: {e}")
                import traceback
                print(f"🔍 Full error traceback:")
                traceback.print_exc()
            finally:
                await browser.close()
        
        print(f"✅ Found {len(hashtag_urls)} videos for #{hashtag}")
        if len(hashtag_urls) == 0:
            print(f"❌ No videos found - this could be due to:")
            print(f"   • TikTok blocking automated access")
            print(f"   • Hashtag doesn't exist or has no videos")
            print(f"   • Page structure has changed")
            print(f"   • Geographic restrictions")
            print(f"   • Rate limiting")
        
        return hashtag_urls

    def get_authenticated_service(self):
        """Authenticate with YouTube API"""
        if not os.path.exists(CLIENT_SECRETS_FILE):
            raise Exception(f"{CLIENT_SECRETS_FILE} not found!")
        
        flow = google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(
            CLIENT_SECRETS_FILE, SCOPES
        )
        credentials = flow.run_local_server(port=0)
        return build("youtube", "v3", credentials=credentials)

    def is_valid_tiktok_url(self, url):
        """Check if the provided URL is a valid TikTok URL."""
        tiktok_patterns = [
            r'https?://(?:www\.)?tiktok\.com/@[\w.-]+/video/\d+',
            r'https?://(?:vm|vt)\.tiktok\.com/[\w-]+',
            r'https?://(?:www\.)?tiktok\.com/t/[\w-]+',
        ]
        
        return any(re.match(pattern, url) for pattern in tiktok_patterns)

    def download_tiktok_video(self, url):
        """Download TikTok video using yt-dlp with fallback methods"""
        if not self.is_valid_tiktok_url(url):
            print(f"❌ Invalid TikTok URL: {url}")
            return None
        
        try:
            print(f"📥 Downloading TikTok video...")
            
            with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                # Extract info first
                try:
                    info = ydl.extract_info(url, download=False)
                    video_id = info.get('id', 'unknown')
                    title = info.get('title', 'Unknown Title')
                    uploader = info.get('uploader', 'Unknown')
                    description = info.get('description', '')
                    
                    print(f"🆔 Video ID: {video_id}")
                    print(f"📺 Title: {title}")
                    print(f"👤 Uploader: @{uploader}")
                    
                    # Store info for later use
                    self.video_info_cache[video_id] = {
                        'title': title,
                        'uploader': uploader,
                        'description': description,
                        'url': url
                    }
                    
                except Exception as e:
                    print(f"⚠️ Could not extract info: {e}")
                    video_id = 'unknown'
                
                # Download the video
                try:
                    ydl.download([url])
                    
                    # Find the downloaded file
                    video_file = None
                    info_file = None
                    
                    for file in self.download_folder.glob(f"{video_id}.*"):
                        if file.suffix in ['.mp4', '.webm', '.mkv', '.avi']:
                            video_file = file
                        elif file.suffix == '.info.json':
                            info_file = file
                    
                    if not video_file:
                        # Try to find any recent video file
                        video_files = list(self.download_folder.glob("*.mp4"))
                        if video_files:
                            video_file = max(video_files, key=lambda x: x.stat().st_mtime)
                    
                    if video_file and video_file.exists():
                        print(f"✅ Download successful: {video_file.name}")
                        return video_file, info_file
                    else:
                        print("❌ Video file not found after download")
                        return None
                        
                except yt_dlp.DownloadError as e:
                    error_msg = str(e)
                    if "Requested format is not available" in error_msg:
                        print("❌ Format not available. Trying fallback methods...")
                        return self.download_with_fallback(url)
                    else:
                        print(f"❌ Download failed: {e}")
                        return None
        
        except Exception as e:
            print(f"❌ Unexpected error: {e}")
            return None

    def download_with_fallback(self, url):
        """Try downloading with different format options"""
        fallback_formats = ['worst', 'mp4', 'best[height<=720]', 'best[height<=480]']
        
        for i, format_spec in enumerate(fallback_formats):
            try:
                print(f"🔄 Trying fallback method {i+1}: {format_spec}")
                
                temp_opts = self.ydl_opts.copy()
                temp_opts['format'] = format_spec
                
                with yt_dlp.YoutubeDL(temp_opts) as ydl:
                    ydl.download([url])
                    
                    # Find the downloaded file
                    video_files = list(self.download_folder.glob("*"))
                    video_files = [f for f in video_files if f.suffix in ['.mp4', '.webm', '.mkv', '.avi']]
                    
                    if video_files:
                        video_file = max(video_files, key=lambda x: x.stat().st_mtime)
                        info_file = video_file.with_suffix('.info.json')
                        if not info_file.exists():
                            info_file = None
                        
                        print(f"✅ Fallback successful: {video_file.name}")
                        return video_file, info_file
                        
            except Exception as e:
                print(f"❌ Fallback {i+1} failed: {e}")
                continue
        
        print("❌ All download methods failed")
        return None

    def get_video_metadata(self, video_file, info_file):
        """Extract metadata from downloaded files"""
        metadata = {
            'title': '',
            'uploader': '',
            'description': '',
            'tags': []
        }
        
        # Try to get from info file first
        if info_file and info_file.exists():
            try:
                with open(info_file, 'r', encoding='utf-8') as f:
                    info = json.load(f)
                    metadata['title'] = info.get('title', '')
                    metadata['uploader'] = info.get('uploader', '')
                    metadata['description'] = info.get('description', '')
                    metadata['tags'] = info.get('tags', [])
            except Exception as e:
                print(f"⚠️ Could not read info file: {e}")
        
        # Try from cache
        video_id = video_file.stem
        if video_id in self.video_info_cache:
            cached = self.video_info_cache[video_id]
            metadata['title'] = metadata['title'] or cached['title']
            metadata['uploader'] = metadata['uploader'] or cached['uploader']
            metadata['description'] = metadata['description'] or cached['description']
        
        # Fallback to filename
        if not metadata['title']:
            metadata['title'] = video_file.stem.replace('_', ' ')
        
        return metadata

    def upload_to_youtube(self, video_file, metadata):
        """Upload video to YouTube with enhanced metadata"""
        try:
            # Prepare title - prioritize actual video description/caption
            title = ""
            
            # First try the description (actual TikTok caption)
            if metadata['description'] and metadata['description'].strip():
                title = metadata['description'].strip()
            # Then try the title from metadata
            elif metadata['title'] and not metadata['title'].startswith('TikTok video #'):
                title = metadata['title'].strip()
            # Fallback to creative titles
            else:
                fallback_titles = [
                    "Amazing TikTok Video! 🔥",
                    "Viral TikTok Content ✨",
                    "Must Watch TikTok! 🎯",
                    "TikTok Gold 💎",
                    "This TikTok Hit Different 🚀",
                    "TikTok Vibes 🎵",
                    "Incredible TikTok Moment! ⚡",
                    "TikTok Magic ✨"
                ]
                title = random.choice(fallback_titles)
            
            # Clean up title - remove hashtags and extra spaces
            title = re.sub(r'#\w+', '', title)  # Remove hashtags
            title = ' '.join(title.split())  # Clean up spaces
            
            # Ensure title length is appropriate
            if len(title) > 100:
                title = title[:97] + "..."
            elif len(title) < 10:
                title = f"Amazing TikTok by @{metadata['uploader']}" if metadata['uploader'] else "Viral TikTok Content"
            
            # Enhanced description for YouTube
            description_parts = []
            
            # Add original TikTok caption if different from title
            if metadata['description'] and metadata['description'].strip() != title:
                description_parts.append(f"📝 Original Caption: {metadata['description']}")
            
            # Add creator credit
            if metadata['uploader']:
                description_parts.append(f"👤 Original Creator: @{metadata['uploader']}")
                description_parts.append(f"🔗 Follow them on TikTok!")
            
            # Add engagement text
            description_parts.extend([
                "",
                "🎵 From TikTok to YouTube - bringing you the best viral content!",
                "👍 Like if you enjoyed this video!",
                "🔔 Subscribe for more viral TikToks!",
                "",
                "#TikTok #Shorts #Viral #Trending"
            ])
            
            description = "\n".join(description_parts)
            
            # Enhanced tags based on content
            tags = ["TikTok", "Shorts", "Viral", "Trending"]
            
            # Add creator tag
            if metadata['uploader']:
                clean_uploader = re.sub(r'[^a-zA-Z0-9]', '', metadata['uploader'])
                if clean_uploader:
                    tags.append(clean_uploader)
            
            # Add content-based tags from description
            if metadata['description']:
                desc_lower = metadata['description'].lower()
                content_tags = []
                
                # Common TikTok content categories
                if any(word in desc_lower for word in ['dance', 'dancing', 'choreography']):
                    content_tags.append('Dance')
                if any(word in desc_lower for word in ['funny', 'comedy', 'laugh', 'humor']):
                    content_tags.append('Comedy')
                if any(word in desc_lower for word in ['food', 'recipe', 'cooking', 'eating']):
                    content_tags.append('Food')
                if any(word in desc_lower for word in ['makeup', 'beauty', 'skincare']):
                    content_tags.append('Beauty')
                if any(word in desc_lower for word in ['workout', 'fitness', 'exercise', 'gym']):
                    content_tags.append('Fitness')
                if any(word in desc_lower for word in ['pet', 'dog', 'cat', 'animal']):
                    content_tags.append('Pets')
                if any(word in desc_lower for word in ['music', 'song', 'singing']):
                    content_tags.append('Music')
                
                tags.extend(content_tags)
            
            # Add original metadata tags if available
            if metadata['tags']:
                tags.extend(metadata['tags'][:3])  # Add a few original tags
            
            # Remove duplicates and limit to 10 tags
            tags = list(dict.fromkeys(tags))[:10]
            
            body = {
                "snippet": {
                    "title": title,
                    "description": description,
                    "tags": tags,
                    "categoryId": "22",  # People & Blogs
                },
                "status": {
                    "privacyStatus": "public",
                    "selfDeclaredMadeForKids": False,
                },
            }
            
            print(f"\n🚀 Uploading to YouTube...")
            print(f"📺 Title: {title}")
            print(f"👤 Original Creator: @{metadata['uploader']}")
            print(f"📝 Description Preview: {metadata['description'][:50]}..." if metadata['description'] else "📝 No original caption")
            print(f"🏷️ Tags: {', '.join(tags)}")
            
            media = MediaFileUpload(str(video_file), chunksize=-1, resumable=True)
            request = self.youtube.videos().insert(part="snippet,status", body=body, media_body=media)
            
            response = None
            while response is None:
                status, response = request.next_chunk()
                if status:
                    progress = int(status.progress() * 100)
                    print(f"\r🚀 Upload progress: {progress}%", end='', flush=True)
            
            print()  # New line
            video_id = response["id"]
            print(f"✅ Upload successful!")
            print(f"🎬 YouTube Video ID: {video_id}")
            print(f"🔗 Watch at: https://youtube.com/watch?v={video_id}")
            
            return video_id
            
        except Exception as e:
            print(f"❌ Upload failed: {e}")
            return None

    def cleanup_files(self, video_file, info_file):
        """Clean up downloaded files"""
        try:
            if video_file and video_file.exists():
                video_file.unlink()
                print(f"🗑️ Cleaned up: {video_file.name}")
            
            if info_file and info_file.exists():
                info_file.unlink()
                print(f"🗑️ Cleaned up: {info_file.name}")
                
        except Exception as e:
            print(f"⚠️ Cleanup error: {e}")

    def process_url(self, tiktok_url):
        """Process a single TikTok URL"""
        if not self.is_valid_tiktok_url(tiktok_url):
            print("❌ Invalid TikTok URL")
            return False
        
        # Check for duplicates
        if self.duplicate_tracker.is_duplicate(tiktok_url):
            print("⏭️ Video already processed recently - skipping")
            return False
        
        video_file = None
        info_file = None
        
        try:
            # Download video
            result = self.download_tiktok_video(tiktok_url)
            if not result:
                print("❌ Download failed")
                return False
            
            video_file, info_file = result
            
            # Get metadata
            metadata = self.get_video_metadata(video_file, info_file)
            
            # Upload to YouTube
            video_id = self.upload_to_youtube(video_file, metadata)
            
            if video_id:
                # Mark as processed
                self.duplicate_tracker.mark_processed(
                    tiktok_url,
                    metadata.get('title', ''),
                    metadata.get('uploader', '')
                )
                
                print("🎉 Process completed successfully!")
                
                # Clean up files after successful upload
                self.cleanup_files(video_file, info_file)
                
                return True
            else:
                print("❌ Upload failed")
                return False
                
        except Exception as e:
            print(f"❌ Error processing URL: {e}")
            return False

    async def auto_mode(self, count=5, source="diverse"):
        """Automatically process videos with various source options"""
        if not HAS_PLAYWRIGHT:
            print("❌ Auto mode requires Playwright.")
            return
        
        if source == "diverse":
            urls = await self.get_diverse_tiktoks(count)
        elif source.startswith("hashtag:"):
            hashtag = source.split(":", 1)[1]
            urls = await self.get_hashtag_videos(hashtag, count)
        else:
            urls = await self.get_diverse_tiktoks(count)
        
        if not urls:
            print("❌ No new videos found")
            return
        
        print(f"\n🚀 Starting automatic processing of {len(urls)} videos...")
        successful = 0
        
        for i, url in enumerate(urls, 1):
            print(f"\n{'='*50}")
            print(f"🔗 Processing video {i}/{len(urls)}")
            print(f"📝 URL: {url}")
            
            success = self.process_url(url)
            if success:
                successful += 1
                print(f"✅ Successfully processed video {i}")
            else:
                print(f"❌ Failed to process video {i}")
            
            # Add delay between processing (unless last video)
            if i < len(urls):
                delay = random.randint(30, 90)
                print(f"⏳ Waiting {delay} seconds before next video...")
                time.sleep(delay)
        
        print(f"\n🎉 Auto mode completed! {successful}/{len(urls)} videos processed successfully")

    def show_stats(self):
        """Show processing statistics"""
        total, recent = self.duplicate_tracker.get_stats()
        print(f"\n📊 PROCESSING STATISTICS")
        print(f"Total videos processed: {total}")
        print(f"Videos in last 7 days: {recent}")
        print(f"Duplicates prevented: {len([v for v in self.duplicate_tracker.processed_videos.values() if datetime.fromisoformat(v['processed_date']) > datetime.now() - timedelta(days=1)])}")

    def run(self):
        """Main interactive loop"""
        print("\n" + "=" * 60)
        print("🎯 READY! Enhanced with duplicate prevention!")
        print("💡 Commands:")
        print("   • Enter TikTok URL - Process single video")
        print("   • 'auto' - Process diverse trending videos")
        print("   • 'hashtag:dance' - Process videos from #dance")
        print("   • 'stats' - Show processing statistics")
        print("   • 'quit' - Exit")
        print("=" * 60)
        
        while True:
            try:
                print("\n" + "-" * 40)
                user_input = input("🔍 Enter command: ").strip()
                
                if user_input.lower() in ['quit', 'exit', 'q']:
                    print("👋 Goodbye!")
                    break
                
                if user_input.lower() == 'stats':
                    self.show_stats()
                    continue
                
                if user_input.lower() == 'auto':
                    try:
                        count = int(input("How many videos to process? (1-10): ") or 3)
                        count = max(1, min(count, 10))
                        asyncio.run(self.auto_mode(count))
                    except ValueError:
                        print("⚠️ Please enter a valid number")
                    continue
                
                if user_input.lower().startswith('hashtag:'):
                    hashtag = user_input.split(':', 1)[1].strip()
                    if hashtag:
                        try:
                            count = int(input(f"How many #{hashtag} videos to process? (1-10): ") or 3)
                            count = max(1, min(count, 10))
                            asyncio.run(self.auto_mode(count, f"hashtag:{hashtag}"))
                        except ValueError:
                            print("⚠️ Please enter a valid number")
                    else:
                        print("⚠️ Please specify a hashtag (e.g., 'hashtag:dance')")
                    continue
                
                if not user_input:
                    print("⚠️ Please enter a URL or command")
                    continue
                
                if not self.is_valid_tiktok_url(user_input):
                    print("❌ Invalid TikTok URL or command")
                    continue
                
                print(f"\n🎬 Processing: {user_input}")
                success = self.process_url(user_input)
                
                if success:
                    print("✅ Ready for next URL!")
                else:
                    print("❌ Failed - try another URL")
                
                # Small delay between processes
                time.sleep(1)
                
            except KeyboardInterrupt:
                print("\n\n👋 Interrupted by user. Goodbye!")
                break
            except Exception as e:
                print(f"❌ Unexpected error: {e}")
                continue

def main():
    """Initialize and run the bot"""
    try:
        bot = EnhancedTikTokYouTubeBot()
        bot.run()
    except Exception as e:
        print(f"❌ Failed to start bot: {e}")

if __name__ == "__main__":
    main()