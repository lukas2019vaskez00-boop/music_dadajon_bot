import asyncio
import logging
import os
import uuid

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message
import yt_dlp

from config import BOT_TOKEN

logging.basicConfig(level=logging.INFO)
router = Router()

DOWNLOAD_DIR = "downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# Foydalanuvchi qidirgan natijalarni vaqtinchalik saqlash
SEARCH_CACHE: dict[str, dict[str, str]] = {}


def search_songs(query: str, limit: int = 5) -> list[dict]:
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "default_search": f"ytsearch{limit}",
    }
    results = []
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(query, download=False)
        for entry in info.get("entries", []):
            if not entry:
                continue
            video_id = entry.get("id")
            title = entry.get("title", "Noma'lum qo'shiq")
            duration = entry.get("duration")
            dur_str = ""
            if duration:
                mins, secs = divmod(int(duration), 60)
                dur_str = f" [{mins}:{secs:02d}]"
            if video_id:
                results.append({
                    "id": video_id,
                    "title": title,
                    "label": f"{title[:45]}{dur_str}",
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                })
    return results


def download_audio(url: str, file_id: str) -> str:
    out_template = os.path.join(DOWNLOAD_DIR, f"{file_id}.%(ext)s")
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": out_template,
        "quiet": True,
        "no_warnings": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.extract_info(url, download=True)

    mp3_path = os.path.join(DOWNLOAD_DIR, f"{file_id}.mp3")
    return mp3_path


@router.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "Salom! Menga xohlagan qo'shiq nomini yozing, men topib, yuklab beraman.\n\n"
        "Masalan: <i>Eminem Mockingbird</i>",
        parse_mode="HTML",
    )


@router.message(F.text)
async def handle_search(message: Message):
    query = message.text.strip()
    if len(query) < 2:
        await message.answer("Iltimos, kamida 2 ta harfdan iborat qo'shiq nomini yozing.")
        return

    status_msg = await message.answer("🔍 Qidirilmoqda...")
    try:
        songs = await asyncio.to_thread(search_songs, query, 5)
    except Exception:
        await status_msg.edit_text("Qidirishda xatolik yuz berdi. Keyinroq urinib ko'ring.")
        return

    if not songs:
        await status_msg.edit_text("Hech narsa topilmadi. Boshqa nom bilan urinib ko'ring.")
        return

    user_id = str(message.from_user.id)
    SEARCH_CACHE[user_id] = {s["id"]: s for s in songs}

    buttons = [
        [InlineKeyboardButton(text=s["label"], callback_data=f"dl:{s['id']}")]
        for s in songs
    ]
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    await status_msg.edit_text("🎵 Mos keluvchi natijalar:", reply_markup=keyboard)


@router.callback_query(F.data.startswith("dl:"))
async def handle_download(callback: CallbackQuery):
    video_id = callback.data.split(":", 1)[1]
    user_id = str(callback.from_user.id)
    song = SEARCH_CACHE.get(user_id, {}).get(video_id)

    if not song:
        await callback.answer("Ro'yxat eskirgan, qaytadan qidiring.", show_alert=True)
        return

    await callback.answer()
    wait_msg = await callback.message.answer(f"⬇️ Yuklanmoqda: <b>{song['title']}</b>...", parse_mode="HTML")

    unique_name = str(uuid.uuid4())
    mp3_path = None
    try:
        mp3_path = await asyncio.to_thread(download_audio, song["url"], unique_name)
        if not os.path.exists(mp3_path):
            await wait_msg.edit_text("Audio faylni tayyorlab bo'lmadi.")
            return

        audio_file = FSInputFile(mp3_path, filename=f"{song['title'][:50]}.mp3")
        await callback.message.answer_audio(
            audio=audio_file,
            title=song["title"][:64],
        )
        await wait_msg.delete()
    except Exception as e:
        logging.error(f"Download error: {e}")
        await wait_msg.edit_text("Yuklashda xatolik yuz berdi (fayl juda katta yoki cheklov bo'lishi mumkin).")
    finally:
        if mp3_path and os.path.exists(mp3_path):
            os.remove(mp3_path)


async def main():
    if BOT_TOKEN == "BU_YERGA_BOTFATHER_TOKENINI_YOZING" or not BOT_TOKEN:
        raise ValueError("BOT_TOKEN kiritilmagan! Environment variable yoki config.py ni tekshiring.")

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
