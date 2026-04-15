import asyncio
import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.db import get_connection, init_db
from app.i18n import LANG_OPTIONS, get_lang, normalize_lang, translator
from app.scan import THUMB_ROOT, scan_recordings

templates = Jinja2Templates(directory="app/templates")
SCAN_INTERVAL_SECONDS = int(os.getenv("HOMECAMS_SCAN_INTERVAL_SECONDS", "300"))
DAYS_PER_PAGE = 30
CLIPS_PER_DAY_PAGE = 60
TIMELINE_LANE_MIN_GAP_PCT = 0.10
TIMELINE_VIRTUAL_WIDTH_PX = 1440
TIMELINE_MIN_BAR_PX = 12
TIMELINE_MIN_VISUAL_PCT = (TIMELINE_MIN_BAR_PX / TIMELINE_VIRTUAL_WIDTH_PX) * 100.0
DESKTOP_TIMELINE_LANE_GAP_PCT = 1.25
MOBILE_TIMELINE_LANE_GAP_PCT = 1.75
NARROW_MOBILE_TIMELINE_LANE_GAP_PCT = 2.5
HALF_DAY_SECONDS = 43200
FULL_DAY_SECONDS = 86400

WEEKDAY_NAMES = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "fi": ["Maanantai", "Tiistai", "Keskiviikko", "Torstai", "Perjantai", "Lauantai", "Sunnuntai"],
}

def human_size(num_bytes: int) -> str:
    value = float(num_bytes)
    units = ["B", "KB", "MB", "GB", "TB"]
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{num_bytes} B"


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"

    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)

    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_day_key(value: str | None, lang: str = "en", short: bool = False) -> str:
    if not value:
        return "—"

    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return value

    date_text = parsed.strftime("%d/%m/%Y")
    if short:
        return date_text

    weekday_names = WEEKDAY_NAMES["fi"] if lang == "fi" else WEEKDAY_NAMES["en"]
    weekday = weekday_names[parsed.weekday()]
    return f"{weekday} {date_text}"


def format_recorded_at(value: str | None, lang: str = "en", short: bool = False) -> str:
    if not value:
        return "—"

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value

    day_text = format_day_key(parsed.date().isoformat(), lang, short=short)
    return f"{day_text} {parsed.strftime('%H:%M:%S')}"


templates.env.filters["human_size"] = human_size
templates.env.filters["format_duration"] = format_duration
templates.env.filters["format_day_key"] = format_day_key
templates.env.filters["format_recorded_at"] = format_recorded_at


def build_context(request: Request, **kwargs):
    lang = get_lang(request)
    context = {
        "lang": lang,
        "lang_options": LANG_OPTIONS,
        "t": translator(lang),
    }
    context.update(kwargs)
    return context


def safe_back_target(request: Request) -> str:
    referer = request.headers.get("referer")
    if not referer:
        return "/"

    parsed = urlparse(referer)
    target = parsed.path or "/"
    if parsed.query:
        target = f"{target}?{parsed.query}"
    return target


def build_day_url(
    day_key: str,
    camera: str | None = None,
    page: int | None = None,
    sort: str | None = None,
) -> str:
    params = {}
    if camera:
        params["camera"] = camera
    if page and page > 1:
        params["page"] = page
    if sort and sort != "asc":
        params["sort"] = sort

    query = urlencode(params)
    return f"/day/{day_key}" + (f"?{query}" if query else "")


def build_dashboard_url(camera: str | None = None, page: int | None = None) -> str:
    params = {}
    if camera:
        params["camera"] = camera
    if page and page > 1:
        params["page"] = page

    query = urlencode(params)
    return "/" + (f"?{query}" if query else "")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    app.state.last_scan = await asyncio.to_thread(scan_recordings)
    app.state.last_scan_at = datetime.now()

    stop_event = asyncio.Event()

    async def periodic_scan_loop():
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=SCAN_INTERVAL_SECONDS,
                )
                break
            except asyncio.TimeoutError:
                app.state.last_scan = await asyncio.to_thread(scan_recordings)
                app.state.last_scan_at = datetime.now()

    task = None
    if SCAN_INTERVAL_SECONDS > 0:
        task = asyncio.create_task(periodic_scan_loop())

    try:
        yield
    finally:
        stop_event.set()
        if task:
            await task


