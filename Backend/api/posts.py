import hashlib
import json
import logging
import re
import secrets
import time
import unicodedata
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from api.communication import current_user, database

router = APIRouter()
logger = logging.getLogger(__name__)
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "Assets" / "uploads"


class PostCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["text", "image", "video"] = "text"
    src: str | None = Field(default=None, max_length=2048)
    text: str = Field(default="", max_length=300)
    caption: str = Field(default="", max_length=120)
    tag: str = Field(default="kilimo", max_length=32)
    aspectRatio: str = Field(default="9-16", max_length=20)
    filter: str = Field(default="none", max_length=100)
    transform: str = Field(default="", max_length=100)
    effect: str = Field(default="none", max_length=32)
    overlayText: str = Field(default="", max_length=120)
    overlayPos: str = Field(default="top", max_length=32)
    overlayStyle: str = Field(default="badge-dark", max_length=32)
    stickers: list[dict] = Field(default_factory=list, max_length=20)
    trimStart: float = Field(default=0, ge=0)
    trimEnd: float = Field(default=0, ge=0)
    speed: float = Field(default=1, gt=0, le=4)
    audioTrack: str = Field(default="none", max_length=100)
    bg: int = Field(default=0, ge=0)
    client_id: str | None = Field(default=None, max_length=100)


class PostUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(default="", max_length=300)
    caption: str = Field(default="", max_length=120)


