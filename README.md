# Telegram Download Bot

A comprehensive Telegram bot for downloading and converting videos and audio from various platforms. Built with Python using the Telegram Bot API and yt-dlp.

## Features

- **Video/Audio Download**: Download content from YouTube, Vimeo, and other supported platforms
- **File Conversion**: Convert downloaded files to different formats (MP3, MP4, etc.)
- **Document Conversion**: Convert between PDF, PowerPoint, Word documents, and images
- **Compression**: Compress large files to reduce size
- **Favorites System**: Save and manage favorite downloads
- **Statistics**: Track download history and usage
- **User Settings**: Customize bot behavior per user
- **Access Control**: Restrict bot usage to allowed users
- **File Size Limits**: Configurable maximum file size limits

## Installation

### Prerequisites

- Python 3.8 or higher
- A Telegram Bot Token (get one from [@BotFather](https://t.me/botfather))
- FFmpeg (for video processing and compression)

### Installing FFmpeg

**Windows:**
```bash
winget install Gyan.FFmpeg
```

**macOS:**
```bash
brew install ffmpeg
```

**Linux:**
```bash
sudo apt install ffmpeg
```

### Quick Setup (Recommended)

Run the automated setup script:

```bash
python setup.py
```

This will:
- Create a virtual environment
- Install all dependencies
- Check for FFmpeg
- Guide you through configuration

### Manual Setup

1. Clone the repository:
   ```bash
   git clone https://github.com/tolaa-123/telegram-download-bots.git
   cd telegram-download-bots
   ```

2. Create a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Create a `.env` file in the root directory (copy from `.env.example`):
   ```
   BOT_TOKEN=your_telegram_bot_token_here
   MAX_FILE_SIZE=52428800  # 50MB in bytes
   ALLOWED_USERS=*  # Use "*" for all users or comma-separated user IDs
   ```

## Configuration

The bot can be configured using environment variables in the `.env` file:

- `BOT_TOKEN`: Your Telegram bot token (required)
- `MAX_FILE_SIZE`: Maximum allowed file size in bytes (default: 50MB)
- `ALLOWED_USERS`: Comma-separated list of allowed user IDs or "*" for all users (default: "*")

## Usage

1. Start the bot:
   ```bash
   python bot.py
   ```

2. Open Telegram and start a chat with your bot
3. Send a URL to download content
4. Use the inline keyboard to choose download options

## Commands

- `/start` - Start the bot and show welcome message
- `/help` - Show help information
- `/stats` - View download statistics
- `/usage` - Check daily download usage
- `/health` - Check bot health and system status
- `/favorites` - Manage favorite downloads
- `/settings` - Configure bot settings

## File Conversion

The bot supports converting between various document formats:

- **PDF ↔ PowerPoint**: Convert presentations to PDF and vice versa
- **Word ↔ PDF**: Convert documents to PDF and vice versa  
- **Word ↔ PowerPoint**: Convert documents to presentations
- **Images → PDF**: Combine multiple images into a single PDF

To use conversion:
1. Select "🔄 CONVERT" from the main menu
2. Choose the conversion type
3. Send the file to convert
4. Receive the converted file

## Supported Platforms

The bot supports downloading from platforms supported by yt-dlp, including:

- YouTube
- Vimeo
- TikTok
- Instagram
- Twitter
- And many more...

## File Management

- Downloads are stored in the `downloads/` directory
- Compressed files are stored in the `compressed/` directory
- Converted files are stored in the `converted/` directory
- Download history is stored in `downloads.db`

## Troubleshooting

### Common Issues

**"FFmpeg not found" error:**
- Install FFmpeg as described in the prerequisites section
- Run `/health` command to check if FFmpeg is detected

**"Download failed" errors:**
- Some videos may be region-locked or private
- Try different quality options
- Check if the URL is valid and accessible

**"Conversion failed" errors:**
- Ensure the file format is supported
- Check file size limits
- Some complex documents may not convert perfectly

**Database errors:**
- The bot will automatically create the database on first run
- If issues persist, delete `downloads.db` and restart

### Health Check

Use the `/health` command to check:
- Database connectivity
- Directory permissions
- FFmpeg installation
- System status

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add some amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Disclaimer

This bot is for educational purposes only. Please respect copyright laws and platform terms of service when downloading content. The developers are not responsible for misuse of this software.