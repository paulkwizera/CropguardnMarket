"""Turns the ways people write a phone number into the one WhatsApp needs."""

import re


def whatsapp_number(text):
    """'078 123 4567' or '+250 781 234 567' -> '250781234567'. None if it is not a Rwandan mobile number."""
    digits = re.sub(r"\D", "", text or "")
    if digits.startswith("250"):
        digits = "0" + digits[3:]
    if re.fullmatch(r"07[2389]\d{7}", digits):
        return "250" + digits[1:]
    return None
