from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.exceptions import TelegramBadRequest

from database import get_user, get_next_profile, add_view, add_like, is_mutual
from keyboards import profile_actions_kb, after_match_kb, main_menu_kb, search_gender_kb, liked_you_kb

router = Router()

# Временное хранение фильтра поиска (user_id -> gender_filter)
search_filters = {}


def profile_caption(profile) -> str:
    """Собирает текст анкеты: имя, возраст, город, институт, направление, курс, описание"""
    caption = f"<b>{profile['name']}</b>, {profile['age']}, {profile['city']}"
    edu = []
    if profile["institute"]:
        edu.append(f"Институт: {profile['institute']}")
    if profile["program"]:
        edu.append(f"Направление: {profile['program']}")
    if profile["course"]:
        edu.append(f"{profile['course']} курс")
    if edu:
        caption += "\n" + "\n".join(edu)
    if profile["description"]:
        caption += f"\n{profile['description']}"
    return caption


async def safe_delete(message):
    """Безопасное удаление сообщения"""
    try:
        await message.delete()
    except TelegramBadRequest:
        pass


async def show_profile(target, profile, from_callback: bool = False):
    """
    Показывает анкету.
    target — это либо Message, либо CallbackQuery
    """
    caption = profile_caption(profile)

    if from_callback:
        # Это CallbackQuery
        await safe_delete(target.message)
        await target.message.answer_photo(
            photo=profile["photo_id"],
            caption=caption,
            parse_mode="HTML",
            reply_markup=profile_actions_kb(profile["user_id"])
        )
    else:
        # Это обычное Message
        await target.answer_photo(
            photo=profile["photo_id"],
            caption=caption,
            parse_mode="HTML",
            reply_markup=profile_actions_kb(profile["user_id"])
        )


async def notify_liked(bot: Bot, from_id: int, to_id: int):
    """Отправляет to_id заявку от from_id (с анкетой отправителя)"""
    target = await get_user(to_id)
    if not target:
        return
    me = await get_user(from_id)
    if not me or not me["photo_id"]:
        return

    caption = (
        f"💌 Новая заявка!\n\n"
        f"{profile_caption(me)}\n\n"
        "Прими заявку — и этот человек получит доступ к твоей анкете и сможет написать тебе."
    )

    try:
        await bot.send_photo(
            chat_id=to_id,
            photo=me["photo_id"],
            caption=caption,
            parse_mode="HTML",
            reply_markup=liked_you_kb(from_id)
        )
    except Exception:
        # пользователь заблокировал бота и т.п.
        pass


async def send_match_to(bot: Bot, to_id: int, other_id: int, header: str = "🔥 У тебя взаимная симпатия!"):
    """Сообщает to_id, что заявка принята и теперь доступна анкета other_id"""
    other = await get_user(other_id)
    if not other:
        return
    text = f"{header}\n\n{profile_caption(other)}"
    try:
        await bot.send_photo(
            chat_id=to_id,
            photo=other["photo_id"],
            caption=text,
            parse_mode="HTML",
            reply_markup=after_match_kb(other["username"])
        )
    except Exception:
        pass


def get_filter(user_id: int):
    return search_filters.get(user_id)


@router.message(F.text == "🔍 Смотреть анкеты")
async def start_search(message: Message):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("У тебя ещё нет анкеты. Нажми /start")
        return

    await message.answer(
        "Кого будем искать?",
        reply_markup=search_gender_kb()
    )


@router.callback_query(F.data.startswith("search_gender:"))
async def choose_search_gender(callback: CallbackQuery):
    user = await get_user(callback.from_user.id)
    if not user:
        await callback.answer("Сначала создай анкету через /start", show_alert=True)
        return

    choice = callback.data.split(":")[1]  # female / male
    search_filters[callback.from_user.id] = choice

    profile = await get_next_profile(callback.from_user.id, gender_filter=choice)

    if not profile:
        text = "Пока нет анкет девушек 😔" if choice == "female" else "Пока нет анкет парней 😔"
        await callback.message.edit_text(
            text + "\n\nЧтобы появились анкеты, нужно чтобы другие люди зарегистрировались."
        )
        await callback.answer()
        return

    await add_view(callback.from_user.id, profile["user_id"])
    await show_profile(callback, profile, from_callback=True)
    await callback.answer()


