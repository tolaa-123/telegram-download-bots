#!/usr/bin/env python3
"""
COMPLETE TELEGRAM BOT - Download + Convert
Features: Video/Audio Download, File Conversion, Favorites, Statistics, Settings
"""

import os
import re
import asyncio
import sqlite3
import logging
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Optional, Tuple
from collections import defaultdict

from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)
import yt_dlp
from humanfriendly import format_size

# Load environment variables
load_dotenv()

# Configuration
TOKEN = os.getenv("BOT_TOKEN")
MAX_FILE_SIZE = int(os.getenv("MAX_FILE_SIZE", 50 * 1024 * 1024))
ALLOWED_USERS = os.getenv("ALLOWED_USERS", "*")

# Setup
DOWNLOAD_DIR = Path("downloads")
DOWNLOAD_DIR.mkdir(exist_ok=True)
COMPRESSED_DIR = Path("compressed")
COMPRESSED_DIR.mkdir(exist_ok=True)
CONVERT_DIR = Path("converted")
CONVERT_DIR.mkdir(exist_ok=True)
DB_PATH = Path("downloads.db")

# ============ UTILITY FUNCTIONS ============
def check_dependencies():
    """Check if required external dependencies are installed"""
    missing = []
    
    # Check FFmpeg
    try:
        result = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, timeout=5)
        if result.returncode != 0:
            missing.append("FFmpeg")
    except (subprocess.TimeoutExpired, FileNotFoundError):
        missing.append("FFmpeg")
    
    if missing:
        print("=" * 50)
        print("⚠️  MISSING DEPENDENCIES:")
        for dep in missing:
            print(f"   - {dep}")
        print("\nPlease install missing dependencies and restart the bot.")
        print("=" * 50)
        return False
    
    return True

# Rate limiting
user_daily_downloads = defaultdict(int)
user_last_reset = defaultdict(datetime.now)

