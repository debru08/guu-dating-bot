from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from database import get_user, create_or_update_user, delete_user
from keyboards import main_menu_kb, confirm_delete_kb, edit_menu_kb, skip_description_kb
from states import EditProfile
from handlers.search import profile_caption
from config import MIN_AGE, MAX_AGE, MAX_DESCRIPTION_LENGTH

router = Router()


@router.message(F.text == "👤 Моя анкета")
async def my_profile(message: Message):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("У тебя ещё нет анкеты. Нажми /start")
        return

    caption = profile_caption(user)

    await message.answer_photo(
        photo=user["photo_id"],
        caption=caption,
        parse_mode="HTML"
    )


@router.message(F.text == "✏️ Редактировать")
async def edit_profile_start(message: Message, state: FSMContext):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("Сначала создай анкету через /start")
        return

    await state.clear()
    await message.answer(
        "Что хочешь изменить?",
        reply_markup=edit_menu_kb()
    )


@router.callback_query(F.data == "edit:cancel")
async def edit_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("Редактирование отменено.")
    await callback.answer()


@router.callback_query(F.data == "edit:name")
async def edit_name_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(EditProfile.name)
    await callback.message.edit_text("Введи новое имя:")
    await callback.answer()


@router.callback_query(F.data == "edit:age")
async def edit_age_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(EditProfile.age)
    await callback.message.edit_text("Введи новый возраст (числом):")
    await callback.answer()


@router.callback_query(F.data == "edit:city")
async def edit_city_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(EditProfile.city)
    await callback.message.edit_text("Введи новый город:")
    await callback.answer()


@router.callback_query(F.data == "edit:description")
async def edit_description_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(EditProfile.description)
    await callback.message.edit_text(
        f"Введи новое описание (до {MAX_DESCRIPTION_LENGTH} символов)\n"
        "или нажми «Пропустить», чтобы убрать описание:",
        reply_markup=skip_description_kb()
    )
    await callback.answer()


@router.callback_query(F.data == "edit:photo")
async def edit_photo_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(EditProfile.photo)
    await callback.message.edit_text("Пришли новое фото:")
    await callback.answer()


async def after_edit(message: Message):
    await message.answer("Изменения сохранены ✅", reply_markup=main_menu_kb())


@router.message(EditProfile.name)
async def edit_name_save(message: Message, state: FSMContext):
    name = message.text.strip()
    if len(name) < 2 or len(name) > 30:
        await message.answer("Имя должно быть от 2 до 30 символов. Попробуй ещё раз:")
        return

    await create_or_update_user(message.from_user.id, name=name)
    await state.clear()
    await after_edit(message)


@router.message(EditProfile.age)
async def edit_age_save(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Напиши возраст числом:")
        return

    age = int(message.text)
    if age < MIN_AGE or age > MAX_AGE:
        await message.answer(f"Возраст должен быть от {MIN_AGE} до {MAX_AGE}.")
        return

    await create_or_update_user(message.from_user.id, age=age)
    await state.clear()
    await after_edit(message)


@router.message(EditProfile.city)
async def edit_city_save(message: Message, state: FSMContext):
    city = message.text.strip()
    if len(city) < 2 or len(city) > 40:
        await message.answer("Слишком короткое или длинное название. Попробуй ещё раз:")
        return

    await create_or_update_user(message.from_user.id, city=city)
    await state.clear()
    await after_edit(message)


@router.callback_query(EditProfile.description, F.data == "skip_description")
async def edit_description_skip(callback: CallbackQuery, state: FSMContext):
    await create_or_update_user(callback.from_user.id, description="")
    await state.clear()
    await callback.message.edit_text("Описание убрано.")
    # fake message-like for after_edit
    class FakeMsg:
        def __init__(self, orig):
            self.from_user = orig.from_user
            self.answer = orig.message.answer
    await after_edit(FakeMsg(callback))
    await callback.answer()


@router.message(EditProfile.description)
async def edit_description_save(message: Message, state: FSMContext):
    desc = message.text.strip()
    if len(desc) > MAX_DESCRIPTION_LENGTH:
        await message.answer(f"Максимум {MAX_DESCRIPTION_LENGTH} символов.")
        return

    await create_or_update_user(message.from_user.id, description=desc)
    await state.clear()
    await after_edit(message)


@router.message(EditProfile.photo, F.photo)
async def edit_photo_save(message: Message, state: FSMContext):
    photo_id = message.photo[-1].file_id
    await create_or_update_user(message.from_user.id, photo_id=photo_id)
    await state.clear()
    await after_edit(message)


@router.message(EditProfile.photo)
async def edit_photo_invalid(message: Message):
    await message.answer("Пришли именно фотографию.")


@router.message(F.text == "❌ Удалить анкету")
async def delete_profile_request(message: Message):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("У тебя нет анкеты.")
        return

    await message.answer(
        "Точно хочешь удалить свою анкету?\n"
        "Это действие нельзя отменить.",
        reply_markup=confirm_delete_kb()
    )


@router.callback_query(F.data == "confirm_delete")
async def confirm_delete(callback: CallbackQuery):
    await delete_user(callback.from_user.id)
    await callback.message.edit_text("Анкета удалена.\nКогда захочешь — создай новую через /start")
    await callback.answer()


@router.callback_query(F.data == "cancel_delete")
async def cancel_delete(callback: CallbackQuery):
    await callback.message.edit_text("Удаление отменено.")
    await callback.answer()
