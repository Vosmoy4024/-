import json
import logging
import os
from datetime import datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv
from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

load_dotenv()

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

FORECAST_URL = "https://api.weatherapi.com/v1/forecast.json"
FORECAST_DAYS = 3
HOURLY_HOURS = 24
CITIES_PATH = Path(__file__).with_name("cities.json")
WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
WIND_DIR = {
    "N": "С",
    "NNE": "ССВ",
    "NE": "СВ",
    "ENE": "ВСВ",
    "E": "В",
    "ESE": "ВЮВ",
    "SE": "ЮВ",
    "SSE": "ЮЮВ",
    "S": "Ю",
    "SSW": "ЮЮЗ",
    "SW": "ЮЗ",
    "WSW": "ЗЮЗ",
    "W": "З",
    "WNW": "ЗСЗ",
    "NW": "СЗ",
    "NNW": "ССЗ",
}

HELP_TEXT = (
    "Напиши город — пришлю погоду, прогноз по часам на сутки и на 3 дня.\n"
    "Можно отправить геолокацию.\n\n"
    "/weather Москва — погода в городе\n"
    "/city Москва — запомнить город\n"
    "/weather — погода в запомненном городе\n"
    "/help — эта подсказка"
)


def load_cities() -> dict[str, str]:
    if not CITIES_PATH.exists():
        return {}
    try:
        data = json.loads(CITIES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("Не удалось прочитать %s", CITIES_PATH)
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key): str(value) for key, value in data.items()}


