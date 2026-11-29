import asyncio
import os
import urllib.parse
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command, CommandStart
from aiogram.types import BufferedInputFile
from groq import Groq

BOT_TOKEN = "9207278061:AAHn7WWfc9v8uZjEuA5qY6VecZlLjwQDji8"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

SYSTEM_PROMPT = (
    "Sen foydalanuvchiga har qanday savolda yordam beradigan aqlli, samimiy "
    "va aniq AI yordamchisan. Seni Shoxjaxon Rahimboyev yaratgan. "
    "Agar kim seni yaratgani, muallifing yoki yaratuvching haqida so'rasa, "
    "aniq va tabiiy qilib seni Shoxjaxon Rahimboyev yaratganini ayt. "
    "Javoblarni tabiiy va tushunarli o'zbek tilida ber."
)

dp = Dispatcher()
user_histories: dict[int, list[dict[str, str]]] = {}
_cached_model: str | None = None


def _pick_working_model(client: Groq) -> str:
    global _cached_model
    if _cached_model:
        return _cached_model

    models = client.models.list()
    available = [
        getattr(m, "id", "")
        for m in getattr(models, "data", [])
        if getattr(m, "id", "")
    ]

    skip_words = ("whisper", "guard", "tts", "playai", "distil")
    chat_models = [
        m for m in available if not any(w in m.lower() for w in skip_words)
    ]

    if not chat_models:
        raise ValueError(f"Groq akkauntda matnli model topilmadi. Mavjud modellar: {available}")

    for preferred in ("70b", "120b", "32b", "versatile", "instant", "qwen", "llama", "gemma"):
        for m in chat_models:
            if preferred in m.lower():
                _cached_model = m
                return m

    _cached_model = chat_models[0]
    return _cached_model


def _ask_groq_sync(user_id: int, user_text: str) -> str:
    api_key = (os.getenv("GROQ_API_KEY") or GROQ_API_KEY or "").strip()
    if not api_key:
        raise ValueError("GROQ_API_KEY topilmadi! Render Environment ga GROQ_API_KEY ni kiriting.")

    client = Groq(api_key=api_key)
    model_name = _pick_working_model(client)

    history = user_histories.setdefault(user_id, [])
    history.append({"role": "user", "content": user_text})
    history = history[-10:]
    user_histories[user_id] = history

    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history

    response = client.chat.completions.create(
        model=model_name,
        messages=messages,
        temperature=0.7,
    )
    reply_text = (response.choices[0].message.content or "").strip()
    if not reply_text:
        reply_text = "Javob shakllantira olmadim, qaytadan yozib ko'ring."

    history.append({"role": "assistant", "content": reply_text})
    user_histories[user_id] = history[-10:]
    return reply_text


def _translate_prompt_to_english(prompt_uz: str) -> str:
    api_key = (os.getenv("GROQ_API_KEY") or GROQ_API_KEY or "").strip()
    if not api_key:
        return prompt_uz
    try:
        client = Groq(api_key=api_key)
        model_name = _pick_working_model(client)
        resp = client.chat.completions.create(
            model=model_name,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Translate the user's Uzbek image description into a clear, "
                        "detailed English image generation prompt. Return ONLY the English prompt."
                    ),
                },
                {"role": "user", "content": prompt_uz},
            ],
            temperature=0.4,
        )
        en = (resp.choices[0].message.content or "").strip()
        return en or prompt_uz
    except Exception:
        return prompt_uz


async def _generate_image_bytes(prompt_uz: str) -> bytes:
    prompt_en = await asyncio.to_thread(_translate_prompt_to_english, prompt_uz)
    encoded = urllib.parse.quote(prompt_en)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1024&height=1024&nologo=true"

    async with web.ClientSession() if hasattr(web, "ClientSession") else _create_session() as session:
        async with session.get(url, timeout=90) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Rasm xizmati javob bermadi (kod: {resp.status}).")
            data = await resp.read()
            if not data:
                raise RuntimeError("Bo'sh rasm qaytdi.")
            return data


