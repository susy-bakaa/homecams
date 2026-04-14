SUPPORTED_LANGS = ("en", "fi")
DEFAULT_LANG = "en"

LANG_OPTIONS = [
    {"code": "en", "label": "EN"},
    {"code": "fi", "label": "FI"},
]

MESSAGES = {
    "en": {
        "app_name": "homecams",
        "dashboard": "Dashboard",
        "dashboard_subtitle": "Simple local archive browser for video clips.",
        "total_clips": "Total clips",
        "days_with_recordings": "Days with recordings",
        "cameras": "Cameras",
        "last_scan": "Last scan",
        "scanned": "Scanned",
        "valid": "Valid",
        "invalid": "Invalid",
        "updated": "Updated",
        "deleted_missing": "Deleted missing",
        "last_run": "Last run",
        "days": "Days",
        "open_day_view": "Open day view",
        "no_recordings": "No recordings found yet.",
        "no_cameras": "No cameras indexed yet.",
        "all_cameras": "All cameras",
        "latest_clips": "Latest clips",
        "rescan": "Rescan",
        "toggle_theme": "Toggle theme",
        "daily_view": "Daily view of indexed recordings.",
        "previous_day": "Previous day",
        "next_day": "Next day",
        "back": "Back",
        "clips_this_day": "Clips this day",
        "timeline": "Timeline",
        "timeline_help": "Bars show clip spans across the day.",
        "clips": "Clips",
        "back_to_day": "Back to day",
        "filename": "Filename",
        "camera": "Camera",
        "recorded_at": "Recorded at",
        "file_size": "File size",
        "duration": "Duration",
        "resolution": "Resolution",
        "browser_video_unsupported": "Your browser does not support the video tag.",
        "jump_to_day": "Jump to day",
        "open": "Open",
        "page_label": "Page",
        "previous_page": "Previous page",
        "next_page": "Next page",
        "sort": "Sort",
        "oldest_first": "Oldest first",
        "newest_first": "Newest first",
        "clip_pages": "Clip pages",
        "thumbnail_unavailable": "Thumbnail unavailable",
        "clip_count_suffix": "clip(s)",
    },
    "fi": {
        "app_name": "homecams",
        "dashboard": "Yleisnäkymä",
        "dashboard_subtitle": "Yksinkertainen paikallinen selain videoleikkeille.",
        "total_clips": "Leikkeitä yhteensä",
        "days_with_recordings": "Päiviä, joilla tallenteita",
        "cameras": "Kamerat",
        "last_scan": "Viimeisin skannaus",
        "scanned": "Skannattu",
        "valid": "Kelvolliset",
        "invalid": "Virheelliset",
        "updated": "Päivitetty",
        "deleted_missing": "Poistettu puuttuvat",
        "last_run": "Viimeksi ajettu",
        "days": "Päivät",
        "open_day_view": "Avaa päivän näkymä",
        "no_recordings": "Tallenteita ei löytynyt vielä.",
        "no_cameras": "Kameroita ei ole indeksoitu vielä.",
        "all_cameras": "Kaikki kamerat",
        "latest_clips": "Uusimmat leikkeet",
        "rescan": "Skannaa uudelleen",
        "toggle_theme": "Vaihda teema",
        "daily_view": "Päivän näkymä indeksoiduille tallenteille.",
        "previous_day": "Edellinen päivä",
        "next_day": "Seuraava päivä",
        "back": "Takaisin",
        "clips_this_day": "Leikkeitä tänä päivänä",
        "timeline": "Aikajana",
        "timeline_help": "Palkit näyttävät leikkeiden keston päivän aikana.",
        "clips": "Leikkeet",
        "back_to_day": "Takaisin päivään",
        "filename": "Tiedostonimi",
        "camera": "Kamera",
        "recorded_at": "Tallennettu",
        "file_size": "Tiedoston koko",
        "duration": "Kesto",
        "resolution": "Resoluutio",
        "browser_video_unsupported": "Selaimesi ei tue videotoistoa.",
        "jump_to_day": "Siirry päivään",
        "open": "Avaa",
        "page_label": "Sivu",
        "previous_page": "Edellinen sivu",
        "next_page": "Seuraava sivu",
        "sort": "Järjestys",
        "oldest_first": "Vanhin ensin",
        "newest_first": "Uusin ensin",
        "clip_pages": "Leikesivut",
        "thumbnail_unavailable": "Esikatselukuvaa ei saatavilla",
        "clip_count_suffix": "video(a)",
    },
}


def normalize_lang(value: str | None) -> str:
    if value in SUPPORTED_LANGS:
        return value
    return DEFAULT_LANG


def get_lang(request) -> str:
    return normalize_lang(request.cookies.get("homecams_lang"))


def translator(lang: str):
    lang = normalize_lang(lang)
    current = MESSAGES.get(lang, MESSAGES[DEFAULT_LANG])
    fallback = MESSAGES[DEFAULT_LANG]

    def t(key: str) -> str:
        return current.get(key, fallback.get(key, key))

    return t