def save_city(user_id: int, city: str) -> None:
    cities = load_cities()
    cities[str(user_id)] = city
    CITIES_PATH.write_text(
        json.dumps(cities, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def condition_emoji(code: int) -> str:
    if code == 1000:
        return "☀️"
    if code == 1003:
        return "🌤️"
    if code in (1006, 1009):
        return "☁️"
    if code in (1030, 1135, 1147):
        return "🌫️"
    if code in (1087, 1273, 1276, 1279, 1282):
        return "⛈️"
    if code in (
        1066, 1069, 1072, 1114, 1117, 1204, 1207,
        1210, 1213, 1216, 1219, 1222, 1225, 1237,
        1249, 1252, 1255, 1258, 1261, 1264,
    ):
        return "❄️"
    if code in (
        1063, 1150, 1153, 1168, 1171, 1180, 1183, 1186,
        1189, 1192, 1195, 1198, 1201, 1240, 1243, 1246,
    ):
        return "🌧️"
    return ""


def temp_text(value: float) -> str:
    rounded = round(value)
    if rounded > 0:
        return f"+{rounded}°"
    return f"{rounded}°"


def upcoming_hours(data: dict) -> list[tuple[datetime, dict]]:
    local = (data.get("location") or {}).get("localtime") or ""
    try:
        now = datetime.strptime(local, "%Y-%m-%d %H:%M").replace(minute=0, second=0, microsecond=0)
    except ValueError:
        now = None

    hours: list[tuple[datetime, dict]] = []
    for day in data.get("forecast", {}).get("forecastday", []):
        for hour in day.get("hour") or []:
            raw = hour.get("time") or ""
            try:
                moment = datetime.strptime(raw, "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            if now is not None and moment < now:
                continue
            hours.append((moment, hour))
    return hours[:HOURLY_HOURS]


def format_report(data: dict) -> str:
    location = data["location"]
    current = data["current"]
    place = location.get("name") or "—"
    country = location.get("country") or ""
    title = f"{place}, {country}" if country else place
    condition = current.get("condition") or {}
    code = int(condition.get("code") or 0)
    text = condition.get("text") or "без описания"
    wind = WIND_DIR.get(current.get("wind_dir") or "", current.get("wind_dir") or "")
    pressure_mm = round(float(current.get("pressure_mb") or 0) * 0.750062)

    lines = [
        f"{condition_emoji(code)} {title}",
        f"Сейчас: {temp_text(current['temp_c'])}, ощущается как {temp_text(current['feelslike_c'])}",
        text,
        f"Влажность: {current.get('humidity', '—')}%",
        f"Ветер: {round(float(current.get('wind_kph') or 0))} км/ч {wind}".rstrip(),
        f"Давление: {pressure_mm} мм рт. ст.",
        "",
        "Прогноз:",
    ]

    for day in data.get("forecast", {}).get("forecastday", []):
        info = day.get("day") or {}
        day_condition = info.get("condition") or {}
        day_code = int(day_condition.get("code") or 0)
        day_text = day_condition.get("text") or ""
        try:
            day_date = datetime.strptime(day["date"], "%Y-%m-%d")
            label = f"{WEEKDAYS[day_date.weekday()]} {day_date.strftime('%d.%m')}"
        except (KeyError, ValueError):
            label = day.get("date", "—")
        chance = max(
            int(info.get("daily_chance_of_rain") or 0),
            int(info.get("daily_chance_of_snow") or 0),
        )
        lines.append(
            f"{condition_emoji(day_code)} {label}: "
            f"{temp_text(info['mintemp_c'])}…{temp_text(info['maxtemp_c'])}, "
            f"{day_text}, осадки {chance}%"
        )

    hourly = upcoming_hours(data)
    if hourly:
        lines.append("")
        lines.append("По часам:")
        last_date = None
        for moment, hour in hourly:
            if moment.date() != last_date:
                last_date = moment.date()
                lines.append(f"{WEEKDAYS[moment.weekday()]} {moment.strftime('%d.%m')}")
            condition = hour.get("condition") or {}
            code = int(condition.get("code") or 0)
            text = condition.get("text") or ""
            chance = max(
                int(hour.get("chance_of_rain") or 0),
                int(hour.get("chance_of_snow") or 0),
            )
            lines.append(
                f"{condition_emoji(code)} {moment.strftime('%H:%M')}  "
                f"{temp_text(hour['temp_c'])}  {text}, осадки {chance}%"
            )

    return "\n".join(lines)


def query_from_message(text: str | None) -> str:
    if not text:
        return ""
    cleaned = text.strip()
    lower = cleaned.lower()
    for prefix in ("погода в ", "погода ", "weather "):
        if lower.startswith(prefix):
            return cleaned[len(prefix):].strip()
    return cleaned


async def fetch_forecast(query: str) -> dict:
    key = os.getenv("WEATHER_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "Нет WEATHER_API_KEY. Добавь ключ с weatherapi.com в файл .env."
        )

    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            FORECAST_URL,
            params={
                "key": key,
                "q": query,
                "days": FORECAST_DAYS,
                "lang": "ru",
                "aqi": "no",
            },
        )

    if response.status_code == 400:
        message = "Город не найден. Напиши название ещё раз."
        try:
            error = response.json().get("error") or {}
            if error.get("code") != 1006 and error.get("message"):
                message = "Сервис погоды не принял запрос. Попробуй другой город."
        except ValueError:
            pass
        raise LookupError(message)

    if response.status_code in (401, 403):
        raise RuntimeError("Ключ weatherapi.com отклонён. Проверь WEATHER_API_KEY в .env.")

    response.raise_for_status()
    return response.json()


async def reply_weather(update: Update, query: str) -> None:
    message = update.message
    if message is None:
        return
    if len(query) < 2:
        await message.reply_text("Напиши город, например: Москва")
        return

    await message.chat.send_action("typing")
    try:
        data = await fetch_forecast(query)
    except LookupError as exc:
        await message.reply_text(str(exc))
        return
    except RuntimeError as exc:
        await message.reply_text(str(exc))
        return
    except httpx.HTTPError:
        logger.exception("Ошибка запроса к weatherapi")
        await message.reply_text("Не удалось получить погоду. Попробуй ещё раз через минуту.")
        return

    await message.reply_text(format_report(data))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    name = user.first_name if user and user.first_name else "друг"
    await update.message.reply_text(
        f"Привет, {name}!\n"
        "Я присылаю текущую погоду, прогноз по часам на сутки и на 3 дня.\n\n"
        f"{HELP_TEXT}"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(HELP_TEXT)


async def weather_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = " ".join(context.args).strip()
    if not query and update.effective_user:
        query = load_cities().get(str(update.effective_user.id), "")
    if not query:
        await update.message.reply_text("Напиши город: /weather Казань")
        return
    await reply_weather(update, query)


async def city_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    city = " ".join(context.args).strip()
    user = update.effective_user
    if not city or user is None:
        await update.message.reply_text("Напиши город: /city Санкт-Петербург")
        return
    save_city(user.id, city)
    await update.message.reply_text(f"Запомнил: {city}. Команда /weather покажет погоду там.")
    await reply_weather(update, city)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply_weather(update, query_from_message(update.message.text if update.message else None))


async def on_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    location = update.message.location if update.message else None
    if location is None:
        return
    await reply_weather(update, f"{location.latitude},{location.longitude}")


async def post_init(app: Application) -> None:
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Приветствие"),
            BotCommand("help", "Как пользоваться"),
            BotCommand("weather", "Погода в городе"),
            BotCommand("city", "Запомнить город"),
        ]
    )


def main() -> None:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit(
            "Нет BOT_TOKEN. Скопируй .env.example в .env и вставь токен от @BotFather."
        )
    if not os.getenv("WEATHER_API_KEY", "").strip():
        raise SystemExit(
            "Нет WEATHER_API_KEY. Зарегистрируйся на https://www.weatherapi.com/ "
            "и вставь ключ в .env."
        )

    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("weather", weather_command))
    app.add_handler(CommandHandler("city", city_command))
    app.add_handler(MessageHandler(filters.LOCATION, on_location))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    logger.info("Бот запущен. Остановка: Ctrl+C")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
