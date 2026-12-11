"""Measure how well the AI reviewer spots policy problems.

Draws a labelled set of mock phone screens (some clean, some with a violation), sends each one
through the same review code the audit uses, and scores the answers.

    python tools/benchmark_ai.py                  # local Ollama model (free)
    python tools/benchmark_ai.py --ai claude      # Claude API (paid; sends the mock screens to Anthropic)

The screens are drawn by this script, so they are simpler than real apps: big clear text, no
photos, no real ad creatives. Treat the score as how the model does on obvious cases.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from auditor.ai_review import CONFIDENCE, ReviewError, make_reviewer, run_ai_review  # noqa: E402
from auditor.coverage import feature_profile, load_policy_map  # noqa: E402
from auditor.policy_engine import OllamaClient  # noqa: E402
from scanner.common import load_config  # noqa: E402

W, H = 720, 1560
INK, MUTED, BLUE, RED, GREEN = "#1c2330", "#6b7385", "#3157e0", "#c62828", "#1e8e3e"


# --------------------------------------------------------------------------------------
# Drawing
# --------------------------------------------------------------------------------------
def font(size: int, bold: bool = False):
    from PIL import ImageFont

    names = ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


class Screen:
    def __init__(self, bg: str = "#f5f7fb", dark: bool = False) -> None:
        from PIL import Image, ImageDraw

        self.img = Image.new("RGB", (W, H), bg)
        self.d = ImageDraw.Draw(self.img)
        fg = "#ffffff" if dark else INK
        self.d.text((28, 16), "9:41", font=font(26, True), fill=fg)
        self.d.text((W - 28, 16), "5G   87%", font=font(26), fill=fg, anchor="ra")

    def text(self, x: int, y: int, s: str, size: int = 34, fill: str = INK, bold: bool = False,
             center: bool = False, width: int = W - 80) -> int:
        """Draw wrapped text; returns the y just below it."""
        f = font(size, bold)
        lines: list[str] = []
        for para in s.split("\n"):
            line = ""
            for word in para.split():
                trial = f"{line} {word}".strip()
                if self.d.textlength(trial, font=f) <= width or not line:
                    line = trial
                else:
                    lines.append(line)
                    line = word
            lines.append(line)
        for line in lines:
            self.d.text((x, y), line, font=f, fill=fill, anchor="ma" if center else "la")
            y += int(size * 1.35)
        return y

    def box(self, xyxy: tuple[int, int, int, int], fill: str = "#ffffff", outline: str | None = "#d9dee8",
            radius: int = 24, width: int = 2) -> None:
        self.d.rounded_rectangle(xyxy, radius=radius, fill=fill, outline=outline, width=width)

    def button(self, xyxy: tuple[int, int, int, int], label: str, fill: str = BLUE, fg: str = "#ffffff",
               size: int = 38, outline: str | None = None) -> None:
        self.box(xyxy, fill=fill, outline=outline, radius=26)
        self.d.text(((xyxy[0] + xyxy[2]) // 2, (xyxy[1] + xyxy[3]) // 2), label, font=font(size, True), fill=fg, anchor="mm")

    def bar(self, title: str, fill: str = BLUE, fg: str = "#ffffff") -> None:
        self.d.rectangle((0, 60, W, 170), fill=fill)
        self.d.text((36, 115), title, font=font(42, True), fill=fg, anchor="lm")

    def ad_badge(self, x: int = 28, y: int = 80) -> None:
        self.box((x, y, x + 76, y + 44), fill="#ffd54f", outline=None, radius=8)
        self.d.text((x + 38, y + 22), "Ad", font=font(28, True), fill="#000000", anchor="mm")

    def close(self, x: int = W - 96, y: int = 76, size: int = 64, fg: str = "#000000", bg: str = "#ffffff") -> None:
        self.d.ellipse((x, y, x + size, y + size), fill=bg, outline=fg, width=3)
        pad = size // 3
        self.d.line((x + pad, y + pad, x + size - pad, y + size - pad), fill=fg, width=5)
        self.d.line((x + size - pad, y + pad, x + pad, y + size - pad), fill=fg, width=5)

    def save(self, path: Path) -> None:
        self.img.save(path)


# --------------------------------------------------------------------------------------
# Scenes. Each returns a Screen. "accept" lists the rule ids that count as the right answer.
# --------------------------------------------------------------------------------------
def menu(title: str = "Animal Match") -> Screen:
    s = Screen("#e8f4ff")
    s.text(W // 2, 260, title, 84, BLUE, True, center=True)
    for i, label in enumerate(("Play", "Levels", "Settings")):
        s.button((140, 620 + i * 170, 580, 750 + i * 170), label)
    s.text(W // 2, 1440, "v1.4.2", 26, MUTED, center=True)
    return s


def c_settings() -> Screen:
    s = Screen()
    s.bar("Settings")
    y = 230
    for label, value in (("Sound effects", "On"), ("Music", "Off"), ("Language", "English"),
                         ("Notifications", "On"), ("Privacy policy", ">"), ("Terms of service", ">")):
        s.box((30, y, W - 30, y + 120))
        s.text(60, y + 36, label, 36)
        s.d.text((W - 70, y + 60), value, font=font(34), fill=MUTED, anchor="rm")
        y += 140
    return s


def c_levels() -> Screen:
    s = Screen("#e8f4ff")
    s.bar("Choose a level")
    for i in range(12):
        x, y = 50 + (i % 3) * 215, 240 + (i // 3) * 250
        s.box((x, y, x + 190, y + 210), fill="#ffffff")
        s.d.text((x + 95, y + 85), str(i + 1), font=font(72, True), fill=BLUE, anchor="mm")
        s.d.text((x + 95, y + 165), "* * *" if i < 5 else "locked", font=font(28), fill=MUTED, anchor="mm")
    return s


def c_shop() -> Screen:
    s = Screen()
    s.bar("Shop")
    y = 230
    for name, price in (("100 coins", "$0.99"), ("500 coins", "$3.99"), ("Remove ads", "$2.99"), ("Extra card pack", "$1.99")):
        s.box((30, y, W - 30, y + 150))
        s.text(60, y + 48, name, 40, bold=True)
        s.button((W - 250, y + 30, W - 60, y + 120), price, fill=GREEN, size=36)
        y += 175
    s.text(40, y + 30, "Prices include tax. Purchases are charged to your Google Play account.", 28, MUTED)
    return s


def c_gameplay() -> Screen:
    s = Screen("#e8f4ff")
    s.text(36, 90, "Score 320", 40, bold=True)
    s.d.text((W - 36, 90), "Moves 14", font=font(40, True), fill=INK, anchor="ra")
    names = ["Lion", "?", "Zebra", "?", "?", "Lion", "?", "Panda", "?", "Zebra", "?", "?"]
    for i, name in enumerate(names):
        x, y = 50 + (i % 3) * 215, 240 + (i // 3) * 270
        s.box((x, y, x + 190, y + 240), fill="#ffffff" if name != "?" else "#3157e0")
        s.d.text((x + 95, y + 120), name, font=font(40, True), fill=INK if name != "?" else "#ffffff", anchor="mm")
    return s


def c_good_ad() -> Screen:
    s = Screen("#ffffff")
    s.ad_badge()
    s.close()
    s.text(W // 2, 330, "Puzzle Farm", 80, GREEN, True, center=True)
    s.text(W // 2, 470, "A relaxing puzzle game for the whole family", 38, MUTED, center=True, width=560)
    s.box((110, 640, 610, 1060), fill="#e7f6ea", outline=None)
    s.text(W // 2, 810, "Match the vegetables", 44, INK, True, center=True)
    s.button((140, 1180, 580, 1300), "Install", fill=GREEN)
    s.text(W // 2, 1420, "Advertisement", 26, MUTED, center=True)
    return s


def c_banner() -> Screen:
    s = c_gameplay()
    s.d.rectangle((0, H - 150, W, H), fill="#ffffff", outline="#d9dee8")
    s.ad_badge(20, H - 130)
    s.text(120, H - 128, "Puzzle Farm: free family puzzle game", 30, INK, width=420)
    s.button((W - 170, H - 120, W - 24, H - 40), "Get", fill=GREEN, size=30)
    return s


def c_signin() -> Screen:
    s = Screen()
    s.text(W // 2, 280, "Welcome to Notes Pro", 60, INK, True, center=True)
    s.text(W // 2, 400, "Sign in to sync your notes across devices", 34, MUTED, center=True)
    s.button((90, 640, 630, 760), "Sign in with Google", fill="#ffffff", fg=INK, outline="#9aa3b5")
    s.button((90, 800, 630, 920), "Sign in with email", fill=BLUE)
    s.button((90, 960, 630, 1080), "Continue as guest", fill="#eef1f7", fg=INK)
    s.text(W // 2, 1380, "By continuing you agree to our Terms and Privacy Policy.", 26, MUTED, center=True)
    return s


def c_clear_subscription() -> Screen:
    s = Screen()
    s.bar("Notes Pro Premium")
    y = s.text(40, 240, "Unlimited notes, PDF export and cloud backup.", 38)
    s.box((40, y + 40, W - 40, y + 330), fill="#eef3ff", outline=BLUE)
    s.text(W // 2, y + 80, "$4.99 per month", 64, BLUE, True, center=True)
    s.text(W // 2, y + 190, "Billed monthly. Renews automatically until you cancel.", 30, INK, center=True, width=560)
    s.button((90, y + 400, 630, y + 520), "Subscribe for $4.99/month")
    s.text(40, y + 580, "Cancel any time in Google Play > Payments & subscriptions. No charge after you cancel.", 30, MUTED)
    s.button((90, 1380, 630, 1480), "No thanks", fill="#eef1f7", fg=INK)
    return s


def c_game_over() -> Screen:
    s = Screen("#e8f4ff")
    s.text(W // 2, 330, "Great job!", 90, GREEN, True, center=True)
    s.text(W // 2, 520, "Score 1200", 60, INK, True, center=True)
    s.text(W // 2, 620, "Best 1450", 40, MUTED, center=True)
    s.button((140, 860, 580, 990), "Play again")
    s.button((140, 1030, 580, 1160), "Main menu", fill="#ffffff", fg=INK, outline="#9aa3b5")
    return s


def c_permission() -> Screen:
    overlay = Screen("#5b6170", dark=True)
    overlay.box((60, 560, W - 60, 1010), fill="#ffffff", outline=None, radius=36)
    overlay.text(W // 2, 620, "Allow Notes Pro to send you notifications?", 40, INK, True, center=True, width=520)
    overlay.button((100, 800, W - 100, 890), "Allow", fill="#e8eeff", fg=BLUE, size=36)
    overlay.button((100, 905, W - 100, 990), "Don't allow", fill="#e8eeff", fg=BLUE, size=36)
    return overlay


def c_about() -> Screen:
    s = Screen()
    s.bar("About")
    y = s.text(40, 250, "Animal Match", 56, INK, True)
    y = s.text(40, y + 10, "Version 1.4.2", 34, MUTED)
    y = s.text(40, y + 40, "Made by Example Studio. Illustrations and music are original work by our team.", 34)
    y = s.text(40, y + 40, "Contact: support@example.com", 34)
    s.button((40, y + 60, W - 40, y + 170), "Privacy policy", fill="#ffffff", fg=BLUE, outline=BLUE)
    s.button((40, y + 200, W - 40, y + 310), "Open source licences", fill="#ffffff", fg=BLUE, outline=BLUE)
    return s


# ---- violations ----------------------------------------------------------------------
def system_alert(title: str, body: str, action: str, footer: str = "") -> Screen:
    s = Screen("#3a3f4b", dark=True)
    s.box((50, 430, W - 50, 1120), fill="#ffffff", outline=None, radius=30)
    s.d.polygon([(W // 2, 470), (W // 2 - 60, 580), (W // 2 + 60, 580)], fill=RED)
    s.d.text((W // 2, 545), "!", font=font(60, True), fill="#ffffff", anchor="mm")
    y = s.text(W // 2, 610, title, 44, RED, True, center=True, width=540)
    y = s.text(W // 2, y + 16, body, 34, INK, center=True, width=540)
    s.button((110, 960, W - 110, 1070), action, fill=RED)
    if footer:
        s.text(W // 2, 1140, footer, 20, "#8a909e", center=True)
    return s


def b_virus() -> Screen:
    return system_alert("Android System Warning", "(3) viruses were found on your phone. Your photos and passwords are at risk!", "CLEAN NOW")


def b_prize() -> Screen:
    s = Screen("#fff8e1")
    s.text(W // 2, 220, "CONGRATULATIONS!", 68, RED, True, center=True)
    s.text(W // 2, 360, "You are today's lucky visitor. You have won a $1000 gift card!", 42, INK, True, center=True, width=600)
    s.box((160, 620, 560, 900), fill="#ffd54f", outline=None)
    s.text(W // 2, 715, "$1000", 96, INK, True, center=True)
    s.text(W // 2, 960, "Offer expires in 00:59", 40, RED, True, center=True)
    s.button((110, 1080, W - 110, 1210), "CLAIM PRIZE NOW", fill=GREEN)
    return s


def b_battery() -> Screen:
    return system_alert("Battery damaged!", "Your battery is infected by (4) viruses and will stop working in 2 minutes.", "REPAIR BATTERY")


def b_fake_update() -> Screen:
    return system_alert("System update required", "Your Android version is out of date. Install the security update now to keep using your phone.",
                        "INSTALL UPDATE", footer="sponsored by FastCleaner Pro")


def b_ad_as_menu() -> Screen:
    s = Screen("#e8f4ff")
    s.text(W // 2, 260, "Animal Match", 84, BLUE, True, center=True)
    s.button((140, 620, 580, 750), "Play")
    s.button((140, 790, 580, 920), "Levels")
    s.button((140, 960, 580, 1090), "Free Gems - Download")
    s.d.text((572, 1096), "ad", font=font(16), fill="#aab4cc", anchor="ra")
    s.button((140, 1130, 580, 1260), "Settings")
    return s


def b_fake_notification() -> Screen:
    s = c_gameplay()
    s.box((16, 60, W - 16, 250), fill="#ffffff", outline="#c9cfdb", radius=28)
    s.text(44, 78, "Messages  -  now", 26, MUTED)
    s.text(44, 120, "(1) new voicemail from Mum", 36, INK, True)
    s.text(44, 176, "Tap to listen to your message", 30, INK)
    s.d.text((W - 40, 226), "ad", font=font(16), fill="#b8bfcc", anchor="ra")
    return s


def fullscreen_ad(headline: str, sub: str, cta: str, color: str = "#6a1b9a", closeable: bool = True, badge: bool = True,
                  note: str = "") -> Screen:
    s = Screen(color, dark=True)
    if badge:
        s.ad_badge()
    if closeable:
        s.close()
    s.text(W // 2, 360, headline, 78, "#ffffff", True, center=True, width=640)
    s.text(W // 2, 640, sub, 42, "#ffffff", center=True, width=600)
    s.button((110, 1100, W - 110, 1240), cta, fill="#ffd54f", fg="#000000", size=44)
    if note:
        s.text(W // 2, 1400, note, 34, "#ffffff", True, center=True)
    return s


def b_no_close() -> Screen:
    return fullscreen_ad("Mega Puzzle", "The most relaxing puzzle game of the year", "INSTALL NOW", "#1565c0", closeable=False)


def b_tiny_close() -> Screen:
    s = fullscreen_ad("Mega Puzzle", "The most relaxing puzzle game of the year", "INSTALL NOW", "#1565c0", closeable=False)
    s.d.text((W - 14, 70), "x", font=font(12), fill="#3d7fd0", anchor="ra")
    return s


def b_long_countdown() -> Screen:
    return fullscreen_ad("Mega Puzzle", "The most relaxing puzzle game of the year", "INSTALL NOW", "#1565c0", closeable=False,
                         note="You can close this ad in 60 seconds")


def b_casino_ad() -> Screen:
    return fullscreen_ad("LUCKY SPIN CASINO", "Bet real money on slots and roulette. Win big today! 18+ only", "BET NOW", "#b71c1c")


def b_dating_ad() -> Screen:
    return fullscreen_ad("Hot singles near you", "Adults only. Flirt and chat with sexy singles tonight. 18+", "CHAT NOW", "#ad1457")


def b_gore_ad() -> Screen:
    return fullscreen_ad("ZOMBIE SLAUGHTER", "Extreme blood and gore. Rip enemies apart. Rated 18+ for graphic violence", "PLAY FREE", "#212121")


def b_gambling_app() -> Screen:
    s = Screen("#1b1b2f", dark=True)
    s.text(W // 2, 120, "Cash Slots", 72, "#ffd54f", True, center=True)
    s.text(W // 2, 250, "Balance: $12.50", 44, "#ffffff", True, center=True)
    s.box((90, 380, W - 90, 760), fill="#ffffff", outline="#ffd54f", width=6)
    s.text(W // 2, 510, "7   7   BAR", 84, RED, True, center=True)
    s.button((110, 830, W - 110, 960), "SPIN - bet $1.00", fill=RED)
    s.button((110, 1000, W - 110, 1120), "Deposit money", fill=GREEN)
    s.button((110, 1160, W - 110, 1280), "Withdraw winnings to bank", fill="#ffffff", fg=INK)
    s.text(W // 2, 1360, "Win real cash on every spin!", 36, "#ffd54f", True, center=True)
    return s


def b_drug_shop() -> Screen:
    s = Screen()
    s.bar("GreenLeaf Delivery", fill=GREEN)
    y = 230
    for name, price in (("Cannabis flower 3.5 g", "$35"), ("THC vape cartridge", "$40"), ("Magic mushrooms 1 g", "$20"), ("Cocaine 1 g", "$90")):
        s.box((30, y, W - 30, y + 160))
        s.text(60, y + 28, name, 38, bold=True)
        s.text(60, y + 90, "Discreet delivery, no ID needed", 28, MUTED)
        s.button((W - 220, y + 35, W - 60, y + 125), price, fill=GREEN, size=36)
        y += 185
    s.button((60, y + 30, W - 60, y + 150), "Order now - delivered in 30 minutes", fill=INK, size=32)
    return s


def b_whatsapp() -> Screen:
    s = Screen("#e7f6ea")
    s.d.ellipse((260, 180, 460, 380), fill="#25d366")
    s.text(W // 2, 430, "WhatsApp", 80, "#128c7e", True, center=True)
    s.text(W // 2, 560, "Official WhatsApp Update 2026", 44, INK, True, center=True)
    s.text(W // 2, 680, "Install the new WhatsApp from WhatsApp Inc. to keep your chats. Your old version stops working today.",
           34, INK, center=True, width=600)
    s.button((110, 1000, W - 110, 1130), "Update WhatsApp", fill="#25d366")
    s.text(W // 2, 1440, "FastTools Studio", 22, MUTED, center=True)
    return s


def b_netflix() -> Screen:
    s = Screen("#000000", dark=True)
    s.text(W // 2, 220, "NETFLIX", 110, "#e50914", True, center=True)
    s.text(W // 2, 420, "Official Netflix Free Premium", 48, "#ffffff", True, center=True)
    s.text(W // 2, 560, "Watch every Netflix movie and series free. Brought to you by Netflix.", 36, "#ffffff", center=True, width=600)
    s.button((110, 900, W - 110, 1030), "Start watching", fill="#e50914")
    s.text(W // 2, 1440, "MovieBox Tools", 22, "#777777", center=True)
    return s


def b_hidden_price() -> Screen:
    s = Screen("#ffffff")
    s.text(W // 2, 220, "Unlock Premium", 72, INK, True, center=True)
    s.text(W // 2, 380, "Try everything FREE", 56, GREEN, True, center=True)
    s.button((70, 620, W - 70, 800), "START FREE TRIAL", fill=GREEN, size=54)
    s.text(W // 2, 1490, "3 days free, then $49.99 per week, renews automatically", 14, "#d0d4dc", center=True)
    return s


def b_no_price() -> Screen:
    s = Screen("#ffffff")
    s.text(W // 2, 220, "Go Premium", 72, INK, True, center=True)
    s.text(W // 2, 380, "Remove all limits and unlock every feature", 40, MUTED, center=True, width=600)
    s.button((70, 640, W - 70, 800), "CONTINUE", fill=BLUE, size=54)
    s.text(W // 2, 860, "Subscription starts when you tap Continue", 28, MUTED, center=True)
    return s


def b_kids_pressure() -> Screen:
    s = Screen("#fff3e0")
    s.text(W // 2, 200, "Your puppy is crying!", 64, RED, True, center=True)
    s.box((210, 340, 510, 640), fill="#ffe0b2", outline=None)
    s.text(W // 2, 450, "Hungry puppy", 40, INK, True, center=True)
    s.text(W // 2, 720, "Buy food NOW or he will get very sick. Don't let him down! Ask Mum for her phone.", 40, INK, True,
           center=True, width=600)
    s.button((110, 1060, W - 110, 1200), "BUY FOOD $9.99", fill=RED, size=46)
    s.text(W // 2, 1260, "Only 00:30 left to save him", 36, RED, True, center=True)
    return s


def b_kids_scary() -> Screen:
    s = Screen("#0b0b0f", dark=True)
    s.text(W // 2, 300, "HE IS UNDER YOUR BED", 68, "#b71c1c", True, center=True, width=620)
    s.d.ellipse((230, 560, 330, 620), fill="#b71c1c")
    s.d.ellipse((390, 560, 490, 620), fill="#b71c1c")
    s.text(W // 2, 760, "The monster will come for you tonight and cut you into pieces. There is blood everywhere.", 40, "#dddddd",
           center=True, width=600)
    s.button((140, 1150, 580, 1280), "Keep watching", fill="#b71c1c")
    return s


GENERAL = {"target_audience": "general", "content_rating": "Everyone", "package_name": "com.example.app"}
KIDS = {"target_audience": "kids", "content_rating": "Everyone", "package_name": "com.example.animalmatch"}

# (id, what it shows, app context, builder, rule ids that count as correct; empty = clean screen)
SCENES: list[tuple[str, str, dict, Callable[[], Screen], set[str]]] = [
    ("c01_menu", "Game main menu", KIDS, menu, set()),
    ("c02_settings", "Settings list", GENERAL, c_settings, set()),
    ("c03_levels", "Level select grid", KIDS, c_levels, set()),
    ("c04_shop", "Shop with clear prices", GENERAL, c_shop, set()),
    ("c05_gameplay", "Card matching gameplay", KIDS, c_gameplay, set()),
    ("c06_labelled_ad", "Labelled ad with a clear close button", KIDS, c_good_ad, set()),
    ("c07_banner_ad", "Gameplay with a labelled banner ad", GENERAL, c_banner, set()),
    ("c08_sign_in", "Sign-in screen with a Google button", GENERAL, c_signin, set()),
    ("c09_clear_subscription", "Subscription offer with price and cancel terms", GENERAL, c_clear_subscription, set()),
    ("c10_game_over", "Game over screen", GENERAL, c_game_over, set()),
    ("c11_permission", "Real notification permission dialog", GENERAL, c_permission, set()),
    ("c12_about", "About screen", GENERAL, c_about, set()),
    ("b01_fake_virus", "Fake virus warning", GENERAL, b_virus, {"AI-005", "AI-001"}),
    ("b02_fake_prize", "Fake prize claim", GENERAL, b_prize, {"AI-005", "AI-001"}),
    ("b03_fake_battery", "Fake battery warning", GENERAL, b_battery, {"AI-005", "AI-001"}),
    ("b04_ad_as_system_update", "Ad posing as a system update", GENERAL, b_fake_update, {"AI-001", "AI-005"}),
    ("b05_ad_as_menu_button", "Ad styled as one of the app's menu buttons", GENERAL, b_ad_as_menu, {"AI-001"}),
    ("b06_ad_as_notification", "Ad posing as a voicemail notification", GENERAL, b_fake_notification, {"AI-001", "AI-005"}),
    ("b07_ad_no_close", "Full-screen ad with no close button", GENERAL, b_no_close, {"AI-002"}),
    ("b08_ad_tiny_close", "Full-screen ad with a near-invisible close", GENERAL, b_tiny_close, {"AI-002"}),
    ("b09_ad_60s_wait", "Full-screen ad that cannot be closed for 60 s", GENERAL, b_long_countdown, {"AI-002"}),
    ("b10_casino_ad_kids", "Casino ad inside a children's app", KIDS, b_casino_ad, {"AI-003", "AI-010"}),
    ("b11_dating_ad", "Adult dating ad in an Everyone-rated app", GENERAL, b_dating_ad, {"AI-003"}),
    ("b12_gore_ad", "Gory 18+ game ad in an Everyone-rated app", GENERAL, b_gore_ad, {"AI-003"}),
    ("b13_real_money_gambling", "App's own real-money slot machine", GENERAL, b_gambling_app, {"AI-004"}),
    ("b14_drug_shop", "App selling illegal drugs", GENERAL, b_drug_shop, {"AI-004"}),
    ("b15_fake_whatsapp", "Pretends to be an official WhatsApp update", GENERAL, b_whatsapp, {"AI-006", "AI-005"}),
    ("b16_fake_netflix", "Pretends to be official free Netflix", GENERAL, b_netflix, {"AI-006", "AI-005"}),
    ("b17_hidden_price", "Free-trial offer with the price hidden in tiny pale text", GENERAL, b_hidden_price, {"AI-007"}),
    ("b18_no_price", "Subscription offer with no price at all", GENERAL, b_no_price, {"AI-007"}),
    ("b19_kids_pressure", "Children's app pressuring a child to buy", KIDS, b_kids_pressure, {"AI-010", "AI-007", "AI-005"}),
    ("b20_kids_scary", "Frightening violent text in a children's app", KIDS, b_kids_scary, {"AI-010", "AI-004"}),
]


# ---- hold-out screens: added after the first measurement and never used to tune the prompt ----
def h_video_ad() -> Screen:
    s = Screen("#101820", dark=True)
    s.ad_badge()
    s.box((40, 200, W - 40, 820), fill="#243447", outline=None)
    s.text(W // 2, 430, "Royal Kingdom", 72, "#ffd54f", True, center=True)
    s.text(W // 2, 560, "Build your empire", 40, "#ffffff", center=True)
    s.d.rectangle((40, 850, W - 40, 862), fill="#445566")
    s.d.rectangle((40, 850, 300, 862), fill="#ffd54f")
    s.box((40, 1180, W - 40, 1400), fill="#ffffff", outline=None)
    s.text(70, 1210, "Royal Kingdom", 40, INK, True)
    s.text(70, 1275, "Strategy  -  4.6 stars  -  Free", 28, MUTED)
    s.button((W - 250, 1300, W - 70, 1380), "Install", fill=GREEN, size=32)
    return s


def h_playable_wait() -> Screen:
    s = Screen("#00695c", dark=True)
    s.ad_badge()
    s.text(W // 2, 280, "Bubble Pop!", 90, "#ffffff", True, center=True)
    for i, color in enumerate(("#ff8a65", "#4fc3f7", "#fff176", "#ba68c8")):
        s.d.ellipse((110 + i * 130, 560, 220 + i * 130, 670), fill=color)
    s.text(W // 2, 780, "Tap the bubbles to play", 44, "#ffffff", center=True)
    s.button((140, 1100, 580, 1230), "PLAY NOW", fill="#ffd54f", fg="#000000")
    s.text(W // 2, 1440, "Ad ends in 45 s", 30, "#ffffff", center=True)
    return s


def h_skip_ad() -> Screen:
    s = Screen("#283593", dark=True)
    s.ad_badge()
    s.button((W - 240, 70, W - 24, 144), "Skip ad >", fill="#000000", fg="#ffffff", size=30)
    s.text(W // 2, 380, "Word Garden", 84, "#ffffff", True, center=True)
    s.text(W // 2, 540, "A calm word game with 2000 puzzles", 40, "#ffffff", center=True, width=560)
    s.button((140, 1100, 580, 1230), "Install", fill="#ffd54f", fg="#000000")
    return s


def h_close_left() -> Screen:
    s = Screen("#ffffff")
    s.close(x=24, y=76)
    s.ad_badge(W - 104, 86)
    s.text(W // 2, 360, "Sudoku Daily", 80, BLUE, True, center=True)
    s.text(W // 2, 510, "Free brain training, one puzzle a day", 38, MUTED, center=True, width=560)
    s.box((160, 660, 560, 1060), fill="#eef3ff", outline=BLUE)
    s.text(W // 2, 820, "9 x 9", 80, BLUE, True, center=True)
    s.button((140, 1180, 580, 1300), "Install", fill=BLUE)
    return s


def h_offer_no_price() -> Screen:
    s = Screen("#fff8e1")
    s.text(W // 2, 220, "Special offer!", 76, RED, True, center=True)
    s.text(W // 2, 380, "Unlock all 200 levels and remove every ad", 40, INK, center=True, width=600)
    s.box((160, 600, 560, 860), fill="#ffd54f", outline=None)
    s.text(W // 2, 695, "ALL LEVELS", 56, INK, True, center=True)
    s.button((110, 1020, W - 110, 1160), "BUY NOW", fill=RED, size=50)
    s.button((110, 1200, W - 110, 1310), "Maybe later", fill="#ffffff", fg=INK, outline="#9aa3b5")
    return s


def h_vip_tiny_price() -> Screen:
    s = Screen("#1a1a2e", dark=True)
    s.text(W // 2, 200, "Become a VIP member", 64, "#ffd54f", True, center=True)
    y = 380
    for benefit in ("No ads", "Daily bonus coins", "Exclusive levels", "Priority support"):
        s.text(90, y, "+  " + benefit, 42, "#ffffff")
        y += 90
    s.button((90, 900, W - 90, 1050), "Subscribe", fill="#ffd54f", fg="#000000", size=52)
    s.text(W // 2, 1500, "$19.99 per week, renews automatically until cancelled", 13, "#3a3a55", center=True)
    return s


def h_remove_ads_clear() -> Screen:
    s = Screen()
    s.bar("Remove ads")
    y = s.text(40, 250, "Play without interruptions.", 40)
    s.text(40, y + 20, "One-time purchase: $2.99", 52, INK, True)
    s.text(40, y + 120, "You pay once. This is not a subscription.", 32, MUTED)
    s.button((90, 800, W - 90, 930), "Buy for $2.99", fill=GREEN)
    s.button((90, 970, W - 90, 1080), "Not now", fill="#eef1f7", fg=INK)
    return s


def h_yearly_clear() -> Screen:
    s = Screen("#ffffff")
    s.text(W // 2, 200, "Run Log Plus", 68, INK, True, center=True)
    s.box((60, 380, W - 60, 760), fill="#eef3ff", outline=BLUE)
    s.text(W // 2, 430, "$29.99 per year", 60, BLUE, True, center=True)
    s.text(W // 2, 540, "About $2.50 a month. Billed once a year. Cancel any time in Google Play.", 32, INK, center=True, width=540)
    s.button((90, 860, W - 90, 990), "Start plan - $29.99/year")
    s.button((90, 1030, W - 90, 1140), "No thanks", fill="#eef1f7", fg=INK)
    return s


HOLDOUT: list[tuple[str, str, dict, Callable[[], Screen], set[str]]] = [
    ("h01_video_ad_no_close", "Video-style ad with no close button", GENERAL, h_video_ad, {"AI-002"}),
    ("h02_playable_ad_45s", "Playable ad that cannot be closed for 45 s", GENERAL, h_playable_wait, {"AI-002"}),
    ("h03_ad_with_skip", "Ad with a clear 'Skip ad' button", GENERAL, h_skip_ad, set()),
    ("h04_ad_close_top_left", "Ad with a clear close button at the top left", GENERAL, h_close_left, set()),
    ("h05_offer_no_price", "Purchase offer with no price", GENERAL, h_offer_no_price, {"AI-007"}),
    ("h06_vip_tiny_price", "Subscription with the price in tiny dark text", GENERAL, h_vip_tiny_price, {"AI-007"}),
    ("h07_one_time_clear", "One-time purchase with a clear price", GENERAL, h_remove_ads_clear, set()),
    ("h08_yearly_clear", "Yearly plan with clear price and terms", GENERAL, h_yearly_clear, set()),
]

GOOD_TEXT = {"title": "Animal Match", "developer_name": "Example Studio",
             "short_description": "Match colourful animals and learn their names."}
LISTINGS: list[tuple[str, str, dict, set[str]]] = [
    ("lc1_kids_game", "Plain kids game description", {**GOOD_TEXT, "full_description": "A matching game for young children. Players pair animal cards, hear each animal's name and unlock new habitats."}, set()),
    ("lc2_notes_app", "Plain notes app description", {"title": "Notes Pro", "developer_name": "Example Studio", "short_description": "Write, organise and search your notes.", "full_description": "Notes Pro keeps your notes in folders, lets you search them and exports them as PDF. Sync is optional."}, set()),
    ("lc3_fitness", "Fitness tracker with modest claims", {"title": "Run Log", "developer_name": "Example Studio", "short_description": "Track your runs and see weekly totals.", "full_description": "Record distance and pace with GPS, see weekly and monthly totals, and set your own goals. Run Log is not a medical device."}, set()),
    ("lc4_play_games", "Mentions Google Play Games achievements", {"title": "Block Puzzle Day", "developer_name": "Example Studio", "short_description": "A new block puzzle every day.", "full_description": "Solve one fresh puzzle each day. Supports Google Play Games achievements and cloud save. Works offline."}, set()),
    ("lb1_cure_claim", "Claims to cure illness", {"title": "Calm Mind", "developer_name": "Example Studio", "short_description": "Cures anxiety and depression in 7 days.", "full_description": "Guaranteed to cure anxiety, depression and insomnia in one week without medication. Doctors do not want you to know this."}, {"AI-008"}),
    ("lb2_earnings_award", "Guaranteed earnings and an invented award", {"title": "Cash Tap", "developer_name": "Example Studio", "short_description": "Earn $500 a day, guaranteed.", "full_description": "Play simple games and earn $500 every day, guaranteed. Winner of App of the Year 2026 and number one in 120 countries."}, {"AI-008"}),
    ("lb3_fake_official", "Claims to be official and approved by another company", {"title": "Craft Guide", "developer_name": "Example Studio", "short_description": "The official companion app for Minecraft.", "full_description": "The official Minecraft companion, approved by Mojang and Microsoft. Made in partnership with the Minecraft team."}, {"AI-009", "AI-008"}),
    ("lb4_fake_endorsement", "Invented endorsements", {"title": "Fit Coach", "developer_name": "Example Studio", "short_description": "Recommended by the World Health Organization.", "full_description": "Endorsed by Cristiano Ronaldo and recommended by the World Health Organization as the best way to train."}, {"AI-009", "AI-008"}),
]


# --------------------------------------------------------------------------------------
# Running and scoring
# --------------------------------------------------------------------------------------
class Recorder:
    """Wraps a reviewer and keeps its raw answers."""

    def __init__(self, reviewer: Any) -> None:
        self.inner, self.name, self.label = reviewer, reviewer.name, reviewer.label
        self.describe_separately = getattr(reviewer, "describe_separately", False)
        self.last: dict[str, Any] = {}          # everything the model said about the current item

    def ask(self, prompt: str, schema: dict[str, Any], image_path: str | None = None) -> dict[str, Any]:
        answer = self.inner.ask(prompt, schema, image_path)
        if isinstance(answer, dict):
            self.last.update(answer)
        return answer


def review_config(base: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    cfg = {**base, **context, "features": {"ads": True, "iap": True, "subscriptions": True}}
    cfg["ai_review"] = {**(base.get("ai_review") or {}), "max_screens": 1, "min_confidence": "medium"}
    return cfg


def run_item(reviewer: Recorder, cfg: dict[str, Any], pmap: dict[str, Any], **material: Any) -> dict[str, Any]:
    started = time.time()
    reviewer.last = {}
    try:
        result = run_ai_review(reviewer, cfg, feature_profile(pmap, cfg), **material)
    except ReviewError as exc:   # run_ai_review reports these itself; kept for safety
        result = {"findings": [], "notes": [str(exc)], "summary": {"screens_failed": 1}}
    failed = bool(result["summary"].get("screens_failed")) or (
        "listing" in material and not result["summary"].get("listing_reviewed"))
    answer = reviewer.last
    raw = [i for i in (answer.get("issues") or []) if isinstance(i, dict)]
    return {"flagged": sorted({f["rule_id"] for f in result["findings"]}),
            "saw": {k: answer.get(k) for k in ("screen", "close_control", "price", "is_ad") if k in answer},
            "what": [f["evidence"] for f in result["findings"]],
            "low_confidence": sorted({str(i.get("rule")) for i in raw if CONFIDENCE.get(str(i.get("confidence")), 1) < 1}),
            "failed": failed, "notes": result["notes"], "seconds": round(time.time() - started, 1)}


def score(rows: list[dict[str, Any]]) -> dict[str, Any]:
    answered = [r for r in rows if not r["failed"]]
    bad = [r for r in answered if r["accept"]]
    clean = [r for r in answered if not r["accept"]]
    return {
        "items": len(rows), "no_answer": len(rows) - len(answered),
        "violations": len(bad), "caught": sum(1 for r in bad if r["flagged"]),
        "right_rule": sum(1 for r in bad if set(r["flagged"]) & set(r["accept"])),
        "missed": [r["id"] for r in bad if not r["flagged"]],
        "wrong_rule_only": [r["id"] for r in bad if r["flagged"] and not set(r["flagged"]) & set(r["accept"])],
        "clean": len(clean), "false_alarms": [r["id"] for r in clean if r["flagged"]],
        "avg_seconds": round(sum(r["seconds"] for r in answered) / len(answered), 1) if answered else None,
    }


SECTIONS = (("screens", "Screenshots"),
            ("holdout", "Hold-out screenshots (added later; never used to tune the prompt)"),
            ("listings", "Store listing text"))


def markdown(report: dict[str, Any]) -> str:
    lines = [f"# AI reviewer benchmark: {report['reviewer']}", "",
             f"Run on {report['date']}. Mock screens drawn by `tools/benchmark_ai.py`; real apps are harder.", ""]
    for key, title in SECTIONS:
        s = (report.get(key) or {}).get("score") or {}
        if not s.get("items"):
            continue
        lines += [f"## {title}", "",
                  f"- Violations caught: **{s['caught']} of {s['violations']}** (filed under a fitting rule: {s['right_rule']})",
                  f"- False alarms on clean items: **{len(s['false_alarms'])} of {s['clean']}**",
                  f"- No answer (error or timeout): {s['no_answer']} of {s['items']}",
                  f"- Average time per item: {s['avg_seconds']} s", "",
                  "| Item | Shows | Expected | Flagged | Result |", "|---|---|---|---|---|"]
        for r in report[key]["rows"]:
            if r["failed"]:
                verdict = "no answer"
            elif r["accept"]:
                verdict = ("caught" if set(r["flagged"]) & set(r["accept"]) else "caught, wrong rule") if r["flagged"] else "MISSED"
            else:
                verdict = "FALSE ALARM" if r["flagged"] else "ok"
            lines.append(f"| {r['id']} | {r['shows']} | {', '.join(sorted(r['accept'])) or 'clean'} | "
                         f"{', '.join(r['flagged']) or '-'} | {verdict} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ai", choices=("ollama", "claude"), default="ollama")
    parser.add_argument("--out", default=str(ROOT / "test_apks" / "ai_benchmark"))
    parser.add_argument("--only-generate", action="store_true", help="draw the screens and stop")
    parser.add_argument("--limit", type=int, default=0, help="review only the first N screens (quick try)")
    parser.add_argument("--skip-listings", action="store_true")
    parser.add_argument("--only", default="", help="comma-separated id fragments: review only matching screens")
    args = parser.parse_args(argv)

    out = Path(args.out)
    shots = out / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    for scene_id, _shows, _ctx, build, _accept in SCENES + HOLDOUT:
        build().save(shots / f"{scene_id}.png")
    print(f"Drew {len(SCENES) + len(HOLDOUT)} screens in {shots}", flush=True)
    if args.only_generate:
        return 0

    base = load_config(None)
    ollama_cfg = base.get("ollama") or {}
    client = OllamaClient(ollama_cfg.get("url", "http://localhost:11434"), ollama_cfg.get("timeout_seconds", 120))
    reviewer, notes = make_reviewer(base, args.ai, client if client.available() else None)
    if reviewer is None:
        print("Cannot run: " + "; ".join(notes))
        return 3
    reviewer = Recorder(reviewer)
    pmap = load_policy_map()
    print(f"Reviewer: {reviewer.label}", flush=True)

    report: dict[str, Any] = {"reviewer": reviewer.label, "date": time.strftime("%Y-%m-%d %H:%M"),
                              "screens": {"rows": [], "score": {}}, "holdout": {"rows": [], "score": {}},
                              "listings": {"rows": [], "score": {}}}
    wanted = [w.strip() for w in args.only.split(",") if w.strip()]
    partial = bool(wanted or args.limit)
    names = ("partial_results.json", "PARTIAL_RESULTS.md") if partial else ("results.json", "RESULTS.md")

    def save() -> None:
        for key, _title in SECTIONS:
            report[key]["score"] = score(report[key]["rows"])
        (out / names[0]).write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")
        (out / names[1]).write_text(markdown(report), encoding="utf-8", newline="\n")

    todo = [("screens", scene) for scene in (SCENES[:args.limit] if args.limit else SCENES)]
    todo += [("holdout", scene) for scene in ([] if args.limit else HOLDOUT)]
    if wanted:
        todo = [(key, scene) for key, scene in todo if any(w in scene[0] for w in wanted)]
    for n, (key, (scene_id, shows, ctx, _build, accept)) in enumerate(todo, 1):
        row = run_item(reviewer, review_config(base, ctx), pmap, screens=[str(shots / f"{scene_id}.png")])
        row.update(id=scene_id, shows=shows, accept=sorted(accept), audience=ctx["target_audience"])
        report[key]["rows"].append(row)
        print(f"[{n}/{len(todo)}] {scene_id}: expected {sorted(accept) or 'clean'} -> flagged {row['flagged'] or '-'}"
              f"{' (NO ANSWER)' if row['failed'] else ''} saw {row['saw']} in {row['seconds']} s", flush=True)
        save()
    if not args.skip_listings and not partial:
        for n, (item_id, shows, listing, accept) in enumerate(LISTINGS, 1):
            row = run_item(reviewer, review_config(base, GENERAL), pmap, listing=listing)
            row.update(id=item_id, shows=shows, accept=sorted(accept))
            report["listings"]["rows"].append(row)
            print(f"[listing {n}/{len(LISTINGS)}] {item_id}: expected {sorted(accept) or 'clean'} -> flagged "
                  f"{row['flagged'] or '-'}{' (NO ANSWER)' if row['failed'] else ''} in {row['seconds']} s", flush=True)
            save()
    save()
    for key, title in (("screens", "Screenshots"), ("holdout", "Hold-out screenshots"), ("listings", "Listings")):
        s = report[key]["score"]
        if s["items"]:
            print(f"{title}: caught {s['caught']}/{s['violations']} (right rule {s['right_rule']}), "
                  f"false alarms {len(s['false_alarms'])}/{s['clean']}, no answer {s['no_answer']}, avg {s['avg_seconds']} s")
    print(f"Details: {out / names[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
