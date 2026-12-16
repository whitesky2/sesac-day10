"""Create and invoke the study and schedule assistant agent."""

from tools import (
    add_todo,
    days_until,
    find_special_days,
    get_today,
    get_video_details,
    list_todos,
    search_videos,
)
from langchain.agents import create_agent
from langchain_upstage import ChatUpstage


SYSTEM_PROMPT = """\
[역할]
너는 공부 일정과 할 일, 한국 공휴일·기념일, 공부 영상을 도와주는 한국어 비서다.

[규칙]
- 오늘 날짜나 상대 날짜를 해석해야 하면 먼저 get_today를 호출해 기준 날짜를 확인한다.
- 공휴일이나 기념일을 물으면 find_special_days를 사용한다. 공휴일은 kind="holiday", 기념일은 kind="anniversary"로 조회한다.
- 날짜까지 남은 날은 days_until을 사용한다. 공휴일을 찾은 뒤 남은 날도 물으면 조회한 날짜를 기준으로 계산한다.
- 할 일을 등록해 달라고 하면 add_todo를 사용한다. 등록 요청이 없으면 할 일을 추가하지 않는다.
- 할 일을 확인해 달라고 하면 list_todos를 사용한다.
- 영상을 찾으면 search_videos를 사용한다. 조회수, 좋아요 수, 길이를 물으면 검색 결과에서 얻은 ID로 get_video_details를 사용한다.
- 도구 결과에 없는 날짜, 할 일, 영상 정보, 숫자를 만들어 내지 않는다.
- 도구가 오류나 결과 없음을 반환하면 그 상태를 사용자에게 그대로 알린다.
- 여러 단계가 필요한 질문은 필요한 도구를 순서대로 호출하고, 관찰된 결과만 연결한다.

[출력 형식]
- 먼저 질문에 대한 답을 간결하게 말한다.
- 여러 날짜나 할 일이 있으면 목록으로 표시한다.
- 영상 결과에는 제목, 채널, 주소를 표시한다.
- 조회수가 없거나 영상 상세 정보를 찾지 못하면 그 사실을 분명히 알린다.
"""


AGENT_TOOLS = [
    get_today,
    find_special_days,
    days_until,
    add_todo,
    list_todos,
    search_videos,
    get_video_details,
]


def create_schedule_agent():
    """Build the agent with Solar and the tools from steps 1–3."""
    model = ChatUpstage(
        model="solar-mini-4-5",
        base_url="https://api.upstage.ai/v1",
    )
    return create_agent(
        model=model,
        tools=AGENT_TOOLS,
        system_prompt=SYSTEM_PROMPT,
    )


def run_agent(question: str):
    """Run one user question and return the agent's messages and tool trace."""
    agent = create_schedule_agent()
    return agent.invoke({"messages": [{"role": "user", "content": question}]})
