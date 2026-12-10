from aiogram.fsm.state import State, StatesGroup


class Registration(StatesGroup):
    name = State()
    gender = State()
    age = State()
    city = State()
    institute = State()
    program = State()
    course = State()
    description = State()
    photo = State()


class EditProfile(StatesGroup):
    name = State()
    age = State()
    city = State()
    description = State()
    photo = State()
