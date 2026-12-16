"""Streamlit chat screen for the study and schedule assistant."""

import os
import re
from pathlib import Path

import streamlit as st
from dotenv import dotenv_values

from agent import run_agent


HERE = Path(__file__).resolve().parent
for folder in (HERE.parents[2], HERE.parents[1], HERE.parent, HERE):
    if (folder / ".env").exists():
        for key, value in dotenv_values(folder / ".env").items():
            if value:
                os.environ[key] = value

HISTORY_TURNS = 3
YOUTUBE_URL_PATTERN = re.compile(
    r"https?://(?:www\.)?(?:youtube\.com/watch\?v=|youtu\.be/)[A-Za-z0-9_-]+"
)


def recent_turns(messages, turn_count=HISTORY_TURNS):
    """Keep the latest complete user turns, including their tool messages."""
    human_indexes = [
        index
        for index, message in enumerate(messages)
        if getattr(message, "type", None) == "human"
    ]
    if len(human_indexes) <= turn_count:
        return messages
    return messages[human_indexes[-turn_count] :]


def collect_tool_trace(messages):
    """Pair each tool call with its observation for display in the chat."""
    trace = []
    calls_by_id = {}

    for message in messages:
        for call in getattr(message, "tool_calls", []):
            item = {
                "name": call["name"],
                "args": call["args"],
                "result": "",
            }
            trace.append(item)
            if call.get("id"):
                calls_by_id[call["id"]] = item

        if getattr(message, "type", None) == "tool":
            item = calls_by_id.get(getattr(message, "tool_call_id", None))
            if item:
                item["result"] = message.content

    return trace


def make_reply(question, agent_messages):
    """Call the agent with the last three turns and return display data."""
    context = recent_turns(agent_messages)
    input_messages = [*context, {"role": "user", "content": question}]
    result = run_agent(input_messages)
    all_messages = result["messages"]
    turn_messages = all_messages[len(context) :]
    answer = all_messages[-1].content

    video_urls = list(dict.fromkeys(YOUTUBE_URL_PATTERN.findall(answer)))
    return {
        "answer": answer,
        "agent_messages": all_messages,
        "video_urls": video_urls,
        "tool_trace": collect_tool_trace(turn_messages),
    }


def render_message(message):
    """Render a chat turn, including any selected video and tool trace."""
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

        if message["role"] == "assistant":
            for video_url in message.get("video_urls", []):
                st.video(video_url)

            tool_trace = message.get("tool_trace", [])
            if tool_trace:
                with st.expander("사용한 도구"):
                    for item in tool_trace:
                        st.markdown(f"**{item['name']}**")
                        st.write("인자:", item["args"])
                        st.write("결과:", item["result"])


st.set_page_config(page_title="내 일정과 공부 도우미", page_icon=":material/event:")
st.title("내 일정과 공부 도우미")
st.caption("공휴일, 할 일, 공부할 영상을 물어보세요.")

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "agent_messages" not in st.session_state:
    st.session_state.agent_messages = []

with st.chat_message("assistant"):
    st.markdown("공휴일, 할 일, 공부할 영상을 물으면 답합니다.")

for message in st.session_state.chat_history:
    render_message(message)

question = st.chat_input("예: 이번 달 공휴일에 볼 면접 준비 영상 하나 찾아 줘")
if question:
    user_message = {"role": "user", "content": question}
    st.session_state.chat_history.append(user_message)
    render_message(user_message)

    with st.chat_message("assistant"):
        with st.spinner("답을 만들고 있습니다"):
            reply = make_reply(question, st.session_state.agent_messages)

        assistant_message = {
            "role": "assistant",
            "content": reply["answer"],
            "video_urls": reply["video_urls"],
            "tool_trace": reply["tool_trace"],
        }
        st.markdown(assistant_message["content"])
        for video_url in assistant_message["video_urls"]:
            st.video(video_url)

        if assistant_message["tool_trace"]:
            with st.expander("사용한 도구"):
                for item in assistant_message["tool_trace"]:
                    st.markdown(f"**{item['name']}**")
                    st.write("인자:", item["args"])
                    st.write("결과:", item["result"])

    st.session_state.agent_messages = reply["agent_messages"]
    st.session_state.chat_history.append(assistant_message)
