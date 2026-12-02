import json
import socketio
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage, AIMessageChunk, AIMessage
from langchain.agents.middleware import AgentMiddleware

from config import get_settings
from routers.service import init_llm, get_mcp_client, get_react_agent

# init essentials
ai_settings = get_settings()
llm = init_llm(ai_settings.model_name, ai_settings.base_url, ai_settings.api_key, ai_settings.temperature)
client = get_mcp_client()

# cors_allowed_origins="*": the browser's Origin header is the frontend's own
# origin (nginx), but python-socketio's default origin check still rejects
# it as a mismatch when the connection arrives through a reverse proxy.
ai_chat_sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",
)

def tool_message_text(message: ToolMessage) -> str:
    """Plain-text form of a tool's result for display.

    MCP tools return content as a list of blocks like
    [{'type': 'text', 'text': '19', ...}]; plain tools may return a string.
    """
    if isinstance(message.content, str):
        return message.content
    texts = [block.get("text", "") for block in message.content
             if isinstance(block, dict) and block.get("type") == "text"]
    if texts:
        return "\n".join(texts)
    structured = (message.artifact or {}).get("structured_content") \
        if isinstance(message.artifact, dict) else None
    return json.dumps(structured) if structured is not None else ""

@ai_chat_sio.event
async def chat_message(socket_id, data):
    session_id, msg = data['session_id'], data['msg']
    # To-do: Implement fetching chat history from the database.
    tools = await client.get_tools()
    agent_workflow = get_react_agent(llm, tools)
    # print(agent.get_graph().draw_ascii())
    msg_with_history = [
        SystemMessage("You are an experienced faculty, familiar with academic policies and procedures in \
every majors. You are given all kinds of resources to assist students to answer their questions. \
Please use tools to loop up resources, including faculty list, courses requirement, etc. \
In order to give a reliable answer, you may need to go through all the resources."),
        HumanMessage(msg),
    ]
    async for mode, payload in agent_workflow.astream({"messages": msg_with_history},
                                         stream_mode=["messages", "updates"]):
        if mode == "updates" and "agent" in payload:
            for m in payload["agent"]["messages"]:
                for tool_call in getattr(m, "tool_calls", None) or []:
                    await ai_chat_sio.emit("tool_call",
                        {"tool_call_id": tool_call["id"],
                         "tool_name": tool_call["name"],
                         "args": json.dumps(tool_call["args"])},
                        to=socket_id)
        elif mode == "updates" and "tools" in payload:
            for m in payload["tools"]["messages"]:
                if isinstance(m, ToolMessage):
                    # tool_call_id pairs the result with its earlier tool_call event
                    await ai_chat_sio.emit("tool_result",
                        {"tool_call_id": m.tool_call_id,
                         "tool_name": m.name,
                         "content": tool_message_text(m),
                         "is_error": m.status == "error"},
                        to=socket_id)
        elif mode == "messages":
            message, _meta = payload
            if isinstance(message, AIMessageChunk) and message.content:
                await ai_chat_sio.emit("llm_response",
                    {"content_chunk": message.content}, to=socket_id)

    # To-do: Implement saving chat history to the database.
    return {"done": True}