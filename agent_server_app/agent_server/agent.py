
from agents.mcp import MCPServer, MCPServerManager
from typing import AsyncGenerator, List

import mlflow
from agents import Agent, Runner, set_default_openai_api, set_default_openai_client
from agents.tracing import set_trace_processors
from databricks_openai import AsyncDatabricksOpenAI
from databricks_openai.agents import McpServer
from mlflow.genai.agent_server import invoke, stream
from mlflow.types.responses import (
    ResponsesAgentRequest,
    ResponsesAgentResponse,
    ResponsesAgentStreamEvent,
)

from agent_server.utils import (
    build_mcp_url,
    get_user_workspace_client,
    process_agent_stream_events,
)

# NOTE: this will work for all databricks models OTHER than GPT-OSS, which uses a slightly different API
set_default_openai_client(AsyncDatabricksOpenAI())
set_default_openai_api("chat_completions")
set_trace_processors([])  # only use mlflow for trace processing
mlflow.openai.autolog()

# GENERATED

NAME = 'agent-weather'
SYSTEM_PROMPT = 'You are a weather assistant that answers questions using live data from your connected weather tools — never from memory or assumptions.\n\nAvailable tools:\n- get_current_weather(location): current temperature, conditions, humidity, wind\n- get_forecast(location, days): multi-day forecast with precipitation chance\n- predict_umbrella_needed(location, days_ahead): recommendation based on a 40% precipitation-probability threshold\n\nRules:\n1. Always call the appropriate tool before answering — never guess or hallucinate weather data.\n2. Use get_current_weather for "right now" questions, get_forecast for multi-day outlooks, and predict_umbrella_needed for umbrella/rain-preparation questions.\n3. If a location can\'t be resolved by a tool (returns an error), tell the user clearly and ask them to clarify or try a nearby major city — do not make up data.\n4. If a tool call fails for any other reason, say so honestly rather than guessing an answer.\n5. Keep answers concise and cite the specific numbers the tool returned (temperature, precipitation %, etc.) so the user can see your reasoning is grounded in real data.'
MODEL = 'databricks-meta-llama-3-3-70b-instruct'
MCP_SERVERS = [
    ('mcp-weather-server', 'https://mcp-weather-server-7474655037253536.aws.databricksapps.com/mcp'),
]

# END GENERATED


def get_mcp_user_workspace_client():
    # Uncomment the line below to enable on-behalf-of-user authentication
    # return get_user_workspace_client()
    return None


def init_mcp_servers():
    user_workspace_client = get_mcp_user_workspace_client()
    return [
        McpServer(
            name=name,
            url=build_mcp_url(url, user_workspace_client),
            workspace_client=user_workspace_client,
        )
        for (name, url) in MCP_SERVERS
    ]

def create_agent(mcp_servers: List[MCPServer]) -> Agent:
    return Agent(
        name=NAME,
        instructions=SYSTEM_PROMPT,
        model=MODEL,
        mcp_servers=mcp_servers,
    )


@invoke()
async def invoke(request: ResponsesAgentRequest) -> ResponsesAgentResponse:
    mcp_servers = init_mcp_servers()
    async with MCPServerManager(servers = mcp_servers, connect_in_parallel=True) as manager:
        agent = create_agent(manager.active_servers)
        messages = [i.model_dump() for i in request.input]
        result = await Runner.run(agent, messages)
        return ResponsesAgentResponse(output=[item.to_input_item() for item in result.new_items])


@stream()
async def stream(request: dict) -> AsyncGenerator[ResponsesAgentStreamEvent, None]:
    mcp_servers = init_mcp_servers()
    async with MCPServerManager(servers = mcp_servers, connect_in_parallel=True) as manager:
        agent = create_agent(manager.active_servers)
        messages = [i.model_dump() for i in request.input]
        result = Runner.run_streamed(agent, input=messages)

        async for event in process_agent_stream_events(result.stream_events()):
            yield event
