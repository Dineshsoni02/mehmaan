"""The steps of an approval as a LangGraph graph with its own saved thread.

    check -> ask (waits) -> recheck -> execute -> tell
                 no, or too late ----------------> tell

It is apart from the chat's graph so that the guest can go on talking while staff think.
There is no model in it: between the answer and the action only code runs.
"""

from __future__ import annotations

import uuid
from typing import Any, TypedDict

from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt

from app import approvals
from app.ai.tools import APPROVED_ONLY, Approved, schema_of

TOOLS: dict[str, BaseTool] = {t.name: t for t in APPROVED_ONLY}


class Flow(TypedDict, total=False):
    # Saved before the pause. After it, these and nothing else are used.
    action: str
    args: dict[str, Any]
    args_hash: str
    answer: str
    why: str | None


async def check(state: Flow, runtime: Runtime[Approved]) -> Flow:
    """Is this an action we know, with arguments that fit, and is it the one on record?"""
    schema_of(TOOLS[state["action"]]).model_validate(state["args"])
    if approvals.fingerprint(state["action"], state["args"]).hex() != state["args_hash"]:
        raise ValueError("the saved arguments do not match their fingerprint")
    return {}


def ask(state: Flow) -> Flow:
    """Only waits. It starts again from the top when the answer comes."""
    answer = interrupt({"action_requests": [{"name": state["action"], "args": state["args"]}]})
    return {"answer": answer["decisions"][0]["type"]}


def after_ask(state: Flow) -> str:
    return "recheck" if state["answer"] == "approve" else "tell"


async def recheck(state: Flow, runtime: Runtime[Approved]) -> Flow:
    c = runtime.context
    return {"why": await approvals.recheck(c.db, c.tenant_id, c.approval_id)}


def after_recheck(state: Flow) -> str:
    return "tell" if state.get("why") else "execute"


async def execute(state: Flow, runtime: Runtime[Approved]) -> Flow:
    result = await TOOLS[state["action"]].ainvoke(state["args"])
    return {"why": result["not_done_because"]}


async def tell(state: Flow, runtime: Runtime[Approved]) -> Flow:
    c = runtime.context
    await approvals.finish(c.db, c.tenant_id, c.approval_id, state.get("why"))
    return {}


def build(
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> CompiledStateGraph[Flow, Approved, Flow, Flow]:
    graph = StateGraph(Flow, context_schema=Approved)
    for node in (check, ask, recheck, execute, tell):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "check")
    graph.add_edge("check", "ask")
    graph.add_conditional_edges("ask", after_ask, ["recheck", "tell"])
    graph.add_conditional_edges("recheck", after_recheck, ["execute", "tell"])
    graph.add_edge("execute", "tell")
    graph.add_edge("tell", END)
    return graph.compile(checkpointer=checkpointer)


def start(row: Any) -> Flow:
    return Flow(action=row.action, args=row.args, args_hash=row.args_hash.hex())


def thread(thread_id: uuid.UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(thread_id)}}
