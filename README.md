# Бот прогноза погоды

Telegram-бот присылает текущую погоду, почасовой прогноз на 24 часа и прогноз на 3 дня. Данные берёт с [weatherapi.com](https://www.weatherapi.com/).

## Что умеет

- Город текстом: `Москва` или `погода в Казани`.
- Геолокация из Telegram.
- `/weather Казань` — погода в указанном городе.
- `/city Казань` — запомнить город. Дальше достаточно `/weather`.
- `/start` и `/help` — подсказка.

В ответе: температура и «ощущается как», влажность, ветер, давление в мм рт. ст., прогноз на 3 дня и 24 часа. Прошедшие часы не показываются. Запомненные города хранятся в `cities.json`.

## Запуск

Нужен Python 3.11 или новее.

1. Создайте бота у [@BotFather](https://t.me/BotFather) и скопируйте токен.
2. Зарегистрируйтесь на [weatherapi.com](https://www.weatherapi.com/) и скопируйте API key.
3. Скопируйте `.env.example` в `.env` и вставьте значения:

```
BOT_TOKEN=токен_от_BotFather
WEATHER_API_KEY=ключ_weatherapi
```

4. Установите зависимости и запусти бота:

```powershell
python -m pip install -r requirements.txt
python bot.py
```

Остановка — Ctrl+C.

## Автор

Казакевич Егор
GitHub: [Vosmoy4024](https://github.com/Vosmoy4024)