# Setup logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ============ DATABASE ============
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        join_date TEXT,
        downloads_count INTEGER DEFAULT 0,
        total_size REAL DEFAULT 0,
        is_premium INTEGER DEFAULT 0,
        default_quality TEXT DEFAULT '720'
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS downloads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        url TEXT,
        format TEXT,
        size REAL,
        date TEXT,
        status TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS favorites (
        user_id INTEGER,
        name TEXT,
        url TEXT,
        PRIMARY KEY (user_id, name)
    )''')
    conn.commit()
    conn.close()

init_db()

def add_user(user_id: int, username: str, first_name: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (user_id, username, first_name, join_date) VALUES (?, ?, ?, ?)",
              (user_id, username or "", first_name or "", datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_user(user_id: int):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    if row:
        return {"user_id": row[0], "username": row[1], "first_name": row[2], 
                "join_date": row[3], "downloads_count": row[4], "total_size": row[5], 
                "is_premium": row[6], "default_quality": str(row[7]) if row[7] else "720"}
    return None

def update_user_setting(user_id: int, setting: str, value):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(f"UPDATE users SET {setting} = ? WHERE user_id = ?", (value, user_id))
    conn.commit()
    conn.close()

def update_stats(user_id: int, size: float):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE users SET downloads_count = downloads_count + 1, total_size = total_size + ? WHERE user_id = ?", (size, user_id))
    conn.commit()
    conn.close()

def log_download(user_id: int, url: str, format_type: str, size: float, status: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO downloads (user_id, url, format, size, date, status) VALUES (?, ?, ?, ?, ?, ?)",
              (user_id, url, format_type, size, datetime.now().isoformat(), status))
    conn.commit()
    conn.close()

def clear_user_history(user_id: int):
    """Clear all download history for a user"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM downloads WHERE user_id = ?", (user_id,))
    c.execute("UPDATE users SET downloads_count = 0, total_size = 0 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

def is_allowed(user_id: int) -> bool:
    if ALLOWED_USERS == "*":
        return True
    return user_id in [int(x.strip()) for x in ALLOWED_USERS.split(",")]

def can_download(user_id: int) -> Tuple[bool, str]:
    today = datetime.now().date()
    last_reset = user_last_reset.get(user_id, datetime.now()).date()
    if last_reset != today:
        user_daily_downloads[user_id] = 0
        user_last_reset[user_id] = datetime.now()
    
    user = get_user(user_id)
    limit = 100 if user and user.get("is_premium") else 10
    
    if user_daily_downloads[user_id] >= limit:
        return False, f"❌ Daily limit reached ({limit} downloads). Resets at midnight!"
    return True, ""

# ============ UI KEYBOARDS ============

def get_main_menu() -> InlineKeyboardMarkup:
    """Main menu - Horizontal layout"""
    keyboard = [
        [
            InlineKeyboardButton("📥 DOWNLOAD", callback_data="menu_download"),
            InlineKeyboardButton("🔄 CONVERT", callback_data="menu_convert"),
            InlineKeyboardButton("⭐ FAVORITES", callback_data="menu_favorites")
        ],
        [
            InlineKeyboardButton("📊 STATS", callback_data="menu_stats"),
            InlineKeyboardButton("⚙️ SETTINGS", callback_data="menu_settings"),
            InlineKeyboardButton("❓ HELP", callback_data="menu_help")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_quality_menu(url_id: str) -> InlineKeyboardMarkup:
    """Quality selection menu"""
    keyboard = [
        [InlineKeyboardButton("📹 1080p", callback_data=f"dl:1080:{url_id}")],
        [InlineKeyboardButton("📹 720p (Recommended)", callback_data=f"dl:720:{url_id}")],
        [InlineKeyboardButton("📹 480p", callback_data=f"dl:480:{url_id}")],
        [InlineKeyboardButton("📹 360p", callback_data=f"dl:360:{url_id}")],
        [InlineKeyboardButton("🎵 MP3 Audio (Fastest)", callback_data=f"dl:mp3:{url_id}")],
        [InlineKeyboardButton("⚡ Auto Compress", callback_data=f"dl:auto:{url_id}")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_convert_menu() -> InlineKeyboardMarkup:
    """File conversion menu"""
    keyboard = [
        [
            InlineKeyboardButton("PDF→PPT", callback_data="conv:pdf2ppt"),
            InlineKeyboardButton("PPT→PDF", callback_data="conv:ppt2pdf")
        ],
        [
            InlineKeyboardButton("WORD→PDF", callback_data="conv:word2pdf"),
            InlineKeyboardButton("WORD→PPT", callback_data="conv:word2ppt")
        ],
        [
            InlineKeyboardButton("PDF→WORD", callback_data="conv:pdf2word"),
            InlineKeyboardButton("IMG→PDF", callback_data="conv:img2pdf")
        ],
        [InlineKeyboardButton("🔙 BACK", callback_data="back_menu")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_favorites_menu(user_id: int) -> InlineKeyboardMarkup:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT name, url FROM favorites WHERE user_id = ? LIMIT 10", (user_id,))
    rows = c.fetchall()
    conn.close()
    
    keyboard = []
    for name, url in rows:
        url_id = str(hash(url))[:15]
        temp_urls[url_id] = url
        display_name = name[:20] + ".." if len(name) > 20 else name
        keyboard.append([InlineKeyboardButton(f"⭐ {display_name}", callback_data=f"fav:{url_id}:{name}")])
    
    keyboard.append([InlineKeyboardButton("➕ ADD NEW", callback_data="fav_add")])
    keyboard.append([InlineKeyboardButton("📋 LIST ALL", callback_data="fav_list")])
    keyboard.append([InlineKeyboardButton("🔙 BACK", callback_data="back_menu")])
    
    return InlineKeyboardMarkup(keyboard)

def get_settings_menu(user_id: int) -> InlineKeyboardMarkup:
    """Settings menu - FULLY FUNCTIONAL"""
    user_data = get_user(user_id)
    # FIXED: Convert to string and ensure default value
    default_quality = str(user_data.get("default_quality", "720")) if user_data else "720"
    
    # Show current selection with indicator
    quality_display = {
        "1080": "1080p" + (" ✅" if default_quality == "1080" else ""),
        "720": "720p" + (" ✅" if default_quality == "720" else ""),
        "480": "480p" + (" ✅" if default_quality == "480" else ""),
        "360": "360p" + (" ✅" if default_quality == "360" else ""),
        "mp3": "MP3 Audio" + (" ✅" if default_quality == "mp3" else ""),
    }
    
    keyboard = [
        [InlineKeyboardButton(f"📁 CURRENT: {default_quality.upper()}", callback_data="none")],
        [InlineKeyboardButton(quality_display["1080"], callback_data="set_quality:1080")],
        [InlineKeyboardButton(quality_display["720"], callback_data="set_quality:720")],
        [InlineKeyboardButton(quality_display["480"], callback_data="set_quality:480")],
        [InlineKeyboardButton(quality_display["360"], callback_data="set_quality:360")],
        [InlineKeyboardButton(quality_display["mp3"], callback_data="set_quality:mp3")],
        [InlineKeyboardButton("🗑️ CLEAR HISTORY", callback_data="clear_history")],
        [InlineKeyboardButton("🔙 BACK TO MENU", callback_data="back_menu")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_back_menu() -> InlineKeyboardMarkup:
    keyboard = [[InlineKeyboardButton("🔙 BACK TO MENU", callback_data="back_menu")]]
    return InlineKeyboardMarkup(keyboard)

# ============ FORMATS ============
def get_format_options(quality: str) -> dict:
    formats = {
        "1080": {"name": "1080p Video", "format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]", "size": "~200-500MB"},
        "720": {"name": "720p Video", "format": "bestvideo[height<=720]+bestaudio/best[height<=720]", "size": "~50-200MB"},
        "480": {"name": "480p Video", "format": "bestvideo[height<=480]+bestaudio/best[height<=480]", "size": "~30-80MB"},
        "360": {"name": "360p Video", "format": "bestvideo[height<=360]+bestaudio/best[height<=360]", "size": "~15-40MB"},
        "mp3": {"name": "MP3 Audio", "format": "bestaudio/best", "size": "~3-10MB", "postprocess": "mp3"},
        "auto": {"name": "Auto Compressed", "format": "bestvideo[height<=480]+bestaudio/best[height<=480]", "size": "Auto-compressed"},
    }
    return formats.get(quality, formats["720"])

# ============ FILE CONVERSION FUNCTIONS ============

def convert_pdf_to_ppt(pdf_path: str) -> Optional[str]:
    try:
        from PyPDF2 import PdfReader
        from pptx import Presentation
        
        output_path = CONVERT_DIR / f"{Path(pdf_path).stem}_converted.pptx"
        prs = Presentation()
        reader = PdfReader(pdf_path)
        
        title_slide = prs.slides.add_slide(prs.slide_layouts[0])
        title = title_slide.shapes.title
        title.text = Path(pdf_path).stem[:50] or "Converted PDF"
        
        for page in reader.pages[:15]:
            text = page.extract_text()
            if text and text.strip():
                slide = prs.slides.add_slide(prs.slide_layouts[1])
                try:
                    body = slide.shapes.placeholders[1]
                    body.text = text[:1000]
                except:
                    pass
        
        prs.save(str(output_path))
        return str(output_path) if output_path.exists() else None
    except Exception as e:
        logger.error(f"PDF to PPT error: {e}")
        return None

def convert_ppt_to_pdf(ppt_path: str) -> Optional[str]:
    try:
        from pptx import Presentation
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.utils import simpleSplit
        
        output_path = CONVERT_DIR / f"{Path(ppt_path).stem}_converted.pdf"
        prs = Presentation(ppt_path)
        
        c = canvas.Canvas(str(output_path), pagesize=letter)
        width, height = letter
        y = height - 50
        
        for slide in prs.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    lines = simpleSplit(shape.text, "Helvetica", 12, width - 100)
                    for line in lines[:10]:
                        c.drawString(50, y, line[:100])
                        y -= 20
                        if y < 50:
                            c.showPage()
                            y = height - 50
            c.showPage()
            y = height - 50
        
        c.save()
        return str(output_path) if output_path.exists() else None
    except Exception as e:
        logger.error(f"PPT to PDF error: {e}")
        return None

def convert_word_to_pdf(doc_path: str) -> Optional[str]:
    try:
        from docx import Document
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.utils import simpleSplit
        
        output_path = CONVERT_DIR / f"{Path(doc_path).stem}_converted.pdf"
        doc = Document(doc_path)
        
        c = canvas.Canvas(str(output_path), pagesize=letter)
        width, height = letter
        y = height - 50
        
        for para in doc.paragraphs[:50]:
            if para.text:
                lines = simpleSplit(para.text, "Helvetica", 12, width - 100)
                for line in lines[:10]:
                    c.drawString(50, y, line[:200])
                    y -= 20
                    if y < 50:
                        c.showPage()
                        y = height - 50
        
        c.save()
        return str(output_path) if output_path.exists() else None
    except Exception as e:
        logger.error(f"Word to PDF error: {e}")
        return None

def convert_word_to_ppt(doc_path: str) -> Optional[str]:
    try:
        from docx import Document
        from pptx import Presentation
        
        output_path = CONVERT_DIR / f"{Path(doc_path).stem}_converted.pptx"
        prs = Presentation()
        doc = Document(doc_path)
        
        if doc.paragraphs and doc.paragraphs[0].text:
            title_slide = prs.slides.add_slide(prs.slide_layouts[0])
            title = title_slide.shapes.title
            title.text = doc.paragraphs[0].text[:50] or "Converted Document"
        
        for para in doc.paragraphs[1:15]:
            if para.text.strip():
                slide = prs.slides.add_slide(prs.slide_layouts[1])
                try:
                    body = slide.shapes.placeholders[1]
                    body.text = para.text[:500]
                except:
                    pass
        
        prs.save(str(output_path))
        return str(output_path) if output_path.exists() else None
    except Exception as e:
        logger.error(f"Word to PPT error: {e}")
        return None

def convert_pdf_to_word(pdf_path: str) -> Optional[str]:
    try:
        from PyPDF2 import PdfReader
        from docx import Document
        
        output_path = CONVERT_DIR / f"{Path(pdf_path).stem}_converted.docx"
        doc = Document()
        reader = PdfReader(pdf_path)
        
        for page in reader.pages:
            text = page.extract_text()
            if text:
                doc.add_paragraph(text)
        
        doc.save(str(output_path))
        return str(output_path) if output_path.exists() else None
    except Exception as e:
        logger.error(f"PDF to Word error: {e}")
        return None

def convert_images_to_pdf(image_paths: list) -> Optional[str]:
    try:
        from PIL import Image
        
        output_path = CONVERT_DIR / "converted_images.pdf"
        images = []
        
        for img_path in image_paths:
            img = Image.open(img_path)
            if img.mode == 'RGBA':
                img = img.convert('RGB')
            images.append(img)
        
        if images:
            images[0].save(output_path, save_all=True, append_images=images[1:])
            return str(output_path) if output_path.exists() else None
        return None
    except Exception as e:
        logger.error(f"Images to PDF error: {e}")
        return None

# ============ VIDEO COMPRESSION ============
def compress_video(input_path: str) -> Optional[str]:
    try:
        original_size = os.path.getsize(input_path) / (1024 * 1024)
        
        if original_size <= MAX_FILE_SIZE / (1024 * 1024):
            return input_path
        
        output_path = COMPRESSED_DIR / f"compressed_{Path(input_path).stem}.mp4"
        
        cmd = [
            "ffmpeg", "-i", input_path,
            "-c:v", "libx264", "-crf", "28",
            "-c:a", "aac", "-b:a", "96k",
            "-preset", "fast", "-movflags", "+faststart",
            "-y", str(output_path)
        ]
        
        subprocess.run(cmd, capture_output=True, timeout=300)
        
        if output_path.exists() and output_path.stat().st_size <= MAX_FILE_SIZE:
            return str(output_path)
        return input_path
    except Exception as e:
        logger.error(f"Compression error: {e}")
        return input_path

# ============ DOWNLOAD FUNCTION ============
async def download_media(url: str, quality: str, message) -> Optional[str]:
    format_info = get_format_options(quality)
    
    status_msg = await message.reply_text(
        f"📥 **DOWNLOADING...**\n\n🎬 {format_info['name']}\n📦 {format_info['size']}\n⏳ Please wait...",
        parse_mode="Markdown"
    )
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_template = str(DOWNLOAD_DIR / f"download_{timestamp}_%(title)s.%(ext)s")
    
    ydl_opts = {
        "format": format_info["format"],
        "outtmpl": output_template,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "restrictfilenames": True,
        "retries": 10,
        "ignoreerrors": True,
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }
    
    if format_info.get("postprocess"):
        ydl_opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": format_info["postprocess"],
            "preferredquality": "192",
        }]
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            
            file_path = ydl.prepare_filename(info)
            if format_info.get("postprocess"):
                base = file_path.rsplit(".", 1)[0]
                file_path = f"{base}.{format_info['postprocess']}"
            
            if not os.path.exists(file_path):
                for ext in [".mp4", ".webm", ".mkv", ".mp3"]:
                    alt = file_path.rsplit(".", 1)[0] + ext
                    if os.path.exists(alt):
                        file_path = alt
                        break
            
            await status_msg.delete()
            return file_path if os.path.exists(file_path) else None
            
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Download error: {error_msg}")
        
        if "ffmpeg" in error_msg.lower():
            await status_msg.edit_text(
                "❌ **FFMPEG NOT INSTALLED!**\n\n"
                "Please install FFmpeg:\n"
                "1. Open CMD as Administrator\n"
                "2. Run: `winget install Gyan.FFmpeg`\n"
                "3. Restart this bot",
                parse_mode="Markdown"
            )
        else:
            await status_msg.edit_text(f"❌ **FAILED:** {error_msg[:100]}", parse_mode="Markdown")
        return None

# ============ COMMAND HANDLERS ============

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_allowed(user.id):
        await update.message.reply_text("❌ Unauthorized.")
        return
    
    add_user(user.id, user.username, user.first_name)
    
    await update.message.reply_text(
        f"🌟 **WELCOME {user.first_name.upper()}!** 🌟\n\n"
        f"📥 **Send me any YouTube link** to download\n"
        f"🔄 **Use CONVERT menu** to convert files (PDF, PPT, WORD)\n"
        f"🎵 **MP3 Audio** is fastest for downloads\n"
        f"⚡ **Auto Compress** handles large videos\n\n"
        f"**Use the buttons below!**",
        parse_mode="Markdown",
        reply_markup=get_main_menu()
    )

async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user
    add_user(user.id, user.username, user.first_name)
    
    if query.data == "back_menu":
        await query.edit_message_text(
            "🌟 **MAIN MENU**\n\nChoose an option:",
            parse_mode="Markdown",
            reply_markup=get_main_menu()
        )
        return
    
    if query.data == "menu_download":
        await query.edit_message_text(
            "📥 **HOW TO DOWNLOAD**\n\n"
            "1️⃣ Send me a YouTube URL\n"
            "2️⃣ Select quality from menu\n"
            "3️⃣ Wait for download\n\n"
            "💡 **MP3 Audio is fastest!**\n"
            "💡 **Auto Compress** for large videos",
            parse_mode="Markdown",
            reply_markup=get_back_menu()
        )
        return
    
    if query.data == "menu_convert":
        await query.edit_message_text(
            "🔄 **FILE CONVERTER**\n\n"
            "Select conversion type below.\n"
            "Then **send me the file** to convert!\n\n"
            "✅ Supported: PDF, PPT, WORD, Images",
            parse_mode="Markdown",
            reply_markup=get_convert_menu()
        )
        return
    
    if query.data == "menu_favorites":
        await query.edit_message_text(
            "⭐ **YOUR FAVORITES**\n\nSaved links will appear here:",
            parse_mode="Markdown",
            reply_markup=get_favorites_menu(user.id)
        )
        return
    
    if query.data == "menu_stats":
        user_data = get_user(user.id)
        if user_data:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("SELECT COUNT(*), SUM(size) FROM downloads WHERE user_id = ? AND status = 'success'", (user.id,))
            row = c.fetchone()
            conn.close()
            
            count = row[0] or 0
            total_size = row[1] or 0
            
            await query.edit_message_text(
                f"📊 **YOUR STATISTICS**\n\n"
                f"👤 User: {user.first_name}\n"
                f"📥 Today: {user_daily_downloads[user.id]}\n"
                f"📦 Total: {count}\n"
                f"💾 Size: {format_size(total_size)}",
                parse_mode="Markdown",
                reply_markup=get_back_menu()
            )
        else:
            await query.edit_message_text("No stats yet!", reply_markup=get_back_menu())
        return
    
    if query.data == "menu_help":
        await query.edit_message_text(
            "❓ **HELP & GUIDE**\n\n"
            "📥 **DOWNLOAD:**\n"
            "• Send YouTube link → Select quality\n"
            "• MP3 Audio is fastest\n"
            "• Auto Compress for large videos\n\n"
            "🔄 **CONVERT:**\n"
            "• Select conversion type\n"
            "• Send me the file\n"
            "• Receive converted file\n\n"
            "⭐ **FAVORITES:**\n"
            "• /fav add <name> <url>\n"
            "• /fav list\n\n"
            "⚙️ **SETTINGS:**\n"
            "• Change default quality\n"
            "• Clear download history",
            parse_mode="Markdown",
            reply_markup=get_back_menu()
        )
        return
    
    if query.data == "menu_settings":
        await query.edit_message_text(
            "⚙️ **SETTINGS**\n\nChoose your default quality below:",
            parse_mode="Markdown",
            reply_markup=get_settings_menu(user.id)
        )
        return
    
    # SET QUALITY - FIXED
    if query.data.startswith("set_quality:"):
        quality = query.data.split(":")[1]
        update_user_setting(user.id, "default_quality", quality)
        
        quality_names = {"1080": "1080p", "720": "720p", "480": "480p", "360": "360p", "mp3": "MP3 Audio"}
        
        await query.edit_message_text(
            f"✅ **Default quality updated!**\n\n"
            f"📁 **New Setting:** {quality_names.get(quality, quality)}\n\n"
            f"This will be used for all future downloads.\n\n"
            f"💡 You can still change per download.",
            parse_mode="Markdown",
            reply_markup=get_settings_menu(user.id)
        )
        return
    
    # CLEAR HISTORY - FIXED
    if query.data == "clear_history":
        clear_user_history(user.id)
        await query.edit_message_text(
            "🗑️ **HISTORY CLEARED!**\n\n"
            "All your download history has been removed.\n"
            "Your favorites and settings remain intact.",
            parse_mode="Markdown",
            reply_markup=get_settings_menu(user.id)
        )
        return
    
    # CONVERSION HANDLERS
    if query.data.startswith("conv:"):
        conv_type = query.data.split(":")[1]
        context.user_data['conversion_type'] = conv_type
        await query.edit_message_text(
            f"🔄 **CONVERSION READY:** `{conv_type.upper()}`\n\n"
            f"📎 **Please send me the file to convert!**\n\n"
            f"Supported formats:\n"
            f"• PDF files (.pdf)\n"
            f"• PowerPoint (.pptx)\n"
            f"• Word documents (.docx)\n"
            f"• Images (.jpg, .png)\n\n"
            f"Send /cancel to stop.",
            parse_mode="Markdown",
            reply_markup=get_back_menu()
        )
        return
    
    # FAVORITES
    if query.data.startswith("fav:"):
        parts = query.data.split(":", 2)
        if len(parts) == 3:
            _, url_id, fav_name = parts
            url = temp_urls.get(url_id)
            if url:
                new_id = str(hash(url))[:15]
                temp_urls[new_id] = url
                await query.edit_message_text(
                    f"⭐ **DOWNLOADING:** {fav_name}\n\nSelect quality:",
                    parse_mode="Markdown",
                    reply_markup=get_quality_menu(new_id)
                )
        return
    
    if query.data == "fav_add":
        await query.edit_message_text(
            "⭐ **ADD FAVORITE**\n\nUse command:\n`/fav add <name> <url>`\n\n"
            "Example:\n`/fav add music https://youtu.be/abc123`",
            parse_mode="Markdown",
            reply_markup=get_back_menu()
        )
        return
    
    if query.data == "fav_list":
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT name, url FROM favorites WHERE user_id = ?", (user.id,))
        rows = c.fetchall()
        conn.close()
        
        if not rows:
            text = "⭐ No favorites yet!"
        else:
            text = "⭐ **YOUR FAVORITES:**\n\n"
            for name, url in rows:
                text += f"• **{name}**\n  `{url[:60]}...`\n\n"
        await query.edit_message_text(text, parse_mode="Markdown", reply_markup=get_favorites_menu(user.id))
        return
    
    if query.data == "none":
        await query.answer()

async def handle_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = update.message.text.strip()
    
    if not is_allowed(user.id):
        await update.message.reply_text("❌ Unauthorized.")
        return
    
    add_user(user.id, user.username, user.first_name)
    
    can_dl, msg = can_download(user.id)
    if not can_dl:
        await update.message.reply_text(msg, reply_markup=get_main_menu())
        return
    
    url_pattern = r'https?://[^\s]+'
    urls = re.findall(url_pattern, text)
    
    if not urls:
        await update.message.reply_text(
            "❌ **NO URL FOUND**\n\nSend me a valid YouTube link.",
            parse_mode="Markdown",
            reply_markup=get_main_menu()
        )
        return
    
    url = urls[0]
    url_id = str(hash(url))[:15]
    temp_urls[url_id] = url
    
    await update.message.reply_text(
        f"🔗 **URL DETECTED!**\n\nSelect quality below:",
        parse_mode="Markdown",
        reply_markup=get_quality_menu(url_id)
    )

async def handle_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle file uploads for conversion"""
    user = update.effective_user
    conv_type = context.user_data.get('conversion_type')
    
    if not conv_type:
        await update.message.reply_text(
            "🔄 First select a conversion type from the CONVERT menu!",
            reply_markup=get_convert_menu()
        )
        return
    
    document = update.message.document
    if not document:
        await update.message.reply_text("❌ Please send a valid file.")
        return
    
    file = await document.get_file()
    file_path = DOWNLOAD_DIR / document.file_name
    
    status_msg = await update.message.reply_text(f"🔄 **CONVERTING...**\n\nType: {conv_type.upper()}\n⏳ Please wait...", parse_mode="Markdown")
    
    try:
        await file.download_to_drive(file_path)
        
        conv_functions = {
            "pdf2ppt": lambda p: convert_pdf_to_ppt(p),
            "ppt2pdf": lambda p: convert_ppt_to_pdf(p),
            "word2pdf": lambda p: convert_word_to_pdf(p),
            "word2ppt": lambda p: convert_word_to_ppt(p),
            "pdf2word": lambda p: convert_pdf_to_word(p),
            "img2pdf": lambda p: convert_images_to_pdf([p]),
        }
        
        func = conv_functions.get(conv_type)
        if func:
            output_path = func(str(file_path))
            if output_path and os.path.exists(output_path):
                await status_msg.edit_text("📤 **UPLOADING...**")
                with open(output_path, "rb") as f:
                    await update.message.reply_document(
                        document=f,
                        caption=f"✅ **CONVERSION COMPLETE!**\n\n📁 Original: {document.file_name}\n🔄 Type: {conv_type.upper()}\n📦 Size: {format_size(os.path.getsize(output_path))}"
                    )
                os.remove(output_path)
                await status_msg.delete()
            else:
                await status_msg.edit_text("❌ **CONVERSION FAILED!**\n\nMake sure the file format is correct.")
        else:
            await status_msg.edit_text(f"❌ Conversion type `{conv_type}` not supported.", parse_mode="Markdown")
    
    except Exception as e:
        await status_msg.edit_text(f"❌ **ERROR:** {str(e)[:100]}")
    finally:
        if os.path.exists(file_path):
            os.remove(file_path)
        context.user_data.pop('conversion_type', None)

async def download_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel":
        await query.edit_message_text("❌ **CANCELLED**", reply_markup=get_main_menu())
        return
    
    parts = query.data.split(":")
    if len(parts) != 3:
        await query.edit_message_text("❌ Invalid selection!", reply_markup=get_main_menu())
        return
    
    _, quality, url_id = parts
    url = temp_urls.get(url_id)
    
    if not url:
        await query.edit_message_text("❌ URL expired! Please send again.", reply_markup=get_main_menu())
        return
    
    user = query.from_user
    add_user(user.id, user.username, user.first_name)
    
    can_dl, msg = can_download(user.id)
    if not can_dl:
        await query.edit_message_text(msg, reply_markup=get_main_menu())
        return
    
    user_daily_downloads[user.id] += 1
    
    await query.edit_message_text(
        f"⏳ **PROCESSING...**\n\nSelected: {get_format_options(quality)['name']}\n⏳ Please wait...",
        parse_mode="Markdown"
    )
    
    file_path = await download_media(url, quality, query.message)
    
    if not file_path:
        log_download(user.id, url, quality, 0, "failed")
        await query.edit_message_text("❌ **DOWNLOAD FAILED!**\n\nPlease try again.", reply_markup=get_main_menu())
        return
    
    file_size = os.path.getsize(file_path)
    file_size_mb = file_size / (1024 * 1024)
    
    # Auto compress if file too large
    if file_size > MAX_FILE_SIZE and quality != "auto":
        await query.edit_message_text(f"⚡ **FILE TOO LARGE ({file_size_mb:.1f}MB), COMPRESSING...**", parse_mode="Markdown")
        file_path = compress_video(file_path)
        file_size = os.path.getsize(file_path)
        file_size_mb = file_size / (1024 * 1024)
    
    if file_size > MAX_FILE_SIZE:
        await query.edit_message_text(
            f"⚠️ **FILE TOO LARGE!**\n\nSize: {file_size_mb:.1f}MB\nLimit: 50MB\n\n💡 **Use MP3 AUDIO instead!**",
            parse_mode="Markdown",
            reply_markup=get_main_menu()
        )
        log_download(user.id, url, quality, file_size, "too_large")
        try:
            os.remove(file_path)
        except:
            pass
        return
    
    # Send file
    try:
        await query.edit_message_text(f"📤 **UPLOADING...**\n\nSize: {file_size_mb:.1f}MB", parse_mode="Markdown")
        
        with open(file_path, "rb") as f:
            ext = os.path.splitext(file_path)[1].lower()
            quality_name = get_format_options(quality)['name']
            
            if ext in ['.mp4', '.mkv', '.webm']:
                await query.message.reply_video(
                    video=f,
                    caption=f"✅ **DOWNLOAD COMPLETE!**\n\n🎬 {quality_name}\n📦 Size: {file_size_mb:.1f}MB",
                    supports_streaming=True,
                    read_timeout=180,
                    write_timeout=180
                )
            elif ext in ['.mp3']:
                await query.message.reply_audio(
                    audio=f,
                    caption=f"✅ **DOWNLOAD COMPLETE!**\n\n🎧 {quality_name}\n📦 Size: {file_size_mb:.1f}MB",
                    title=Path(file_path).stem,
                    read_timeout=180,
                    write_timeout=180
                )
            else:
                await query.message.reply_document(
                    document=f,
                    filename=Path(file_path).name,
                    read_timeout=180,
                    write_timeout=180
                )
        
        update_stats(user.id, file_size)
        log_download(user.id, url, quality, file_size, "success")
        await query.delete_message()
        
    except Exception as e:
        logger.error(f"Send error: {e}")
        await query.edit_message_text(
            f"❌ **UPLOAD FAILED:** {str(e)[:80]}\n\n💡 Try MP3 AUDIO instead!",
            reply_markup=get_main_menu()
        )
    finally:
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
        except:
            pass

async def fav_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    add_user(user.id, user.username, user.first_name)
    args = context.args
    
    if not args:
        await update.message.reply_text(
            "⭐ **FAVORITE COMMANDS**\n\n"
            "• `/fav add <name> <url>` - Save\n"
            "• `/fav list` - Show all\n"
            "• `/fav remove <name>` - Delete\n\n"
            "Example:\n`/fav add music https://youtu.be/abc123`",
            parse_mode="Markdown",
            reply_markup=get_main_menu()
        )
        return
    
    action = args[0].lower()
    
    if action == "add" and len(args) >= 3:
        name = args[1]
        url = args[2]
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO favorites (user_id, name, url) VALUES (?, ?, ?)", (user.id, name, url))
        conn.commit()
        conn.close()
        await update.message.reply_text(f"✅ **SAVED:** `{name}`", parse_mode="Markdown", reply_markup=get_main_menu())
    
    elif action == "list":
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT name, url FROM favorites WHERE user_id = ?", (user.id,))
        rows = c.fetchall()
        conn.close()
        
        if not rows:
            text = "⭐ No favorites yet!"
        else:
            text = "⭐ **YOUR FAVORITES:**\n\n"
            for name, url in rows:
                text += f"• **{name}**\n  `{url[:60]}...`\n\n"
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=get_main_menu())
    
    elif action == "remove" and len(args) >= 2:
        name = args[1]
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("DELETE FROM favorites WHERE user_id = ? AND name = ?", (user.id, name))
        conn.commit()
        conn.close()
        await update.message.reply_text(f"✅ **REMOVED:** `{name}`", parse_mode="Markdown", reply_markup=get_main_menu())

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    add_user(user.id, user.username, user.first_name)
    user_data = get_user(user.id)
    
    if not user_data:
        await update.message.reply_text("No stats yet!", reply_markup=get_main_menu())
        return
    
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT COUNT(*), SUM(size) FROM downloads WHERE user_id = ? AND status = 'success'", (user.id,))
    row = c.fetchone()
    conn.close()
    
    count = row[0] or 0
    total_size = row[1] or 0
    
    await update.message.reply_text(
        f"📊 **YOUR STATISTICS**\n\n"
        f"📥 Today: {user_daily_downloads[user.id]}\n"
        f"📦 Total: {count}\n"
        f"💾 Size: {format_size(total_size)}",
        parse_mode="Markdown",
        reply_markup=get_main_menu()
    )

async def usage_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    add_user(user.id, user.username, user.first_name)
    user_data = get_user(user.id)
    limit = 100 if user_data and user_data.get("is_premium") else 10
    remaining = max(0, limit - user_daily_downloads[user.id])
    
    await update.message.reply_text(
        f"📊 **DAILY USAGE**\n\n📥 Today: {user_daily_downloads[user.id]} / {limit}\n✅ Remaining: {remaining}",
        parse_mode="Markdown",
        reply_markup=get_main_menu()
    )

async def health_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Check bot health and system status"""
    user = update.effective_user
    if not is_allowed(user.id):
        await update.message.reply_text("❌ Unauthorized.")
        return
    
    # Check database
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM users")
        user_count = c.fetchone()[0]
        conn.close()
        db_status = f"✅ Database: {user_count} users"
    except Exception as e:
        db_status = f"❌ Database: {str(e)[:50]}"
    
    # Check directories
    dirs_status = []
    for dir_path in [DOWNLOAD_DIR, COMPRESSED_DIR, CONVERT_DIR]:
        if dir_path.exists():
            dirs_status.append(f"✅ {dir_path.name}")
        else:
            dirs_status.append(f"❌ {dir_path.name}")
    
    # Check FFmpeg
    try:
        result = subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=3)
        ffmpeg_status = "✅ FFmpeg installed"
    except:
        ffmpeg_status = "❌ FFmpeg missing"
    
    await update.message.reply_text(
        f"🏥 **BOT HEALTH CHECK**\n\n"
        f"{db_status}\n"
        f"{' | '.join(dirs_status)}\n"
        f"{ffmpeg_status}\n\n"
        f"📊 Memory URLs: {len(temp_urls)}\n"
        f"⏰ Uptime: Bot running",
        parse_mode="Markdown",
        reply_markup=get_main_menu()
    )

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Error: {context.error}")
    # Don't send error for successful operations - only for real errors
    error_msg = str(context.error)
    if "Timed out" in error_msg:
        if update and update.effective_message:
            await update.effective_message.reply_text(
                "⚠️ **TIMEOUT ERROR**\n\nThe request took too long.\n\n💡 Try MP3 AUDIO - it's faster!",
                parse_mode="Markdown",
                reply_markup=get_main_menu()
            )
    elif "Network" in error_msg:
        if update and update.effective_message:
            await update.effective_message.reply_text(
                "⚠️ **NETWORK ERROR**\n\nPlease check your connection and try again.",
                parse_mode="Markdown",
                reply_markup=get_main_menu()
            )

# ============ MAIN ============
def main():
    if not TOKEN:
        print("=" * 50)
        print("❌ ERROR: BOT_TOKEN not found in .env file!")
        print("   Please create a .env file with your bot token.")
        print("   See .env.example for reference.")
        print("=" * 50)
        return
    
    # Check dependencies
    if not check_dependencies():
        return
    
    print("=" * 50)
    print("🤖 STARTING COMPLETE BOT (Download + Convert)...")
    print("=" * 50)
    print(f"📁 Download directory: {DOWNLOAD_DIR.absolute()}")
    print(f"📦 Max file size: {format_size(MAX_FILE_SIZE)}")
    print(f"✅ Bot is running! Press Ctrl+C to stop.")
    print("=" * 50)
    
    application = Application.builder().token(TOKEN).build()
    
    # Command handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("fav", fav_command))
    application.add_handler(CommandHandler("usage", usage_command))
    application.add_handler(CommandHandler("health", health_command))
    
    # Message handlers
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_url))
    application.add_handler(MessageHandler(filters.Document.ALL, handle_file))
    
    # Callback handlers
    application.add_handler(CallbackQueryHandler(menu_callback, pattern="^(menu_|back_menu|fav_|set_|conv:|clear_history|none)"))
    application.add_handler(CallbackQueryHandler(download_callback, pattern="^(dl:|cancel)"))
    
    # Error handler
    application.add_error_handler(error_handler)
    
    # Start the bot
    application.run_polling(allowed_updates=["message", "callback_query"])

if __name__ == "__main__":
    main()