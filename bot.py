import asyncio
import os
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command, CommandStart
from groq import Groq

# 1. @BotFather dan olingan token (yoki Render Environment -> BOT_TOKEN):
BOT_TOKEN = "9207278061:AAHn7WWfc9v8uZjEuA5qY6VecZlLjwQDji8"

# 2. Groq API kaliti Render Environment -> GROQ_API_KEY orqali olinadi:
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
MODEL_NAME = "llama-3.3-70b-versatile"

SYSTEM_PROMPT = (
    "Sen foydalanuvchiga har qanday savolda yordam beradigan aqlli, samimiy "
    "va aniq AI yordamchisan. Javoblarni tabiiy va tushunarli o'zbek tilida ber."
)

dp = Dispatcher()
groq_client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
user_histories: dict[int, list[dict[str, str]]] = {}


def _ask_groq_sync(user_id: int, user_text: str) -> str:
    api_key = (os.getenv("GROQ_API_KEY") or GROQ_API_KEY or "").strip()
    if not api_key:
        raise ValueError("GROQ_API_KEY topilmadi! Render Environment ga GROQ_API_KEY ni kiriting.")

    client = groq_client if (groq_client and api_key == GROQ_API_KEY) else Groq(api_key=api_key)

    history = user_histories.setdefault(user_id, [])
    history.append({"role": "user", "content": user_text})
    history = history[-10:]
    user_histories[user_id] = history

    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        temperature=0.7,
    )
    reply_text = (response.choices[0].message.content or "").strip()
    if not reply_text:
        reply_text = "Javob shakllantira olmadim, qaytadan yozib ko'ring."

    history.append({"role": "assistant", "content": reply_text})
    user_histories[user_id] = history[-10:]
    return reply_text


async def _send_long_message(message: types.Message, text: str):
    chunk_size = 4000
    for i in range(0, len(text), chunk_size):
        await message.answer(text[i : i + chunk_size])


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    if message.from_user:
        user_histories.pop(message.from_user.id, None)
    await message.answer(
        "Salom! Men savollaringizga javob beradigan AI yordamchiman.\n"
        "Xohlagan mavzuda savol bering — /clear buyrug'i esa suhbat tarixini tozalaydi."
    )


@dp.message(Command("clear"))
async def cmd_clear(message: types.Message):
    if message.from_user:
        user_histories.pop(message.from_user.id, None)
    await message.answer("🧹 Suhbat tarixi tozalandi. Yangi savol berishingiz mumkin!")


@dp.message()
async def handle_question(message: types.Message):
    text = (message.text or "").strip()
    if not text:
        await message.answer("Iltimos, savolingizni matn ko'rinishida yozing.")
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
        raise ValueError("BOT_TOKEN kiritilmagan! Kod ichidagi BOT_TOKEN ni to'ldiring.")

    print("Web server va bot ishga tushmoqda...", flush=True)
    bot = Bot(token=token)
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
