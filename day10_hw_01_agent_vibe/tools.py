"""Tools for looking up Korean special days and counting days until a date."""

import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv
from langchain_core.tools import tool
from pydantic import BaseModel, Field


for parent in Path(__file__).resolve().parents:
    env_path = parent / ".env"
    if env_path.is_file():
        load_dotenv(env_path)
        break

SPECIAL_DAYS_URL = (
    "http://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService"
)
YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3"
TODOS_DB_PATH = Path(__file__).resolve().parent / "todos.db"


def _ensure_todo_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS todos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            due_date TEXT NOT NULL
        )
        """
    )


def _youtube_request(endpoint: str, params: dict[str, str]) -> tuple[dict | None, str | None]:
    api_key = os.getenv("YOUTUBE_API_KEY")
    if not api_key:
        return None, "YOUTUBE_API_KEY를 찾을 수 없습니다. .env 설정을 확인해 주세요."

    try:
        response = requests.get(
            f"{YOUTUBE_API_URL}/{endpoint}",
            params={**params, "key": api_key},
            timeout=15,
        )
        payload = response.json()
    except (requests.RequestException, ValueError):
        return None, "YouTube API에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요."

    if not isinstance(payload, dict):
        return None, "YouTube API에서 올바른 응답을 받지 못했습니다."

    if not response.ok:
        error = payload.get("error", {})
        errors = error.get("errors", []) if isinstance(error, dict) else []
        reason = errors[0].get("reason") if errors and isinstance(errors[0], dict) else None
        if reason in {
            "quotaExceeded",
            "dailyLimitExceeded",
            "rateLimitExceeded",
            "userRateLimitExceeded",
        }:
            return None, "YouTube API 할당량을 초과했습니다. 나중에 다시 시도해 주세요."
        return None, "YouTube API 요청에 실패했습니다. 요청 정보와 API 키를 확인해 주세요."

    return payload, None


class SpecialDaysInput(BaseModel):
    """Arguments for looking up holidays or anniversaries in a month."""

    year: int = Field(description="조회할 연도. 예: 2026")
    month: int = Field(description="조회할 월. 1부터 12까지 입력")
    kind: Literal["holiday", "anniversary"] = Field(
        description=(
            "조회 종류. 공휴일 날짜를 찾을 때는 holiday, 기념일을 찾을 때는 "
            "anniversary를 입력"
        )
    )


@tool(args_schema=SpecialDaysInput)
def find_special_days(year: int, month: int, kind: str) -> str:
    """Find Korean public holidays or anniversaries for a specific month.

    Use kind='holiday' for public holidays and kind='anniversary' for
    commemorative days. Provide the year and month explicitly.
    """
    if not 1 <= month <= 12:
        return "월은 1부터 12까지 입력해 주세요."

    service_key = os.getenv("DATA_GO_KR_KEY")
    if not service_key:
        return "DATA_GO_KR_KEY를 찾을 수 없습니다. 저장소 루트의 .env를 확인해 주세요."

    operation = "getRestDeInfo" if kind == "holiday" else "getAnniversaryInfo"
    label = "공휴일" if kind == "holiday" else "기념일"

    try:
        response = requests.get(
            f"{SPECIAL_DAYS_URL}/{operation}",
            params={
                "solYear": str(year),
                "solMonth": f"{month:02d}",
                "ServiceKey": service_key,
                "_type": "json",
                "numOfRows": "100",
            },
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        return f"{year}년 {month}월 {label} 정보를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요."

    response_data = payload.get("response") if isinstance(payload, dict) else None
    header = response_data.get("header") if isinstance(response_data, dict) else None
    if not isinstance(header, dict) or header.get("resultCode") != "00":
        return f"{year}년 {month}월 {label} 조회에 실패했습니다. API 키와 요청 정보를 확인해 주세요."

    body = response_data.get("body", {})
    items = body.get("items", {}) if isinstance(body, dict) else {}
    item_data = items.get("item") if isinstance(items, dict) else None
    if isinstance(item_data, dict):
        records = [item_data]
    elif isinstance(item_data, list):
        records = item_data
    else:
        records = []

    if not records:
        return f"{year}년 {month}월에는 조회된 {label}이(가) 없습니다."

    lines = [f"{year}년 {month}월 {label} 조회 결과:"]
    for item in records:
        if not isinstance(item, dict):
            continue
        date_value = str(item.get("locdate", ""))
        formatted_date = (
            f"{date_value[:4]}-{date_value[4:6]}-{date_value[6:8]}"
            if len(date_value) == 8
            else date_value
        )
        name = item.get("dateName", "이름 없음")
        holiday_status = item.get("isHoliday")
        status_text = f", 공공기관 휴일 여부: {holiday_status}" if holiday_status else ""
        lines.append(f"- {formatted_date} {name}{status_text}")

    return "\n".join(lines)


class DaysUntilInput(BaseModel):
    """Argument for counting days until a target date."""

    target_date: str = Field(
        description="목표 날짜. YYYY-MM-DD 형식으로 입력. 예: 2026-12-25"
    )


@tool(args_schema=DaysUntilInput)
def days_until(target_date: str) -> str:
    """Count calendar days from today in Korea until the given date.

    Use this when the user asks how many days remain until a date.
    The target date must use YYYY-MM-DD format; today is counted as 0 days.
    """
    try:
        target = date.fromisoformat(target_date)
    except ValueError:
        return "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."

    if target.isoformat() != target_date:
        return "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."

    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    remaining_days = (target - today).days
    if remaining_days < 0:
        return f"{target_date}은(는) 이미 지난 날짜입니다."
    return f"{target_date}까지 {remaining_days}일 남았습니다."


class AddTodoInput(BaseModel):
    """Arguments for registering a todo."""

    content: str = Field(description="등록할 할 일 내용")
    due_date: str = Field(description="할 일 날짜. YYYY-MM-DD 형식으로 입력")


@tool(args_schema=AddTodoInput)
def add_todo(content: str, due_date: str) -> str:
    """Register a todo with its content and due date in the local todos database."""
    todo_content = content.strip()
    if not todo_content:
        return "할 일 내용을 입력해 주세요."

    try:
        parsed_date = date.fromisoformat(due_date)
    except ValueError:
        return "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."
    if parsed_date.isoformat() != due_date:
        return "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."

    try:
        with closing(sqlite3.connect(TODOS_DB_PATH)) as connection:
            with connection:
                _ensure_todo_table(connection)
                cursor = connection.execute(
                    "INSERT INTO todos (content, due_date) VALUES (?, ?)",
                    (todo_content, due_date),
                )
                todo_id = cursor.lastrowid
    except sqlite3.Error:
        return "할 일을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요."

    return f"할 일을 등록했습니다. (ID: {todo_id}) {due_date} - {todo_content}"


class ListTodosInput(BaseModel):
    """Optional date filter for listing todos."""

    on_date: str | None = Field(
        default=None,
        description="특정 날짜의 할 일만 볼 때 YYYY-MM-DD로 입력. 생략하면 전체 조회",
    )


@tool(args_schema=ListTodosInput)
def list_todos(on_date: str | None = None) -> str:
    """List saved todos, optionally filtering to one YYYY-MM-DD date."""
    if on_date is not None:
        try:
            parsed_date = date.fromisoformat(on_date)
        except ValueError:
            return "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."
        if parsed_date.isoformat() != on_date:
            return "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."

    try:
        with closing(sqlite3.connect(TODOS_DB_PATH)) as connection:
            connection.row_factory = sqlite3.Row
            with connection:
                _ensure_todo_table(connection)
                if on_date is None:
                    rows = connection.execute(
                        "SELECT id, content, due_date FROM todos ORDER BY due_date, id"
                    ).fetchall()
                else:
                    rows = connection.execute(
                        """
                        SELECT id, content, due_date
                        FROM todos
                        WHERE due_date = ?
                        ORDER BY due_date, id
                        """,
                        (on_date,),
                    ).fetchall()
    except sqlite3.Error:
        return "할 일을 조회하지 못했습니다. 잠시 후 다시 시도해 주세요."

    if not rows:
        if on_date is None:
            return "등록된 할 일이 없습니다."
        return f"{on_date}에 등록된 할 일이 없습니다."

    lines = ["등록된 할 일:"]
    lines.extend(
        f"{row['id']}. {row['due_date']} - {row['content']}" for row in rows
    )
    return "\n".join(lines)


class SearchVideosInput(BaseModel):
    """Arguments for searching YouTube videos."""

    query: str = Field(description="검색할 YouTube 영상 주제나 검색어")


@tool(args_schema=SearchVideosInput)
def search_videos(query: str) -> str:
    """Search YouTube videos by topic and return their titles, channels, IDs, and URLs."""
    if not query.strip():
        return "검색어를 입력해 주세요."

    payload, error = _youtube_request(
        "search",
        {
            "part": "snippet",
            "q": query.strip(),
            "type": "video",
            "maxResults": "5",
            "regionCode": "KR",
            "relevanceLanguage": "ko",
        },
    )
    if error:
        return error

    items = payload.get("items", [])
    if not isinstance(items, list) or not items:
        return f"'{query}' 검색 결과가 없습니다."

    lines = [f"'{query}' YouTube 검색 결과:"]
    result_number = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        video_id = item.get("id", {}).get("videoId")
        snippet = item.get("snippet", {})
        if not video_id or not isinstance(snippet, dict):
            continue
        result_number += 1
        title = snippet.get("title", "제목 없음")
        channel = snippet.get("channelTitle", "채널 정보 없음")
        published_at = snippet.get("publishedAt", "게시일 정보 없음")
        video_url = f"https://www.youtube.com/watch?v={video_id}"
        lines.append(
            f"{result_number}. {title}\n"
            f"   채널: {channel}\n"
            f"   영상 ID: {video_id}\n"
            f"   주소: {video_url}\n"
            f"   게시 시각: {published_at}"
        )

    if result_number == 0:
        return f"'{query}' 검색 결과에서 영상 정보를 찾지 못했습니다."
    return "\n".join(lines)


class VideoDetailsInput(BaseModel):
    """Argument for retrieving details about one YouTube video."""

    video_id: str = Field(description="YouTube 검색 결과에 있는 영상 ID")


@tool(args_schema=VideoDetailsInput)
def get_video_details(video_id: str) -> str:
    """Get a YouTube video's view count, like count, and duration by its video ID."""
    if not video_id.strip():
        return "영상 ID를 입력해 주세요."

    payload, error = _youtube_request(
        "videos",
        {
            "part": "snippet,statistics,contentDetails",
            "id": video_id.strip(),
        },
    )
    if error:
        return error

    items = payload.get("items", [])
    if not isinstance(items, list) or not items:
        return f"영상 ID '{video_id}'의 상세 정보를 찾지 못했습니다. 영상이 삭제되었거나 비공개일 수 있습니다."

    video = items[0]
    snippet = video.get("snippet", {})
    statistics = video.get("statistics", {})
    content_details = video.get("contentDetails", {})
    if not all(isinstance(part, dict) for part in (snippet, statistics, content_details)):
        return f"영상 ID '{video_id}'의 상세 정보가 올바른 형식이 아닙니다."

    title = snippet.get("title", "제목 정보 없음")
    channel = snippet.get("channelTitle", "채널 정보 없음")
    view_count = statistics.get("viewCount", "제공되지 않음")
    like_count = statistics.get("likeCount", "제공되지 않음")
    duration = content_details.get("duration", "제공되지 않음")
    return (
        f"제목: {title}\n"
        f"채널: {channel}\n"
        f"조회수: {view_count}\n"
        f"좋아요 수: {like_count}\n"
        f"영상 길이(ISO 8601): {duration}"
    )


@tool
def get_today() -> str:
    """Return today's date in Korea; use it to interpret relative dates."""
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    return f"오늘 날짜(Asia/Seoul): {today.isoformat()}"