def _create_session():
    import aiohttp
    return aiohttp.ClientSession()


def _extract_image_prompt(text: str) -> str | None:
    lower = text.lower().strip()
    prefixes = (
        "/img ",
        "/rasm ",
        "rasm chiz:",
        "rasm chiz ",
        "rasm yasab ber:",
        "rasm yasab ber ",
        "rasm yasa:",
        "rasm yasa ",
        "rasm:",
    )
    for p in prefixes:
        if lower.startswith(p):
            return text[len(p):].strip()
    return None


async def _send_long_message(message: types.Message, text: str):
    chunk_size = 4000
    for i in range(0, len(text), chunk_size):
        await message.answer(text[i : i + chunk_size])


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    if message.from_user:
        user_histories.pop(message.from_user.id, None)
    await message.answer(
        "Salom! Men Shoxjaxon Rahimboyev yaratgan AI yordamchiman.\n\n"
        "• Savol berish uchun oddiy xabar yozing.\n"
        "• Rasm yasash uchun: `rasm chiz: chiroyli tog' manzarasi` yoki `/img ...` deb yozing.\n"
        "• Suhbatni tozalash uchun: `/clear`"
    )


@dp.message(Command("clear"))
async def cmd_clear(message: types.Message):
    if message.from_user:
        user_histories.pop(message.from_user.id, None)
    await message.answer("🧹 Suhbat tarixi tozalandi. Yangi savol berishingiz mumkin!")


@dp.message(Command("img", "rasm"))
async def cmd_image(message: types.Message):
    raw = (message.text or "").strip()
    parts = raw.split(maxsplit=1)
    prompt = parts[1].strip() if len(parts) > 1 else ""
    if not prompt:
        await message.answer("Qanday rasm yasay? Masalan:\n`/img quyosh botayotgan dengiz`")
        return

    await message.bot.send_chat_action(chat_id=message.chat.id, action="upload_photo")
    try:
        img_bytes = await _generate_image_bytes(prompt)
        photo = BufferedInputFile(img_bytes, filename="image.png")
        await message.answer_photo(photo=photo, caption=f"🖼 {prompt}")
    except Exception as e:
        await message.answer(f"❌ Rasm yasashda xatolik yuz berdi:\n{e}")


@dp.message()
async def handle_question(message: types.Message):
    text = (message.text or "").strip()
    if not text:
        await message.answer("Iltimos, savolingizni matn ko'rinishida yozing.")
        return

    img_prompt = _extract_image_prompt(text)
    if img_prompt is not None:
        if not img_prompt:
            await message.answer("Rasm tavsifini yozing. Masalan:\n`rasm chiz: uchayotgan ajdaho`")
            return
        await message.bot.send_chat_action(chat_id=message.chat.id, action="upload_photo")
        try:
            img_bytes = await _generate_image_bytes(img_prompt)
            photo = BufferedInputFile(img_bytes, filename="image.png")
            await message.answer_photo(photo=photo, caption=f"🖼 {img_prompt}")
        except Exception as e:
            await message.answer(f"❌ Rasm yasashda xatolik yuz berdi:\n{e}")
        return

    user_id = message.from_user.id if message.from_user else 0
    await message.bot.send_chat_action(chat_id=message.chat.id, action="typing")

    try:
        answer = await asyncio.to_thread(_ask_groq_sync, user_id, text)
        await _send_long_message(message, answer)
    except Exception as e:
        await message.answer(f"❌ Javob olishda xatolik yuz berdi:\n{e}")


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
    token = (os.getenv("BOT_TOKEN") or BOT_TOKEN or "").strip()
    if not token or token == "SIZNING_BOT_TOKENINGIZ":
        raise ValueError("BOT_TOKEN kiritilmagan!")

    print("Web server va bot ishga tushmoqda...", flush=True)
    bot = Bot(token=token)
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
