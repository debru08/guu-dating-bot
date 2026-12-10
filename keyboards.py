from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder


def gender_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Я парень 👨", callback_data="gender:male")
    builder.button(text="Я девушка 👩", callback_data="gender:female")
    builder.adjust(1)
    return builder.as_markup()


def main_menu_kb() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.button(text="🔍 Смотреть анкеты")
    builder.button(text="👤 Моя анкета")
    builder.button(text="✏️ Редактировать")
    builder.button(text="❌ Удалить анкету")
    builder.adjust(1, 1, 2)
    return builder.as_markup(resize_keyboard=True)


def search_gender_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="👩 Искать девушку", callback_data="search_gender:female")
    builder.button(text="👨 Искать парня", callback_data="search_gender:male")
    builder.adjust(1)
    return builder.as_markup()


def skip_description_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Пропустить", callback_data="skip_description")
    return builder.as_markup()


def edit_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Имя", callback_data="edit:name")
    builder.button(text="Возраст", callback_data="edit:age")
    builder.button(text="Город", callback_data="edit:city")
    builder.button(text="Описание", callback_data="edit:description")
    builder.button(text="Фото", callback_data="edit:photo")
    builder.button(text="« Назад", callback_data="edit:cancel")
    builder.adjust(2, 2, 1, 1)
    return builder.as_markup()


def profile_actions_kb(user_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="❤️", callback_data=f"like:{user_id}")
    builder.button(text="👎", callback_data=f"dislike:{user_id}")
    builder.button(text="🚨 Пожаловаться", callback_data=f"report:{user_id}")
    builder.button(text="💤 Спать", callback_data="sleep")
    builder.adjust(2, 1, 1)
    return builder.as_markup()


def report_kb(reported_id: int) -> InlineKeyboardMarkup:
    """Кнопки под жалобой для админа"""
    builder = InlineKeyboardBuilder()
    builder.button(text="🗑 Удалить анкету", callback_data=f"report_delete:{reported_id}")
    builder.button(text="✖️ Отклонить жалобу", callback_data=f"report_dismiss:{reported_id}")
    builder.adjust(1)
    return builder.as_markup()


def after_match_kb(username: str | None, with_continue: bool = True) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if username:
        builder.button(text="💬 Написать", url=f"https://t.me/{username}")
    if with_continue:
        builder.button(text="🔍 Дальше смотреть", callback_data="continue_search")
    builder.adjust(1)
    return builder.as_markup()


def confirm_delete_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Да, удалить", callback_data="confirm_delete")
    builder.button(text="Отмена", callback_data="cancel_delete")
    builder.adjust(2)
    return builder.as_markup()


def liked_you_kb(from_id: int) -> InlineKeyboardMarkup:
    """Кнопки под заявкой"""
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Принять заявку", callback_data=f"likeback:{from_id}")
    builder.button(text="✖️ Отклонить", callback_data=f"skipliker:{from_id}")
    builder.adjust(1)
    return builder.as_markup()
