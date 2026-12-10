from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from states import Registration
from keyboards import gender_kb, main_menu_kb, skip_description_kb
from database import create_or_update_user, get_user
from config import MIN_AGE, MAX_AGE, MAX_DESCRIPTION_LENGTH

router = Router()


@router.message(Registration.name)
async def process_name(message: Message, state: FSMContext):
    name = message.text.strip()
    if len(name) < 2 or len(name) > 30:
        await message.answer("Имя должно быть от 2 до 30 символов. Попробуй ещё раз:")
        return

    await state.update_data(name=name)
    await state.set_state(Registration.gender)
    await message.answer("Отлично. Теперь выбери пол:", reply_markup=gender_kb())


@router.callback_query(Registration.gender, F.data.startswith("gender:"))
async def process_gender(callback: CallbackQuery, state: FSMContext):
    gender = callback.data.split(":")[1]
    await state.update_data(gender=gender)
    await state.set_state(Registration.age)
    await callback.message.edit_text("Сколько тебе лет? (числом)")
    await callback.answer()


@router.message(Registration.age)
async def process_age(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Напиши возраст числом, например 19")
        return

    age = int(message.text)
    if age < MIN_AGE or age > MAX_AGE:
        await message.answer(f"Возраст должен быть от {MIN_AGE} до {MAX_AGE} лет.")
        return

    await state.update_data(age=age)
    await state.set_state(Registration.city)
    await message.answer("Из какого ты города?")


@router.message(Registration.city)
async def process_city(message: Message, state: FSMContext):
    city = message.text.strip()
    if len(city) < 2 or len(city) > 40:
        await message.answer("Название города слишком короткое или длинное. Попробуй ещё раз:")
        return

    await state.update_data(city=city)
    await state.set_state(Registration.institute)
    await message.answer("В каком ты институте ГУУ?")


@router.message(Registration.institute)
async def process_institute(message: Message, state: FSMContext):
    institute = message.text.strip()
    if len(institute) < 2 or len(institute) > 60:
        await message.answer("Название института должно быть от 2 до 60 символов. Попробуй ещё раз:")
        return

    await state.update_data(institute=institute)
    await state.set_state(Registration.program)
    await message.answer("Какое у тебя направление? (например, «Экономика»)")


@router.message(Registration.program)
async def process_program(message: Message, state: FSMContext):
    program = message.text.strip()
    if len(program) < 2 or len(program) > 80:
        await message.answer("Название направления должно быть от 2 до 80 символов. Попробуй ещё раз:")
        return

    await state.update_data(program=program)
    await state.set_state(Registration.course)
    await message.answer("На каком ты курсе? (числом)")


@router.message(Registration.course)
async def process_course(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Напиши курс числом, например 2")
        return

    course = int(message.text)
    if course < 1 or course > 6:
        await message.answer("Курс должен быть от 1 до 6.")
        return

    await state.update_data(course=course)
    await state.set_state(Registration.description)
    await message.answer(
        f"Расскажи немного о себе (до {MAX_DESCRIPTION_LENGTH} символов).\n"
        "Можно написать интересы, что ищешь, или просто пару предложений.\n\n"
        "Или нажми «Пропустить», если не хочешь писать описание.",
        reply_markup=skip_description_kb()
    )


@router.callback_query(Registration.description, F.data == "skip_description")
async def skip_description(callback: CallbackQuery, state: FSMContext):
    await state.update_data(description="")
    await state.set_state(Registration.photo)
    await callback.message.edit_text("Хорошо, описание пропущено.\nТеперь пришли своё фото (одно, лучшее).")
    await callback.answer()


@router.message(Registration.description)
async def process_description(message: Message, state: FSMContext):
    desc = message.text.strip()
    if len(desc) > MAX_DESCRIPTION_LENGTH:
        await message.answer(f"Слишком длинно. Максимум {MAX_DESCRIPTION_LENGTH} символов.")
        return

    await state.update_data(description=desc)
    await state.set_state(Registration.photo)
    await message.answer("Теперь пришли своё фото (одно, лучшее).")


@router.message(Registration.photo, F.photo)
async def process_photo(message: Message, state: FSMContext):
    photo_id = message.photo[-1].file_id
    data = await state.get_data()

    description = data.get("description", "")

    await create_or_update_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        name=data["name"],
        gender=data["gender"],
        age=data["age"],
        city=data["city"],
        institute=data.get("institute"),
        program=data.get("program"),
        course=data.get("course"),
        description=description,
        photo_id=photo_id
    )

    await state.clear()

    await message.answer(
        "Анкета создана! 🎉\n\n"
        "Теперь тебя могут лайкать другие студенты.\n"
        "Жми кнопку ниже:",
        reply_markup=main_menu_kb()
    )


@router.message(Registration.photo)
async def process_photo_invalid(message: Message):
    await message.answer("Пожалуйста, пришли именно фотографию.")
