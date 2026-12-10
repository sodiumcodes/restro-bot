"""Words stored cafe details into answers. Nothing here comes from the model."""

TEXT_TOPICS = {
    "opening_hours": ("Our opening hours", "our opening hours"),
    "parking": ("Parking", "parking"),
    "restroom": ("Restroom", "the restroom"),
    "charging_points": ("Charging points", "charging points"),
    "seating": ("Seating", "seating"),
    "payment_methods": ("We accept", "payment methods"),
}

# The password is never stored, so staff hand it out.
PASSWORD_ANSWER = "For the Wi-Fi password, just ask our staff."


def _unknown(subject: str) -> str:
    return f"I don't have anything listed about {subject}, so please ask our staff."


def _wifi_answer(wifi: bool | None, asks_password: bool) -> str:
    if wifi is False:
        return "No, we don't have Wi-Fi here, sorry."
    if wifi is None:
        return _unknown("Wi-Fi")
    return f"Yes, we have Wi-Fi. {PASSWORD_ANSWER}" if asks_password else "Yes, we have Wi-Fi."


def cafe_answers(topics: list[str], info: dict) -> list[str]:
    parts = []
    if "wifi" in topics:
        parts.append(_wifi_answer(info.get("wifi"), "wifi_password" in topics))
    elif "wifi_password" in topics:
        parts.append(_wifi_answer(False, True) if info.get("wifi") is False else PASSWORD_ANSWER)
    for topic, (label, subject) in TEXT_TOPICS.items():
        if topic not in topics:
            continue
        # Repeated as written: opening hours are not turned into "open now".
        value = str(info.get(topic) or "").strip().rstrip(".")
        parts.append(f"{label}: {value}." if value else _unknown(subject))
    return parts
