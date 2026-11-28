import asyncio
import os
import tempfile
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
import static_ffmpeg
import yt_dlp
from config import BOT_TOKEN

dp = Dispatcher()


def _download_mp3_sync(query: str, out_dir: str) -> str:
    # static_ffmpeg orqali ffmpeg/ffprobe yo'llarini sozlaydi
    static_ffmpeg.add_paths()

    out_tmpl = os.path.join(out_dir, "%(title).80s.%(ext)s")
    ydl_opts = {
        "format": "bestaudio/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "default_search": "ytsearch1",
        "outtmpl": out_tmpl,
        "user_agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "mweb", "web"],
            }
        },
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(query, download=True)
        if "entries" in info and info["entries"]:
            info = info["entries"][0]

        base_path = ydl.prepare_filename(info)
        mp3_path = os.path.splitext(base_path)[0] + ".mp3"
        if os.path.exists(mp3_path):
            return mp3_path

        for fname in os.listdir(out_dir):
            if fname.lower().endswith(".mp3"):
                return os.path.join(out_dir, fname)

    raise FileNotFoundError("MP3 fayl yaratilmadi.")


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        "Salom! Qo'shiq nomini yozing, topib MP3 qilib berishga harakat qilaman."
    )


@dp.message()
async def handle_song_request(message: types.Message):
    query = (message.text or "").strip()
    if not query:
        await message.answer("Iltimos, qo'shiq nomini matn ko'rinishida yozing.")
        return

    status_msg = await message.answer(f"🔍 «{query}» qidirilmoqda va MP3 ga o'tkazilmoqda...")

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            mp3_path = await asyncio.to_thread(_download_mp3_sync, query, tmp_dir)
            audio_file = types.FSInputFile(mp3_path)
            await message.answer_audio(
                audio=audio_file,
                caption=f"🎵 {query}",
            )
        await status_msg.delete()
    except Exception as e:
        await status_msg.edit_text(
            f"❌ Kechirasiz, yuklab bo'lmadi. Boshqa aniqroq qo'shiq nomi bilan urinib ko'ring.\nSabab: {e}"
        )


async def health_check(request: web.Request):
    return web.Response(text="Bot is running")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    app.router.add_get("/health", health_check)

    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "10000"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()


async def main():
    if BOT_TOKEN == "BU_YERGA_BOTFATHER_TOKENINI_YOZING" or not BOT_TOKEN:
        raise ValueError("BOT_TOKEN kiritilmagan!")

    bot = Bot(token=BOT_TOKEN)
    await start_web_server()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
