"""Telegram-бот «Знакомства в ГУУ».
Запуск: python bot.py (нужен файл .env, см. .env.example)
"""
import asyncio
import sys
import html
import logging
import os
import re
import time

import aiosqlite
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (BotCommand, CallbackQuery, FSInputFile,
                           InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, Message, ReplyKeyboardMarkup,
                           ReplyKeyboardRemove)
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
DB_PATH = os.getenv("DB_PATH", "guu_bot.db")
LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")

REPORTS_TO_BAN = 3        # сколько жалоб от разных людей — автоблокировка
DAILY_REACTION_LIMIT = 100  # лимит оценок анкет в сутки (защита от спама)
BAD_WORDS: set[str] = set()  # добавьте запрещённые слова в нижнем регистре
COURSES = ["1", "2", "3", "4", "5", "6", "Магистратура", "Аспирантура"]
GOALS = {
    "friends": "Друзья",
    "study": "Партнёры по учёбе",
    "hobby": "Единомышленники по интересам",
    "romance": "Романтические знакомства",
    "any": "Открыт(а) ко всему",
}

WELCOME = (
    "Привет! Это бот «Знакомства в ГУУ» 👋\n"
    "Здесь студенты ГУУ находят друзей, партнёров по учёбе, "
    "единомышленников и романтические знакомства.\n\n"
    "Давай заполним анкету — это займёт минуту."
)

db: aiosqlite.Connection
router = Router()


