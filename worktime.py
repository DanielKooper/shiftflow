"""Единый источник правды по рабочему времени: смена, обед, выходной."""

REST_WORDS = ("выход", "отдых", "отсып", "отгул", "свобод", "rest", "off", "dayoff")


def gross(t) -> float:
    """Длительность смены на работе (включая обед)."""
    return max(0.0, float(getattr(t, "hours", 0) or 0))


def break_hours(t) -> float:
    """Обед/перерыв в часах."""
    minutes = max(0, int(getattr(t, "break_minutes", 0) or 0))
    return min(gross(t), minutes / 60.0)


def is_rest(t) -> bool:
    if t is None:
        return False
    if bool(getattr(t, "is_rest", False)):
        return True
    if gross(t) <= 0:
        return True
    name = (getattr(t, "name", "") or "").lower()
    return any(w in name for w in REST_WORDS)


def net(t) -> float:
    """Часы, которые идут в рабочее время: смена минус обед, выходной = 0."""
    if is_rest(t):
        return 0.0
    return max(0.0, gross(t) - break_hours(t))


def fmt(h) -> str:
    h = float(h or 0)
    if abs(h - round(h)) < 0.05:
        return f"{int(round(h))} ч"
    return f"{h:.1f}".replace(".", ",") + " ч"


def fmt_minutes(minutes) -> str:
    minutes = max(0, int(minutes or 0))
    if minutes == 0:
        return "без обеда"
    if minutes % 60 == 0:
        return f"{minutes // 60} ч обед"
    if minutes > 60:
        return f"{minutes // 60} ч {minutes % 60} мин обед"
    return f"{minutes} мин обед"


def end_time(t):
    start = getattr(t, "start_time", None)
    if not start or gross(t) <= 0:
        return None
    try:
        h, m = map(int, start.split(":"))
    except Exception:
        return None
    total = h * 60 + m + int(round(gross(t) * 60))
    suffix = " (+1 день)" if total >= 24 * 60 else ""
    return f"{(total // 60) % 24:02d}:{total % 60:02d}{suffix}"


def summary(t) -> str:
    """«12 ч − 1 ч обед = 11 ч рабочих» или «выходной»."""
    if is_rest(t):
        return "выходной"
    g, b, n = gross(t), break_hours(t), net(t)
    if b > 0:
        return f"{fmt(g)} − {fmt(b)} = {fmt(n)} рабочих"
    return f"{fmt(n)} рабочих"