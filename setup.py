#!/usr/bin/env python3
"""
Setup script for Telegram Download Bot
"""

import os
import sys
import subprocess
from pathlib import Path

def run_command(command, description):
    """Run a command and return success status"""
    print(f"🔧 {description}...")
    try:
        result = subprocess.run(command, shell=True, check=True, capture_output=True, text=True)
        print(f"✅ {description} completed")
        return True
    except subprocess.CalledProcessError as e:
        print(f"❌ {description} failed: {e}")
        return False

def main():
    print("=" * 50)
    print("🤖 TELEGRAM DOWNLOAD BOT SETUP")
    print("=" * 50)

    # Check Python version
    if sys.version_info < (3, 8):
        print("❌ Python 3.8 or higher is required")
        return False

    print(f"✅ Python {sys.version.split()[0]} detected")

    # Create virtual environment
    if not Path("venv").exists():
        if not run_command("python -m venv venv", "Creating virtual environment"):
            return False
    else:
        print("✅ Virtual environment already exists")

    # Activate virtual environment and install dependencies
    if os.name == 'nt':  # Windows
        activate_cmd = "venv\\Scripts\\activate"
        pip_cmd = "venv\\Scripts\\pip"
    else:  # Unix/Linux/Mac
        activate_cmd = "source venv/bin/activate"
        pip_cmd = "venv/bin/pip"

    # Install requirements
    if not run_command(f"{pip_cmd} install -r requirements.txt", "Installing Python dependencies"):
        return False

    # Check FFmpeg
    try:
        result = subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
        if result.returncode == 0:
            print("✅ FFmpeg is installed")
        else:
            print("⚠️  FFmpeg not found. Please install it manually.")
            print("   Windows: winget install Gyan.FFmpeg")
            print("   macOS: brew install ffmpeg")
            print("   Linux: sudo apt install ffmpeg")
    except (subprocess.TimeoutExpired, FileNotFoundError):
        print("⚠️  FFmpeg not found. Please install it manually.")
        print("   Windows: winget install Gyan.FFmpeg")
        print("   macOS: brew install ffmpeg")
        print("   Linux: sudo apt install ffmpeg")

    # Check .env file
    if not Path(".env").exists():
        print("⚠️  .env file not found")
        print("   Please create a .env file with your bot token")
        print("   Copy from .env.example and fill in your BOT_TOKEN")
    else:
        print("✅ .env file exists")

    print("\n" + "=" * 50)
    print("🎉 SETUP COMPLETE!")
    print("=" * 50)
    print("To run the bot:")
    if os.name == 'nt':
        print("   venv\\Scripts\\activate")
    else:
        print("   source venv/bin/activate")
    print("   python bot.py")
    print("\nDon't forget to set your BOT_TOKEN in .env file!")

    return True

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)