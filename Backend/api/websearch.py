"""Utafutaji wa mtandaoni: web + video (Brave) na Wikipedia (bure, bila key)."""
import re
import time
from collections import defaultdict, deque
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

from core.config import settings

router = APIRouter()

BRAVE_WEB = "https://api.search.brave.com/res/v1/web/search"
BRAVE_VIDEO = "https://api.search.brave.com/res/v1/videos/search"
YT_URL = "https://www.googleapis.com/youtube/v3/search"
UA = "MIMI-NI-MKULIMA/1.0 (https://github.com/damianmalunda123/mimi-ni-mkulima)"

_CACHE: dict[str, tuple[object, float]] = {}
_TTL = {"web": 600, "video": 1800, "wiki": 3600}
_HITS: dict[str, deque] = defaultdict(deque)
_MAX_PER_MIN = 30


def _cache_get(kind: str, key: str):
    entry = _CACHE.get(f"{kind}:{key}")
    if entry and time.monotonic() - entry[1] < _TTL[kind]:
        return entry[0]
    return None


def _cache_put(kind: str, key: str, value) -> None:
    if len(_CACHE) > 600:
        oldest = min(_CACHE, key=lambda k: _CACHE[k][1])
        _CACHE.pop(oldest, None)
    _CACHE[f"{kind}:{key}"] = (value, time.monotonic())


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_rate(request: Request) -> None:
    ip = _client_ip(request)
    now = time.monotonic()
    q = _HITS[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= _MAX_PER_MIN:
        raise HTTPException(status_code=429, detail="Maombi mengi sana. Jaribu tena baada ya dakika moja.")
    q.append(now)


def _clean_query(q: str) -> str:
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Andika neno la kutafuta.")
    return query


async def _brave_get(client: httpx.AsyncClient, url: str, query: str, count: int) -> dict:
    headers = {"Accept": "application/json", "X-Subscription-Token": settings.BRAVE_API_KEY}
    params = {"q": query, "count": count, "safesearch": "moderate"}
    try:
        r = await client.get(url, params=params, headers=headers)
        if r.status_code == 422:
            r = await client.get(url, params={"q": query, "count": count}, headers=headers)
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Utafutaji umechelewa. Jaribu tena.")
    except httpx.RequestError:
        raise HTTPException(status_code=502, detail="Imeshindwa kuunganisha na huduma ya utafutaji.")

    if r.status_code in (401, 403):
        raise HTTPException(status_code=503, detail="BRAVE_API_KEY si sahihi au haijaruhusiwa.")
    if r.status_code == 429:
        raise HTTPException(status_code=503, detail="Kikomo cha utafutaji kimeisha kwa sasa. Jaribu baadaye.")
    if r.is_error:
        raise HTTPException(status_code=502, detail="Huduma ya utafutaji ina tatizo.")
    return r.json()


def _need_brave() -> None:
    if not settings.BRAVE_API_KEY:
        raise HTTPException(status_code=503, detail="Utafutaji haujawashwa bado (BRAVE_API_KEY haipo).")


@router.get("/web")
async def web_search(request: Request, q: str = Query(min_length=1, max_length=200), lang: str = Query(default="sw", max_length=5)):
    query = _clean_query(q)
    _need_brave()
    _check_rate(request)
    cached = _cache_get("web", query.lower())
    if cached is not None:
        return {"results": cached, "cached": True}
    async with httpx.AsyncClient(timeout=15.0) as client:
        data = await _brave_get(client, BRAVE_WEB, query, 10)
    results = [
        {"title": x.get("title", ""), "url": x.get("url", ""), "description": x.get("description", "")}
        for x in ((data.get("web") or {}).get("results") or [])
        if str(x.get("url", "")).startswith(("http://", "https://"))
    ]
    _cache_put("web", query.lower(), results)
    return {"results": results, "cached": False}


_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def _youtube_id(url: str) -> str | None:
    try:
        u = urlparse(url)
    except ValueError:
        return None
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    vid = None
    if host == "youtu.be":
        vid = u.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        if u.path == "/watch":
            vid = (parse_qs(u.query).get("v") or [None])[0]
        else:
            m = re.match(r"^/(shorts|embed|live)/([^/?]+)", u.path)
            vid = m.group(2) if m else None
    return vid if vid and _YT_ID.match(vid) else None


def _seconds(text) -> int | None:
    if not isinstance(text, str):
        return None
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2})", text.strip())
    if not m:
        return None
    h, mi, s = (int(m.group(1) or 0), int(m.group(2)), int(m.group(3)))
    return h * 3600 + mi * 60 + s