app = FastAPI(title="homecams", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/set-language/{lang}")
def set_language(request: Request, lang: str):
    target = safe_back_target(request)
    response = RedirectResponse(url=target, status_code=302)
    response.set_cookie(
        key="homecams_lang",
        value=normalize_lang(lang),
        max_age=60 * 60 * 24 * 365,
        samesite="lax",
    )
    return response


@app.get("/go-to-day")
def go_to_day(day: str | None = None, camera: str | None = None):
    if not day:
        return RedirectResponse("/", status_code=302)

    with get_connection() as conn:
        exact_params = [day]
        exact_sql = """
            SELECT day_key
            FROM recordings
            WHERE day_key = ?
        """
        if camera:
            exact_sql += " AND camera_name = ?"
            exact_params.append(camera)
        exact_sql += " GROUP BY day_key LIMIT 1"

        exact_match = conn.execute(exact_sql, exact_params).fetchone()
        if exact_match:
            return RedirectResponse(build_day_url(exact_match["day_key"], camera), status_code=302)

        prev_params = [day]
        prev_sql = """
            SELECT day_key
            FROM recordings
            WHERE day_key < ?
        """
        if camera:
            prev_sql += " AND camera_name = ?"
            prev_params.append(camera)
        prev_sql += """
            GROUP BY day_key
            ORDER BY day_key DESC
            LIMIT 1
        """
        previous_match = conn.execute(prev_sql, prev_params).fetchone()

        if previous_match:
            return RedirectResponse(build_day_url(previous_match["day_key"], camera), status_code=302)

        next_params = [day]
        next_sql = """
            SELECT day_key
            FROM recordings
            WHERE day_key > ?
        """
        if camera:
            next_sql += " AND camera_name = ?"
            next_params.append(camera)
        next_sql += """
            GROUP BY day_key
            ORDER BY day_key ASC
            LIMIT 1
        """
        next_match = conn.execute(next_sql, next_params).fetchone()

        if next_match:
            return RedirectResponse(build_day_url(next_match["day_key"], camera), status_code=302)

    return RedirectResponse(build_dashboard_url(camera), status_code=302)


@app.get("/")
def dashboard(request: Request, camera: str | None = None, page: int = 1):
    page = max(1, page)

    with get_connection() as conn:
        params = []
        where_sql = ""

        if camera:
            where_sql = "WHERE camera_name = ?"
            params.append(camera)

        totals = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total_clips,
                COUNT(DISTINCT day_key) AS total_days,
                COUNT(DISTINCT camera_name) AS total_cameras
            FROM recordings
            {where_sql}
            """,
            params,
        ).fetchone()

        total_days = totals["total_days"] if totals else 0
        total_pages = max(1, (total_days + DAYS_PER_PAGE - 1) // DAYS_PER_PAGE)
        page = min(page, total_pages)
        offset = (page - 1) * DAYS_PER_PAGE

        day_rows = conn.execute(
            f"""
            SELECT day_key, COUNT(*) AS clip_count
            FROM recordings
            {where_sql}
            GROUP BY day_key
            ORDER BY day_key DESC
            LIMIT ? OFFSET ?
            """,
            [*params, DAYS_PER_PAGE, offset],
        ).fetchall()

        camera_rows = conn.execute(
            """
            SELECT camera_name, COUNT(*) AS clip_count
            FROM recordings
            GROUP BY camera_name
            ORDER BY camera_name ASC
            """
        ).fetchall()

        latest_rows = conn.execute(
            f"""
            SELECT *
            FROM recordings
            {where_sql}
            ORDER BY recorded_at DESC, id DESC
            LIMIT 12
            """,
            params,
        ).fetchall()

    latest_clips = []
    for clip in latest_rows:
        latest_clips.append(
            {
                **dict(clip),
                "time_label": f"{clip['hour']:02d}:{clip['minute']:02d}:{clip['second']:02d}",
            }
        )

    return templates.TemplateResponse(
        request,
        "index.html",
        build_context(
            request,
            days=day_rows,
            cameras=camera_rows,
            totals=totals,
            latest_clips=latest_clips,
            selected_camera=camera,
            current_page=page,
            total_pages=total_pages,
            last_scan=getattr(request.app.state, "last_scan", None),
            last_scan_at=getattr(request.app.state, "last_scan_at", None),
        ),
    )


def build_timeline_segments(
    source_clips,
    window_start_sec: float,
    window_end_sec: float,
    lane_gap_pct: float,
):
    window_duration = window_end_sec - window_start_sec
    segments = []
    lane_last_end_positions: list[float] = []

    for clip in source_clips:
        clip_start_seconds = clip["hour"] * 3600 + clip["minute"] * 60 + clip["second"]
        raw_duration = float(clip["duration_seconds"] or 0)
        clip_end_seconds = min(FULL_DAY_SECONDS, clip_start_seconds + max(raw_duration, 1.0))

        # Skip clips fully outside the requested window
        if clip_end_seconds <= window_start_sec or clip_start_seconds >= window_end_sec:
            continue

        visible_start = max(clip_start_seconds, window_start_sec)
        visible_end = min(clip_end_seconds, window_end_sec)

        start_pct = ((visible_start - window_start_sec) / window_duration) * 100.0
        actual_end_pct = ((visible_end - window_start_sec) / window_duration) * 100.0

        actual_duration_pct = max(actual_end_pct - start_pct, 0.0)
        visual_duration_pct = max(actual_duration_pct, TIMELINE_MIN_VISUAL_PCT)
        visual_duration_pct = min(visual_duration_pct, 100.0 - start_pct)

        visual_end_pct = start_pct + visual_duration_pct

        assigned_lane = None
        for lane_index, lane_end_pct in enumerate(lane_last_end_positions):
            if start_pct >= lane_end_pct + lane_gap_pct:
                assigned_lane = lane_index
                lane_last_end_positions[lane_index] = visual_end_pct
                break

        if assigned_lane is None:
            assigned_lane = len(lane_last_end_positions)
            lane_last_end_positions.append(visual_end_pct)

        segments.append(
            {
                **dict(clip),
                "start_pct": start_pct,
                "visual_duration_pct": visual_duration_pct,
                "lane": assigned_lane,
                "time_label": f"{clip['hour']:02d}:{clip['minute']:02d}:{clip['second']:02d}",
            }
        )

    return segments, max(1, len(lane_last_end_positions))


@app.get("/day/{day_key}")
def day_view(
    request: Request,
    day_key: str,
    camera: str | None = None,
    page: int = 1,
    sort: str = "asc",
):
    page = max(1, page)
    sort = "desc" if sort == "desc" else "asc"
    list_sort_sql = "DESC" if sort == "desc" else "ASC"

    with get_connection() as conn:
        day_cameras = conn.execute(
            """
            SELECT camera_name, COUNT(*) AS clip_count
            FROM recordings
            WHERE day_key = ?
            GROUP BY camera_name
            ORDER BY camera_name ASC
            """,
            (day_key,),
        ).fetchall()

        params = [day_key]
        where_sql = "WHERE day_key = ?"

        if camera:
            where_sql += " AND camera_name = ?"
            params.append(camera)

        day_totals = conn.execute(
            f"""
            SELECT COUNT(*) AS clip_count
            FROM recordings
            {where_sql}
            """,
            params,
        ).fetchone()

        if not day_totals or day_totals["clip_count"] == 0:
            if camera:
                return RedirectResponse(f"/day/{day_key}", status_code=302)
            return RedirectResponse("/", status_code=302)

        total_clips = day_totals["clip_count"]
        total_clip_pages = max(1, (total_clips + CLIPS_PER_DAY_PAGE - 1) // CLIPS_PER_DAY_PAGE)
        page = min(page, total_clip_pages)
        offset = (page - 1) * CLIPS_PER_DAY_PAGE

        paged_clips = conn.execute(
            f"""
            SELECT *
            FROM recordings
            {where_sql}
            ORDER BY recorded_at {list_sort_sql}, id {list_sort_sql}
            LIMIT ? OFFSET ?
            """,
            [*params, CLIPS_PER_DAY_PAGE, offset],
        ).fetchall()

        timeline_clips = conn.execute(
            f"""
            SELECT *
            FROM recordings
            {where_sql}
            ORDER BY recorded_at ASC, id ASC
            """,
            params,
        ).fetchall()

        prev_params = [day_key]
        prev_sql = """
            SELECT day_key
            FROM recordings
            WHERE day_key < ?
        """
        if camera:
            prev_sql += " AND camera_name = ?"
            prev_params.append(camera)
        prev_sql += """
            GROUP BY day_key
            ORDER BY day_key DESC
            LIMIT 1
        """
        previous_day = conn.execute(prev_sql, prev_params).fetchone()

        next_params = [day_key]
        next_sql = """
            SELECT day_key
            FROM recordings
            WHERE day_key > ?
        """
        if camera:
            next_sql += " AND camera_name = ?"
            next_params.append(camera)
        next_sql += """
            GROUP BY day_key
            ORDER BY day_key ASC
            LIMIT 1
        """
        next_day = conn.execute(next_sql, next_params).fetchone()

    timeline_items, timeline_lanes = build_timeline_segments(
        timeline_clips,
        0.0,
        FULL_DAY_SECONDS,
        DESKTOP_TIMELINE_LANE_GAP_PCT,
    )

    mobile_timeline_first, mobile_timeline_first_lanes = build_timeline_segments(
        timeline_clips,
        0.0,
        HALF_DAY_SECONDS,
        MOBILE_TIMELINE_LANE_GAP_PCT,
    )

    mobile_timeline_second, mobile_timeline_second_lanes = build_timeline_segments(
        timeline_clips,
        HALF_DAY_SECONDS,
        FULL_DAY_SECONDS,
        MOBILE_TIMELINE_LANE_GAP_PCT,
    )

    narrow_mobile_timeline_first, narrow_mobile_timeline_first_lanes = build_timeline_segments(
        timeline_clips,
        0.0,
        HALF_DAY_SECONDS,
        NARROW_MOBILE_TIMELINE_LANE_GAP_PCT,
    )

    narrow_mobile_timeline_second, narrow_mobile_timeline_second_lanes = build_timeline_segments(
        timeline_clips,
        HALF_DAY_SECONDS,
        FULL_DAY_SECONDS,
        NARROW_MOBILE_TIMELINE_LANE_GAP_PCT,
    )

    clip_items = []
    for clip in paged_clips:
        clip_items.append(
            {
                **dict(clip),
                "time_label": f"{clip['hour']:02d}:{clip['minute']:02d}:{clip['second']:02d}",
            }
        )

    #timeline_lanes = max(1, len(lane_last_end_positions))

    return templates.TemplateResponse(
        request,
        "day.html",
        build_context(
            request,
            day_key=day_key,
            clips=clip_items,
            timeline_clips=timeline_items,
            mobile_timeline_first=mobile_timeline_first,
            mobile_timeline_first_lanes=mobile_timeline_first_lanes,
            mobile_timeline_second=mobile_timeline_second,
            mobile_timeline_second_lanes=mobile_timeline_second_lanes,
            narrow_mobile_timeline_first=narrow_mobile_timeline_first,
            narrow_mobile_timeline_first_lanes=narrow_mobile_timeline_first_lanes,
            narrow_mobile_timeline_second=narrow_mobile_timeline_second,
            narrow_mobile_timeline_second_lanes=narrow_mobile_timeline_second_lanes,
            day_totals=day_totals,
            day_cameras=day_cameras,
            selected_camera=camera,
            selected_sort=sort,
            current_clip_page=page,
            total_clip_pages=total_clip_pages,
            previous_day=previous_day["day_key"] if previous_day else None,
            next_day=next_day["day_key"] if next_day else None,
            timeline_lanes=timeline_lanes,
        ),
    )


@app.get("/clip/{clip_id}")
def clip_view(
    request: Request,
    clip_id: int,
    camera: str | None = None,
    page: int = 1,
    sort: str = "asc",
):
    sort = "desc" if sort == "desc" else "asc"

    with get_connection() as conn:
        clip = conn.execute(
            "SELECT * FROM recordings WHERE id = ?",
            (clip_id,),
        ).fetchone()

    if not clip:
        return RedirectResponse("/", status_code=302)

    clip_data = dict(clip)
    clip_data["time_label"] = f"{clip['hour']:02d}:{clip['minute']:02d}:{clip['second']:02d}"

    return templates.TemplateResponse(
        request,
        "clip.html",
        build_context(
            request,
            clip=clip_data,
            selected_camera=camera,
            selected_sort=sort,
            current_clip_page=page,
            back_day_url=build_day_url(clip["day_key"], camera, page, sort),
            dashboard_url=build_dashboard_url(camera),
        ),
    )


@app.get("/media/{clip_id}")
def media_file(clip_id: int):
    with get_connection() as conn:
        clip = conn.execute(
            "SELECT file_path, filename FROM recordings WHERE id = ?",
            (clip_id,),
        ).fetchone()

    if not clip:
        raise HTTPException(status_code=404)

    path = Path(clip["file_path"])
    if not path.exists():
        raise HTTPException(status_code=404)

    return FileResponse(
        path=path,
        media_type="video/mp4",
        filename=clip["filename"],
    )


@app.get("/thumb/{clip_id}")
def thumbnail_file(clip_id: int):
    with get_connection() as conn:
        clip = conn.execute(
            "SELECT thumbnail_path FROM recordings WHERE id = ?",
            (clip_id,),
        ).fetchone()

    if not clip or not clip["thumbnail_path"]:
        raise HTTPException(status_code=404)

    path = THUMB_ROOT / clip["thumbnail_path"]
    if not path.exists():
        raise HTTPException(status_code=404)

    return FileResponse(
        path=path,
        media_type="image/jpeg",
    )


@app.post("/rescan")
def rescan(request: Request):
    request.app.state.last_scan = scan_recordings()
    request.app.state.last_scan_at = datetime.now()
    referer = safe_back_target(request)
    return RedirectResponse(url=referer, status_code=303)