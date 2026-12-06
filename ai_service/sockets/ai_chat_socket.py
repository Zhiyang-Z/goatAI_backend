import json
import logging
import socketio
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage, AIMessageChunk, AIMessage
from langchain.agents.middleware import AgentMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langchain_core.tools import tool
from langgraph.types import Command, interrupt
from langfuse.langchain import CallbackHandler
from langfuse import propagate_attributes
from langfuse import observe

from config import get_settings
from routers.service import init_llm, get_mcp_client, get_react_agent
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from main import fastapi_app

# init essentials
ai_settings = get_settings()
# logger = logging.getLogger(__name__)
llm = init_llm(ai_settings.model_name, ai_settings.base_url, ai_settings.api_key, ai_settings.temperature)
client = get_mcp_client()
mem_checkpointer = InMemorySaver()
langfuse_handler = CallbackHandler() # for monitoring

# cors_allowed_origins="*": the browser's Origin header is the frontend's own
# origin (nginx), but python-socketio's default origin check still rejects
# it as a mismatch when the connection arrives through a reverse proxy.
ai_chat_sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",
)


class TracingAsyncPostgresSaver(AsyncPostgresSaver):
    """Log the thread_id passed to each checkpoint write while diagnosing IDs."""

    async def aput(self, config, checkpoint, metadata, new_versions):
        thread_id = config.get("configurable", {}).get("thread_id")
        if isinstance(thread_id, bytes):
            # logger.warning("decoding checkpoint thread_id bytes: %r", thread_id)
            thread_id = thread_id.decode("utf-8")
            config = {
                **config,
                "configurable": {
                    **config["configurable"],
                    "thread_id": thread_id,
                },
            }
        # logger.warning(
        #     "checkpoint aput thread_id=%r type=%s",
        #     thread_id,
        #     type(thread_id).__name__,
        # )
        return await super().aput(config, checkpoint, metadata, new_versions)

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

@tool
def query_for_info(questions: list[dict]) -> str:
    """Ask the user multiple clarifying questions in one turn when details are missing.

    Each item in `questions` should have:
    - `field`: short key name (e.g., "major", "goal", "schedule")
    - `question`: clear prompt for the user
    """
    answers = interrupt(
        {
            "type": "query_more_info",
            "questions": questions,
        }
    )
    # On resume, `answers` is whatever you pass to Command(resume=answers)
    return str(answers)

@observe(name="exec_agent_workflow")
async def exec_agent_workflow(socket_id, agent_workflow, config, input_value):
    # thread_id = config.get("configurable", {}).get("thread_id")
    # logger.warning(
    #     "astream thread_id=%r type=%s",
    #     thread_id,
    #     type(thread_id).__name__,
    # )
    async for mode, payload in agent_workflow.astream(
                                                input_value,
                                                config=config,                                                      
                                                stream_mode=["messages", "updates"],
                                                durability="exit"):
        if mode == "updates" and "__interrupt__" in payload:
            # payload["__interrupt__"] is a tuple of Interrupt objects
            interrupt_item = payload["__interrupt__"][0]
            await ai_chat_sio.emit(
                "user_input_required",
                {
                    "session_id": config["configurable"]["thread_id"],
                    "interrupt_id": getattr(interrupt_item, "id", None),
                    "payload": interrupt_item.value,
                },
                to=socket_id,
            )
        elif mode == "updates" and "agent" in payload:
            # message, _meta = payload
            # if isinstance(message, AIMessageChunk) and message.content:
            #     await ai_chat_sio.emit("llm_response", {"content_chunk": message.content}, to=socket_id)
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

@ai_chat_sio.event
async def chat_message(socket_id, data):
    session_id, msg = data['session_id'], data['msg']
    async with TracingAsyncPostgresSaver.from_conn_string(ai_settings.database_url) as checkpointer:
        tools = await client.get_tools()
        tools.append(query_for_info)
        agent_workflow = get_react_agent(llm, tools, checkpointer, store=None)
        # print(agent.get_graph().draw_ascii())
        # logger.warning(
        #     "chat_message session_id=%r type=%s",
        #     session_id,
        #     type(session_id).__name__,
        # )
        config = {"configurable": {"thread_id": session_id}, "callbacks": [langfuse_handler]}
        snapshot = await agent_workflow.aget_state(config)
        history = snapshot.values.get("messages", None)
        msg_with_history = [
            SystemMessage("You are an experienced faculty in Worcester Polytechnic Institute, WPI. You are familiar with academic policies and procedures in \
every majors. You are given all kinds of resources to assist students to answer their questions. \
You should use tools to look up resources, including faculty list, courses requirement, etc. \
Sometimes, you may need to check multiple resources and the doc title may not explicitly contain the answer to students' questions. \
Please answer students' questions based on the resources you found and keep your answers concise. If you cannot find any relevant resources, \
you SHOULDN'T make up anything, ONLY use the information provided, Don't do any assumptions, and for reliability, Please list the sources you used after each conclusion. \
To aoid confusion, you should ALWAYS ask students' base info, but only necessary info, before answering their questions. \
If you receive questions unrelated to academic policies and procedures, you should politely decline to answer and suggest students to contact the relevant department for assistance."),
            HumanMessage(msg),
        ] if history is None else [*history, HumanMessage(msg)]
        # start to run the agent workflow and stream the results back to the client
        with propagate_attributes(trace_name="goatAI", session_id=session_id):
            await exec_agent_workflow(socket_id, agent_workflow, config, {"messages": msg_with_history})
        snapshot = await agent_workflow.aget_state(config)
    return {"done": not bool(snapshot.next), "paused": bool(snapshot.next)}


@ai_chat_sio.event
async def resume_agent(socket_id, data):
    session_id, answers = data.get("session_id"), data.get("answers")
    if not session_id or not isinstance(answers, dict):
        return {"done": False, "error": "A session and answer map are required."}

    async with TracingAsyncPostgresSaver.from_conn_string(ai_settings.database_url) as checkpointer:
        tools = await client.get_tools()
        tools.append(query_for_info)
        agent_workflow = get_react_agent(llm, tools, checkpointer, store=None)
        config = {"configurable": {"thread_id": session_id}, "callbacks": [langfuse_handler]}
        snapshot = await agent_workflow.aget_state(config)
        if not snapshot.next:
            return {"done": False, "error": "This conversation is not waiting for answers."}
        with propagate_attributes(trace_name="goatAI", session_id=session_id):
            await exec_agent_workflow(socket_id, agent_workflow, config, Command(resume=answers))
        snapshot = await agent_workflow.aget_state(config)
    return {"done": not bool(snapshot.next), "paused": bool(snapshot.next)}