@router.callback_query(F.data.startswith("like:"))
async def process_like(callback: CallbackQuery, bot: Bot):
    to_id = int(callback.data.split(":")[1])
    from_id = callback.from_user.id

    user = await get_user(from_id)
    if not user:
        await callback.answer("Сначала создай анкету через /start", show_alert=True)
        return

    is_mutual_flag, is_new = await add_like(from_id, to_id)
    await add_view(from_id, to_id)

    if is_mutual_flag:
        # Сообщаем второму, что заявка принята и анкета доступна
        await send_match_to(bot, to_id, from_id)

        # Показываем мэтч мне — без кнопки «Дальше», анкета перелистнётся сама
        target = await get_user(to_id)
        await safe_delete(callback.message)
        await callback.message.answer_photo(
            photo=target["photo_id"],
            caption=f"🔥 Взаимная симпатия!\n\n{profile_caption(target)}",
            parse_mode="HTML",
            reply_markup=after_match_kb(target["username"], with_continue=False)
            if target["username"] else None
        )
        await callback.answer("Взаимно! 🔥")
    else:
        await callback.answer("Заявка отправлена ✅")
        if is_new:
            await notify_liked(bot, from_id, to_id)

    # После лайка (в любом случае) сразу показываем следующую анкету
    gender_filter = get_filter(from_id)
    next_profile = await get_next_profile(from_id, gender_filter=gender_filter)

    if next_profile:
        await add_view(from_id, next_profile["user_id"])
        await show_profile(callback, next_profile, from_callback=True)
    else:
        await safe_delete(callback.message)
        await callback.message.answer(
            "Анкеты закончились. Загляни позже!",
            reply_markup=main_menu_kb()
        )


@router.callback_query(F.data.startswith("dislike:"))
async def process_dislike(callback: CallbackQuery):
    to_id = int(callback.data.split(":")[1])
    from_id = callback.from_user.id

    user = await get_user(from_id)
    if not user:
        await callback.answer()
        return

    await add_view(from_id, to_id)
    await callback.answer()

    gender_filter = get_filter(from_id)
    next_profile = await get_next_profile(from_id, gender_filter=gender_filter)

    if next_profile:
        await add_view(from_id, next_profile["user_id"])
        await show_profile(callback, next_profile, from_callback=True)
    else:
        await safe_delete(callback.message)
        await callback.message.answer(
            "Анкеты закончились. Загляни позже!",
            reply_markup=main_menu_kb()
        )


@router.callback_query(F.data == "sleep")
async def process_sleep(callback: CallbackQuery):
    await safe_delete(callback.message)
    await callback.message.answer(
        "Отдыхай! Когда захочешь продолжить — жми «🔍 Смотреть анкеты»",
        reply_markup=main_menu_kb()
    )
    await callback.answer()


@router.callback_query(F.data == "continue_search")
async def continue_search(callback: CallbackQuery):
    user = await get_user(callback.from_user.id)
    if not user:
        await callback.answer()
        return

    gender_filter = get_filter(callback.from_user.id)
    profile = await get_next_profile(callback.from_user.id, gender_filter=gender_filter)

    if profile:
        await add_view(callback.from_user.id, profile["user_id"])
        await show_profile(callback, profile, from_callback=True)
    else:
        await callback.message.answer("Пока новых анкет нет.", reply_markup=main_menu_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("likeback:"))
async def process_like_back(callback: CallbackQuery, bot: Bot):
    """Принять заявку — открыть доступ к своей анкете и получить доступ к анкете отправителя"""
    liker_id = int(callback.data.split(":")[1])
    my_id = callback.from_user.id

    me = await get_user(my_id)
    if not me:
        await callback.answer("Сначала создай анкету через /start", show_alert=True)
        return

    liker = await get_user(liker_id)
    if not liker:
        await safe_delete(callback.message)
        await callback.answer("Эта анкета больше недоступна", show_alert=True)
        return

    already = await is_mutual(my_id, liker_id)
    await add_like(my_id, liker_id)
    await add_view(my_id, liker_id)
    await safe_delete(callback.message)

    if already:
        await callback.answer("Вы уже понравились друг другу 🔥")
        return

    # Отправителю заявки — доступ к моей анкете
    await send_match_to(
        bot, liker_id, my_id,
        header="✅ Твоя заявка принята! Теперь тебе доступна эта анкета:"
    )
    # Тому, кто принял — анкета отправителя
    await send_match_to(
        bot, my_id, liker_id,
        header="🎉 Заявка принята! Теперь вы можете написать друг другу:"
    )
    await callback.answer("Заявка принята ✅")


@router.callback_query(F.data.startswith("skipliker:"))
async def process_skip_liker(callback: CallbackQuery):
    liker_id = int(callback.data.split(":")[1])
    await add_view(callback.from_user.id, liker_id)
    await safe_delete(callback.message)
    await callback.answer("Заявка отклонена")