async def _videos_brave(query: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        data = await _brave_get(client, BRAVE_VIDEO, query, 30)
    out, seen = [], set()
    for x in data.get("results") or []:
        vid = _youtube_id(str(x.get("url", "")))
        if not vid or vid in seen:
            continue
        seen.add(vid)
        meta = x.get("video") or {}
        author = (meta.get("author") or {}).get("name")
        out.append({
            "id": vid,
            "title": x.get("title", ""),
            "channel": meta.get("creator") or author or meta.get("publisher") or "",
            "duration": meta.get("duration") or "",
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        })

    def rank(v):
        s = _seconds(v["duration"])
        return 0 if s is not None and s <= 300 else (1 if s is None else 2)

    out.sort(key=rank)
    return out[:12]


async def _videos_youtube(query: str) -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(YT_URL, params={
                "part": "snippet", "type": "video", "videoDuration": "short", "videoEmbeddable": "true",
                "safeSearch": "moderate", "maxResults": 9, "q": query, "key": settings.YOUTUBE_API_KEY,
            })
    except (httpx.TimeoutException, httpx.RequestError):
        raise HTTPException(status_code=502, detail="Imeshindwa kuunganisha na YouTube.")
    if r.is_error:
        raise HTTPException(status_code=503, detail="Kikomo cha video cha leo kimeisha. Jaribu kesho.")
    out = []
    for it in r.json().get("items", []):
        vid = (it.get("id") or {}).get("videoId", "")
        sn = it.get("snippet") or {}
        if _YT_ID.match(vid):
            out.append({"id": vid, "title": sn.get("title", ""), "channel": sn.get("channelTitle", ""),
                        "duration": "", "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"})
    return out


@router.get("/videos")
async def video_search(request: Request, q: str = Query(min_length=1, max_length=200), lang: str = Query(default="sw", max_length=5)):
    query = _clean_query(q)
    if not settings.BRAVE_API_KEY and not settings.YOUTUBE_API_KEY:
        raise HTTPException(status_code=503, detail="Utafutaji wa video haujawashwa bado (BRAVE_API_KEY haipo).")
    _check_rate(request)
    cached = _cache_get("video", query.lower())
    if cached is not None:
        return {"results": cached, "cached": True}
    results = None
    if settings.BRAVE_API_KEY:
        try:
            results = await _videos_brave(query)
        except HTTPException:
            if not settings.YOUTUBE_API_KEY:
                raise
    if results is None:
        results = await _videos_youtube(query)
    _cache_put("video", query.lower(), results)
    return {"results": results, "cached": False}


async def _wiki_lookup(client: httpx.AsyncClient, wiki_lang: str, query: str):
    r = await client.get(
        f"https://{wiki_lang}.wikipedia.org/w/api.php",
        params={
            "action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": 1,
            "prop": "extracts|pageimages|info", "exintro": 1, "explaintext": 1, "exsentences": 3,
            "piprop": "thumbnail", "pithumbsize": 320, "inprop": "url", "redirects": 1,
        },
        headers={"Accept": "application/json", "User-Agent": UA},
    )
    if r.is_error:
        return None
    pages = ((r.json().get("query") or {}).get("pages")) or {}
    if not pages:
        return None
    page = min(pages.values(), key=lambda p: p.get("index", 0))
    extract = (page.get("extract") or "").strip()
    url = page.get("fullurl", "")
    if not extract or not url.startswith("https://"):
        return None
    thumb = (page.get("thumbnail") or {}).get("source", "")
    return {
        "title": page.get("title", ""),
        "extract": extract,
        "url": url,
        "thumbnail": thumb if thumb.startswith("https://") else "",
        "lang": wiki_lang,
    }


@router.get("/wiki")
async def wiki_search(request: Request, q: str = Query(min_length=1, max_length=200), lang: str = Query(default="sw", max_length=5)):
    query = _clean_query(q)
    _check_rate(request)
    order = ["sw", "en"] if lang == "sw" else ["en"]
    key = f"{order[0]}:{query.lower()}"
    cached = _cache_get("wiki", key)
    if cached is not None:
        return {"result": cached or None, "cached": True}
    result = None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            for wiki_lang in order:
                result = await _wiki_lookup(client, wiki_lang, query)
                if result:
                    break
    except (httpx.TimeoutException, httpx.RequestError):
        return {"result": None, "cached": False}
    _cache_put("wiki", key, result or {})
    return {"result": result, "cached": False}