# ---------- база данных ----------
async def init_db() -> None:
    global db
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY, username TEXT, name TEXT, age INTEGER,
        course TEXT, institute TEXT, goal TEXT, interests TEXT, about TEXT,
        photo TEXT, active INTEGER DEFAULT 1, banned INTEGER DEFAULT 0,
        created INTEGER);
    CREATE TABLE IF NOT EXISTS reactions(
        from_id INTEGER, to_id INTEGER, value INTEGER, created INTEGER,
        PRIMARY KEY(from_id, to_id));
    CREATE TABLE IF NOT EXISTS reports(
        from_id INTEGER, to_id INTEGER, created INTEGER,
        PRIMARY KEY(from_id, to_id));
    """)
    await db.commit()


async def one(sql: str, *args):
    async with db.execute(sql, args) as cur:
        return await cur.fetchone()


async def run(sql: str, *args) -> None:
    await db.execute(sql, args)
    await db.commit()


async def get_user(uid: int):
    return await one("SELECT * FROM users WHERE id=?", uid)


# ---------- вспомогательное ----------
def esc(s: str) -> str:
    return html.escape(s or "")


def card(u) -> str:
    return (f"<b>{esc(u['name'])}, {u['age']}</b>\n"
            f"🎓 {esc(u['course'])} · {esc(u['institute'])}\n"
            f"🎯 {GOALS.get(u['goal'], '')}\n"
            f"💬 {esc(u['interests'])}\n\n{esc(u['about'])}")


def contact(u) -> str:
    if u["username"]:
        return f"@{esc(u['username'])}"
    return f'<a href="tg://user?id={u["id"]}">открыть профиль</a>'


def is_bad(text: str) -> bool:
    """Автофильтр: ссылки, @упоминания и запрещённые слова."""
    t = text.lower()
    if re.search(r"(https?://|t\.me|www\.|@\w+)", t):
        return True
    return any(w in t for w in BAD_WORDS)


def menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text="🔍 Лента")],
        [KeyboardButton(text="👤 Моя анкета"),
         KeyboardButton(text="⏸ Скрыть/показать анкету")],
    ])


def feed_kb(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👍 Нравится", callback_data=f"like:{uid}"),
         InlineKeyboardButton(text="👎 Дальше", callback_data=f"skip:{uid}")],
        [InlineKeyboardButton(text="🚩 Пожаловаться", callback_data=f"rep:{uid}")],
    ])


# ---------- защита: блок забаненных + актуальный username ----------
class GuardMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if user:
            row = await get_user(user.id)
            if row:
                if row["banned"]:
                    return None
                if row["username"] != user.username:
                    await run("UPDATE users SET username=? WHERE id=?",
                              user.username, user.id)
        return await handler(event, data)


router.message.outer_middleware(GuardMiddleware())
router.callback_query.outer_middleware(GuardMiddleware())


# ---------- регистрация анкеты ----------
class Reg(StatesGroup):
    name = State()
    age = State()
    course = State()
    institute = State()
    goal = State()
    interests = State()
    about = State()
    photo = State()


async def begin_reg(m: Message, state: FSMContext) -> None:
    await state.set_state(Reg.name)
    await m.answer("Как тебя зовут?", reply_markup=ReplyKeyboardRemove())


@router.message(CommandStart())
async def cmd_start(m: Message, state: FSMContext):
    await state.clear()
    if await get_user(m.from_user.id):
        await m.answer_photo(FSInputFile(LOGO), caption="С возвращением! 👋",
                             reply_markup=menu_kb())
        return
    await m.answer_photo(FSInputFile(LOGO), caption=WELCOME)
    await begin_reg(m, state)


@router.message(Reg.name, F.text)
async def reg_name(m: Message, state: FSMContext):
    t = m.text.strip()
    if not 2 <= len(t) <= 30 or is_bad(t):
        return await m.answer("Введи имя (2–30 символов, без ссылок).")
    await state.update_data(name=t)
    await state.set_state(Reg.age)
    await m.answer("Сколько тебе лет?")


@router.message(Reg.age, F.text)
async def reg_age(m: Message, state: FSMContext):
    if not m.text.isdigit() or not 18 <= int(m.text) <= 60:
        return await m.answer("Введи возраст числом (от 18 до 60).")
    await state.update_data(age=int(m.text))
    await state.set_state(Reg.course)
    rows = [COURSES[i:i + 4] for i in range(0, len(COURSES), 4)]
    kb = ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text=c) for c in r] for r in rows])
    await m.answer("На каком ты курсе?", reply_markup=kb)


@router.message(Reg.course, F.text)
async def reg_course(m: Message, state: FSMContext):
    if m.text not in COURSES:
        return await m.answer("Выбери вариант кнопкой.")
    await state.update_data(course=m.text)
    await state.set_state(Reg.institute)
    await m.answer("Твой институт / направление?", reply_markup=ReplyKeyboardRemove())


@router.message(Reg.institute, F.text)
async def reg_institute(m: Message, state: FSMContext):
    t = m.text.strip()
    if not 2 <= len(t) <= 80 or is_bad(t):
        return await m.answer("Введи название (до 80 символов, без ссылок).")
    await state.update_data(institute=t)
    await state.set_state(Reg.goal)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=v, callback_data=f"goal:{k}")]
        for k, v in GOALS.items()])
    await m.answer("Кого ты ищешь?", reply_markup=kb)


@router.callback_query(Reg.goal, F.data.startswith("goal:"))
async def reg_goal(c: CallbackQuery, state: FSMContext):
    goal = c.data.split(":")[1]
    if goal not in GOALS:
        return await c.answer()
    await state.update_data(goal=goal)
    await state.set_state(Reg.interests)
    await c.message.edit_reply_markup(reply_markup=None)
    await c.message.answer("Назови свои интересы через запятую "
                           "(например: программирование, футбол, кино).")
    await c.answer()


@router.message(Reg.interests, F.text)
async def reg_interests(m: Message, state: FSMContext):
    t = m.text.strip()
    if not 2 <= len(t) <= 150 or is_bad(t):
        return await m.answer("Напиши интересы (до 150 символов, без ссылок).")
    await state.update_data(interests=t)
    await state.set_state(Reg.about)
    await m.answer("Расскажи немного о себе (до 300 символов).")


@router.message(Reg.about, F.text)
async def reg_about(m: Message, state: FSMContext):
    t = m.text.strip()
    if not 2 <= len(t) <= 300 or is_bad(t):
        return await m.answer("Напиши до 300 символов, без ссылок и @упоминаний.")
    await state.update_data(about=t)
    await state.set_state(Reg.photo)
    await m.answer("Отправь своё фото 📷")


@router.message(Reg.photo, F.photo)
async def reg_photo(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    await run(
        """INSERT INTO users(id,username,name,age,course,institute,goal,interests,
                             about,photo,active,banned,created)
           VALUES(?,?,?,?,?,?,?,?,?,?,1,0,?)
           ON CONFLICT(id) DO UPDATE SET username=excluded.username,
             name=excluded.name, age=excluded.age, course=excluded.course,
             institute=excluded.institute, goal=excluded.goal,
             interests=excluded.interests, about=excluded.about,
             photo=excluded.photo, active=1""",
        m.from_user.id, m.from_user.username, d["name"], d["age"], d["course"],
        d["institute"], d["goal"], d["interests"], d["about"],
        m.photo[-1].file_id, int(time.time()))
    u = await get_user(m.from_user.id)
    await m.answer_photo(u["photo"], caption="Анкета готова ✅\n\n" + card(u),
                         reply_markup=menu_kb())


@router.message(Reg.photo)
async def reg_photo_bad(m: Message):
    await m.answer("Нужно именно фото. Отправь картинку 📷")


# ---------- меню ----------
@router.message(F.text == "👤 Моя анкета")
async def my_profile(m: Message):
    u = await get_user(m.from_user.id)
    if not u:
        return await m.answer("Сначала заполни анкету: /start")
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✏️ Заполнить заново", callback_data="reg:again")]])
    status = "" if u["active"] else "\n\n⏸ Анкета скрыта"
    await m.answer_photo(u["photo"], caption=card(u) + status, reply_markup=kb)


@router.callback_query(F.data == "reg:again")
async def reg_again(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await begin_reg(c.message, state)


@router.message(F.text == "⏸ Скрыть/показать анкету")
async def toggle(m: Message):
    u = await get_user(m.from_user.id)
    if not u:
        return await m.answer("Сначала заполни анкету: /start")
    new = 0 if u["active"] else 1
    await run("UPDATE users SET active=? WHERE id=?", new, m.from_user.id)
    await m.answer("Анкета снова видна ✅" if new else "Анкета скрыта ⏸")


# ---------- лента ----------
async def show_next(bot: Bot, chat_id: int, uid: int) -> None:
    since = int(time.time()) - 86400
    cnt = await one("SELECT COUNT(*) c FROM reactions WHERE from_id=? AND created>?",
                    uid, since)
    if cnt["c"] >= DAILY_REACTION_LIMIT:
        return await bot.send_message(
            chat_id, "На сегодня лимит анкет исчерпан. Возвращайся завтра 🙂")
    me = await get_user(uid)
    if not me or me["age"] < 18:
        return await bot.send_message(chat_id, "Для знакомств нужна анкета 18+.")
    cand = await one(
        """SELECT * FROM users u WHERE u.active=1 AND u.banned=0 AND u.age>=18 AND u.id!=?
           AND u.id NOT IN (SELECT to_id FROM reactions WHERE from_id=?)
           AND u.id NOT IN (SELECT to_id FROM reports WHERE from_id=?)
           ORDER BY (u.goal=? OR u.goal='any' OR ?='any') DESC, RANDOM() LIMIT 1""",
        uid, uid, uid, me["goal"], me["goal"])
    if not cand:
        return await bot.send_message(
            chat_id, "Пока новых анкет нет. Загляни позже 🙌")
    await bot.send_photo(chat_id, cand["photo"], caption=card(cand),
                         reply_markup=feed_kb(cand["id"]))


@router.message(F.text == "🔍 Лента")
@router.message(Command("feed"))
async def feed(m: Message, bot: Bot):
    if not await get_user(m.from_user.id):
        return await m.answer("Сначала заполни анкету: /start")
    await show_next(bot, m.chat.id, m.from_user.id)


@router.callback_query(F.data.regexp(r"^(like|skip|rep):\d+$"))
async def react(c: CallbackQuery, bot: Bot):
    action, tid = c.data.split(":")
    tid, uid = int(tid), c.from_user.id
    me, other = await get_user(uid), await get_user(tid)
    if not me or not other:
        return await c.answer()
    now = int(time.time())
    value = 1 if action == "like" else 0
    await run("INSERT OR IGNORE INTO reactions VALUES(?,?,?,?)", uid, tid, value, now)

    if action == "rep":
        await run("INSERT OR IGNORE INTO reports VALUES(?,?,?)", uid, tid, now)
        n = (await one("SELECT COUNT(*) c FROM reports WHERE to_id=?", tid))["c"]
        if n >= REPORTS_TO_BAN and not other["banned"]:
            await run("UPDATE users SET banned=1 WHERE id=?", tid)
            for a in ADMIN_IDS:
                try:
                    await bot.send_message(
                        a, f"🚫 Автобан: {tid} (@{other['username']}), жалоб: {n}")
                except Exception:
                    pass
        await c.answer("Жалоба отправлена")
    elif action == "like":
        back = await one(
            "SELECT 1 FROM reactions WHERE from_id=? AND to_id=? AND value=1", tid, uid)
        if back:
            for a, b in ((me, other), (other, me)):
                try:
                    await bot.send_photo(
                        a["id"], b["photo"],
                        caption=f"💘 Взаимная симпатия!\n\n{card(b)}\n\n"
                                f"Написать: {contact(b)}")
                except Exception:
                    pass
        await c.answer()
    else:
        await c.answer()

    try:
        await c.message.delete()
    except Exception:
        pass
    await show_next(bot, c.message.chat.id, uid)


# ---------- администратор ----------
def admin_only(m: Message) -> bool:
    return m.from_user.id in ADMIN_IDS


@router.message(Command("stats"), admin_only)
async def stats(m: Message):
    u = await one("SELECT COUNT(*) c, SUM(banned) b FROM users")
    mt = await one("""SELECT COUNT(*) c FROM reactions a JOIN reactions b
                      ON a.from_id=b.to_id AND a.to_id=b.from_id
                      WHERE a.value=1 AND b.value=1""")
    await m.answer(f"Пользователей: {u['c']}\nЗаблокировано: {u['b'] or 0}\n"
                   f"Взаимных симпатий: {mt['c'] // 2}")


@router.message(Command("ban", "unban"), admin_only)
async def ban(m: Message):
    parts = m.text.split()
    if len(parts) != 2 or not parts[1].isdigit():
        return await m.answer("Формат: /ban ID или /unban ID")
    val = 1 if parts[0].startswith("/ban") else 0
    await run("UPDATE users SET banned=? WHERE id=?", val, int(parts[1]))
    await m.answer("Готово")


# ---------- запуск ----------
async def main():
    if not TOKEN:
        raise SystemExit("Не задан BOT_TOKEN в файле .env")
    logging.basicConfig(level=logging.INFO)
    await init_db()
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await bot.set_my_commands([
        BotCommand(command="start", description="Начать / главное меню"),
        BotCommand(command="feed", description="Смотреть анкеты"),
    ])
    runner = None
    webapp_url = os.getenv("WEBAPP_URL") or ("https://" + os.environ["RAILWAY_PUBLIC_DOMAIN"] if os.getenv("RAILWAY_PUBLIC_DOMAIN") else "")
    if webapp_url or os.getenv("RAILWAY_ENVIRONMENT"):
        from aiogram.types import MenuButtonWebApp, WebAppInfo
        from mini import start_web
        runner = await start_web(bot)
        if webapp_url:
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Открыть знакомства", web_app=WebAppInfo(url=webapp_url)))
    try:
        await dp.start_polling(bot)
    finally:
        if runner: await runner.cleanup()


if __name__ == "__main__":
    sys.modules["bot"] = sys.modules[__name__]
    asyncio.run(main())
