import stat

from langchain_openai import ChatOpenAI
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import StateGraph, MessagesState, START
from langgraph.prebuilt import ToolNode, tools_condition
from functools import lru_cache

from config import get_settings

ai_settings = get_settings()

@lru_cache()
def init_llm(model_name: str, base_url: str, api_key: str="EMPTY", temperature: float=0.1) -> ChatOpenAI:
    """
    Initialize the ChatOpenAI model with the given parameters.

    Args:
        model_name (str): The name of the model to use.
        base_url (str): The base URL for the API.
        api_key (str): The API key for authentication.

    Returns:
        ChatOpenAI: An instance of the ChatOpenAI model.
    """
    llm = ChatOpenAI(
        model=model_name,
        base_url=base_url,
        api_key=api_key,
        temperature=temperature,
    )
    return llm

@lru_cache()
def get_mcp_client() -> MultiServerMCPClient:
    client = MultiServerMCPClient(
    {
        "goat_mcp": {
            "transport": "http",
            "url": ai_settings.mcp_url,
        }
    }
    )
    return client

def get_react_agent(llm, tools, ckp, store=None):
    agent = llm.bind_tools(tools)
    # return create_agent(llm, tools, middleware=middleware)
    async def agent_node(state: MessagesState):
        response = await agent.ainvoke(state["messages"])
        return {"messages": [response]}
    def after_tools(state: MessagesState):
        return {
            "messages": [
                *state["messages"],
                SystemMessage("Please use more tool calls to fetch resources, if you think the current external information is insufficient.")
            ]
        }
    # start building the state graph for the react agent
    builder = StateGraph(MessagesState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", ToolNode(tools))
    builder.add_node("after_tools", after_tools)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "after_tools")
    builder.add_edge("after_tools", "agent")

    agent_workflow = builder.compile(checkpointer=ckp, store=store)
    return agent_workflow