def _video_title(path: Path) -> str:
    title = "".join(char for char in path.stem if unicodedata.category(char) != "Cf")
    title = re.sub(r"\s*\(\d{3,4}p\)$", "", title, flags=re.IGNORECASE)
    title = title.replace("_", " ")
    title = re.sub(r"[- ]0\d{9,14}\b", "", title)
    title = re.sub(r"\bSubscribe\s+@.*$", "", title, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", title).strip(" .-_")


def seed_admin_video_posts() -> int:
    if not UPLOAD_DIR.is_dir():
        return 0
    videos = sorted(path for path in UPLOAD_DIR.glob("*.mp4") if path.is_file())
    if not videos:
        return 0

    seeded = 0
    created_at = int(time.time())
    with database() as conn:
        admin = conn.execute(
            "SELECT id, name FROM comm_users WHERE id='admin_root' OR email='admin@miminikulima.com' "
            "OR name='@mimi ni mkulima' LIMIT 1"
        ).fetchone()
        if admin is None:
            raise RuntimeError("The built-in admin account is required to seed the uploaded videos.")

        for index, video in enumerate(videos):
            title = _video_title(video)
            if not title:
                logger.warning("Skipping uploaded video with an empty title: %s", video.name)
                continue
            tag = "ufugaji" if re.search(
                r"\b(kuku|jogoo|samaki|kondoo|mbuzi|ng['’óo]ombe|unenepeshaji)\b",
                title,
                flags=re.IGNORECASE,
            ) else "kilimo"
            client_id = "builtin-video:" + hashlib.sha256(video.name.encode("utf-8")).hexdigest()[:24]
            payload = {
                "kind": "video",
                "src": f"/Assets/uploads/{quote(video.name, safe='')}",
                "text": title,
                "caption": "",
                "tag": tag,
                "aspectRatio": "9-16",
                "filter": "none",
                "transform": "",
                "effect": "none",
                "overlayText": "",
                "overlayPos": "top",
                "overlayStyle": "badge-dark",
                "stickers": [],
                "trimStart": 0,
                "trimEnd": 0,
                "speed": 1,
                "audioTrack": "none",
                "bg": 0,
            }
            cursor = conn.execute(
                "INSERT INTO comm_posts(id, author_id, client_id, payload, search_text, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(author_id, client_id) DO NOTHING",
                (
                    "seed-video-" + client_id.removeprefix("builtin-video:"),
                    admin["id"],
                    client_id,
                    json.dumps(payload, ensure_ascii=False),
                    f"{title} {tag} {admin['name']}",
                    created_at - index,
                ),
            )
            seeded += cursor.rowcount
    return seeded


def _post_dict(row) -> dict:
    post = json.loads(row["payload"])
    post.update({
        "id": row["id"],
        "by": row["author_id"],
        "name": row["author_name"],
        "handle": row["author_name"],
        "ts": row["created_at"],
        "likedBy": [],
        "reposts": 0,
        "comments": [],
    })
    return post


@router.get("")
def list_posts(
    search: str = Query(default="", max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    query = search.strip().lower()
    sql = (
        "SELECT p.id, p.author_id, p.payload, p.created_at, u.name AS author_name "
        "FROM comm_posts p JOIN comm_users u ON u.id=p.author_id"
    )
    params: list = []
    if query:
        sql += " WHERE instr(lower(p.search_text), ?) > 0"
        params.append(query)
    sql += " ORDER BY p.created_at DESC, p.id DESC LIMIT ? OFFSET ?"
    params.extend((limit, offset))

    with database() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {"posts": [_post_dict(row) for row in rows]}


@router.post("")
def create_post(payload: PostCreate, request: Request):
    author = current_user(request)
    if not payload.text.strip() and not payload.caption.strip() and not payload.src:
        raise HTTPException(status_code=422, detail="Add text, a caption, or media before publishing.")
    if payload.kind in ("image", "video") and not payload.src:
        raise HTTPException(status_code=422, detail="Upload the media before publishing.")
    if payload.src and payload.src.startswith(("blob:", "data:")):
        raise HTTPException(status_code=422, detail="Upload the media before publishing.")

    post_id = secrets.token_urlsafe(12)
    created_at = int(time.time())
    post_payload = payload.model_dump(exclude={"client_id"})
    search_text = " ".join((
        payload.text,
        payload.caption,
        payload.tag,
        author["name"],
    ))
    with database() as conn:
        if payload.client_id:
            existing = conn.execute(
                "SELECT p.id, p.author_id, p.payload, p.created_at, u.name AS author_name "
                "FROM comm_posts p JOIN comm_users u ON u.id=p.author_id "
                "WHERE p.author_id=? AND p.client_id=?",
                (author["id"], payload.client_id),
            ).fetchone()
            if existing:
                return {"post": _post_dict(existing)}
        conn.execute(
            "INSERT INTO comm_posts(id, author_id, client_id, payload, search_text, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (post_id, author["id"], payload.client_id, json.dumps(post_payload), search_text, created_at),
        )
        row = conn.execute(
            "SELECT p.id, p.author_id, p.payload, p.created_at, u.name AS author_name "
            "FROM comm_posts p JOIN comm_users u ON u.id=p.author_id WHERE p.id=?",
            (post_id,),
        ).fetchone()
    return {"post": _post_dict(row)}


@router.delete("/{post_id}")
def delete_post(post_id: str, request: Request):
    author = current_user(request)
    with database() as conn:
        result = conn.execute(
            "DELETE FROM comm_posts WHERE id=? AND author_id=?",
            (post_id, author["id"]),
        )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Post not found.")
    return {"deleted": True}


@router.patch("/{post_id}")
def update_post(post_id: str, payload: PostUpdate, request: Request):
    author = current_user(request)
    with database() as conn:
        row = conn.execute(
            "SELECT p.payload, u.name AS author_name FROM comm_posts p "
            "JOIN comm_users u ON u.id=p.author_id WHERE p.id=? AND p.author_id=?",
            (post_id, author["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Post not found.")
        post_payload = json.loads(row["payload"])
        post_payload.update(payload.model_dump())
        search_text = " ".join((payload.text, payload.caption, post_payload["tag"], row["author_name"]))
        conn.execute(
            "UPDATE comm_posts SET payload=?, search_text=? WHERE id=?",
            (json.dumps(post_payload), search_text, post_id),
        )
        updated = conn.execute(
            "SELECT p.id, p.author_id, p.payload, p.created_at, u.name AS author_name "
            "FROM comm_posts p JOIN comm_users u ON u.id=p.author_id WHERE p.id=?",
            (post_id,),
        ).fetchone()
    return {"post": _post_dict(updated)}
