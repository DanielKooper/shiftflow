from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ZONES = [
    ("Europe/Kaliningrad", "Калининград"),
    ("Europe/Moscow", "Москва"),
    ("Europe/Samara", "Самара"),
    ("Asia/Yekaterinburg", "Екатеринбург"),
    ("Asia/Omsk", "Омск"),
    ("Asia/Novosibirsk", "Новосибирск"),
    ("Asia/Barnaul", "Барнаул"),
    ("Asia/Krasnoyarsk", "Красноярск"),
    ("Asia/Irkutsk", "Иркутск"),
    ("Asia/Chita", "Чита"),
    ("Asia/Yakutsk", "Якутск"),
    ("Asia/Vladivostok", "Владивосток"),
    ("Asia/Magadan", "Магадан"),
    ("Asia/Sakhalin", "Южно-Сахалинск"),
    ("Asia/Kamchatka", "Камчатка"),
    ("Europe/Kyiv", "Киев"),
    ("Europe/Minsk", "Минск"),
    ("Europe/Chisinau", "Кишинёв"),
    ("Asia/Almaty", "Алматы"),
    ("Asia/Tashkent", "Ташкент"),
    ("Asia/Baku", "Баку"),
    ("Asia/Tbilisi", "Тбилиси"),
    ("Asia/Yerevan", "Ереван"),
    ("Europe/Berlin", "Берлин"),
    ("Europe/Warsaw", "Варшава"),
    ("Europe/Istanbul", "Стамбул"),
    ("Asia/Dubai", "Дубай"),
    ("Asia/Bangkok", "Бангкок"),
    ("America/New_York", "Нью-Йорк"),
    ("UTC", "UTC"),
]

NAMES = [z[0] for z in ZONES]


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return ZoneInfo("UTC")


def valid(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except Exception:
        return False


def now(name: str) -> datetime:
    return datetime.now(zone(name))


def offset(name: str) -> str:
    d = now(name)
    delta = d.utcoffset() or timezone.utc.utcoffset(None)
    total = int(delta.total_seconds() // 60)
    sign = "+" if total >= 0 else "−"
    total = abs(total)
    h, m = divmod(total, 60)
    return f"UTC{sign}{h}" + (f":{m:02d}" if m else "")


def label(name: str) -> str:
    for z, title in ZONES:
        if z == name:
            return title
    return name.split("/")[-1].replace("_", " ")


def hhmm_ok(value: str) -> bool:
    try:
        h, m = value.split(":")
        return 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except Exception:
        return False