# app/services/wording.py
"""Tournures communes aux messages."""

from datetime import time


def clock_text(at: time) -> str:
    """« 7 h », « 7 h 05 », « minuit »"""
    if at.hour == at.minute == 0:
        return "minuit"
    return f"{at.hour} h {at.minute:02}" if at.minute else f"{at.hour} h"
