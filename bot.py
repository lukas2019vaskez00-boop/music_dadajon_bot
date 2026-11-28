import asyncio
import os
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from config import BOT_TOKEN

dp = Dispatcher()


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer("Salom! Qo'shiq nomini yozing, topib MP3 qilib berishga harakat qilaman.")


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
