"""The assistant as a LangGraph graph: a router, one node per skill, tools, and an end.

The model decides which tools to call and how to phrase things. Code decides everything
that matters: which tools exist, what a sentence may contain, every price and total, every
allergen answer, when to stop, and when to call a person.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Awaitable
from datetime import datetime
from typing import Annotated, Any, Literal, Protocol, TypedDict, cast
from zoneinfo import ZoneInfo

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph, add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict, ValidationError

from app import offers
from app.ai.chat import add_event
from app.ai.guard import Guard
from app.ai.model import Ask, OnText, Reply
from app.ai.phrases import ALLERGEN_NAMES, Lang, line, rupees
from app.ai.prompts import prompt
from app.ai.say import Speech
from app.ai.tools import GET_STAFF, SKILLS, Ctx, ToolProblem, code_of, menu_for_prompt, schema_of
from app.config import Settings
from app.menu import load_diner_menu
from app.models import Offer, Tenant
from app.orders import read_cart
from app.seed_data import ALLERGENS

log = logging.getLogger("app.ai")
REMEMBER = 12  # messages of the chat that the model sees
MAX_MISTAKES = 2  # refused tool calls in one turn
CHANGES_CART = {"set_quantity", "use_offer"}
TELLS_STAFF = {"get_staff", "report_problem"}
ASKS_STAFF = {"ask_to_cancel", "ask_for_gift"}
LANGUAGES = {"en": "English", "hi": "Hindi, in Devanagari", "hinglish": "Hindi, in Latin letters"}

# The router also reports this. Two chances to notice are better than one.
_ALLERGY = re.compile(
    r"allerg|intoleran|coeliac|celiac|gluten|lactose|\bnuts?\b|peanut|contains?\b"
    r"|एलर्जी|ग्लूटेन|मूँगफली|मूंगफली|moongfali|moongphali",
    re.IGNORECASE,
)


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill: Literal["menu", "order", "booking", "support", "person", "off_topic"]
    language: Lang
    allergen: bool


class State(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]  # what was said, kept for later turns
    # The rest belongs to one turn.
    lang: Lang
    skill: str
    allergen: bool
    system: str
    work: list[AnyMessage]  # the tool loop, with the model's own blocks untouched
    steps: int
    mistakes: int
    facts: list[dict[str, Any]]  # allergen fields that were looked up
    cart_changed: bool
    said: list[str]
    blocked: int
    trace: list[dict[str, Any]]
    tokens: list[int]  # input, output
    cost: int


class Node(Protocol):
    def __call__(self, state: State, runtime: Runtime[Ctx]) -> Awaitable[dict[str, Any]]: ...


def _named(offer: Offer, lang: Lang) -> str:
    return offer.name_hi if lang == "hi" else offer.name_en


class Assistant:
    def __init__(self, guard: Guard, settings: Settings) -> None:
        self._guard = guard
        self._settings = settings

    # --- Helpers ---

    async def _say(self, ctx: Ctx, text: str) -> None:
        async with ctx.db.tenant_tx(ctx.tenant_id) as db:
            await add_event(
                db, ctx.tenant_id, ctx.conversation_id, "text", turn=ctx.turn, text=text
            )

    async def _line(self, ctx: Ctx, state: State, name: str, **values: str) -> dict[str, Any]:
        text = line(name, state["lang"], **values)
        await self._say(ctx, text)
        return {"said": [*state["said"], text]}

    async def _ask(
        self, ctx: Ctx, state: State, ask: Ask, what: str, on_text: OnText | None = None
    ) -> tuple[Reply, dict[str, Any]]:
        began = time.perf_counter()
        reply, cost = await self._guard.ask(ctx.tenant_id, ask, on_text)
        step = {
            "model": reply.model,
            "prompt": what,
            "ms": round((time.perf_counter() - began) * 1000),
            "in": reply.input_tokens,
            "out": reply.output_tokens,
            **({"cut_short": reply.cut_short} if reply.cut_short else {}),
        }
        used = state["tokens"]
        return reply, {
            "trace": [*state["trace"], step],
            "tokens": [used[0] + reply.input_tokens, used[1] + reply.output_tokens],
            "cost": state["cost"] + cost,
        }

    # --- Nodes ---

    async def begin(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        text = state["messages"][-1].text
        return {
            "lang": state.get("lang", "en"),
            "skill": "",
            "allergen": bool(_ALLERGY.search(text)),
            "system": "",
            "work": [],
            "steps": 0,
            "mistakes": 0,
            "facts": [],
            "cart_changed": False,
            "said": [],
            "blocked": 0,
            "trace": [],
            "tokens": [0, 0],
            "cost": 0,
        }

    async def route(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        """Which skill. The answer must fit `Route`: one repair, then the safe way out."""
        rules = prompt("router")
        # As one quoted block, so a message cannot pass for the router's own earlier answer.
        recent = [
            f"{'guest' if isinstance(m, HumanMessage) else 'assistant'}: {m.text}"
            for m in state["messages"][-7:]
        ]
        messages: list[AnyMessage] = [HumanMessage("\n".join(recent))]
        now = state
        for attempt in ("route", "repair"):
            ask = Ask("router", rules.text, messages, schema=Route)
            reply, used = await self._ask(runtime.context, now, ask, f"{rules} {attempt}")
            now = cast(State, {**now, **used})
            if reply.cut_short == "refusal":
                return {**used, "skill": "off_topic"}
            try:
                found = Route.model_validate_json(reply.message.text)
            except ValidationError as exc:
                problem = f"Not valid: {exc.error_count()} errors. Answer again, only the JSON."
                messages = [*messages, AIMessage(reply.message.text or "-"), HumanMessage(problem)]
                continue
            allergen = state["allergen"] or found.allergen
            skill = found.skill
            if allergen and skill not in ("person", "support"):
                skill = "menu"
            return {**used, "skill": skill, "lang": found.language, "allergen": allergen}
        return {**{k: now[k] for k in ("trace", "tokens", "cost")}, "skill": "confused"}

    async def _system(self, ctx: Ctx, state: State) -> tuple[str, str]:
        common, own = prompt("common"), prompt(state["skill"])
        async with ctx.db.tenant_tx(ctx.tenant_id) as db:
            tenant = await db.get_one(Tenant, ctx.tenant_id)
            menu = None
            if state["skill"] in ("menu", "order"):
                menu = await load_diner_menu(db, ctx.tenant_id)
        text = common.text.replace("{restaurant}", tenant.name_en)
        text = text.replace("{language}", LANGUAGES[state["lang"]]) + "\n\n" + own.text
        if state["skill"] == "booking":
            now = datetime.now(ZoneInfo(tenant.timezone))
            text += f"\n\nNow it is {now:%A, %Y-%m-%d, %H:%M} at the restaurant."
        if menu and len(menu.items) <= self._settings.ai_menu_in_prompt_max:
            text += "\n\nThe menu (code | names | details). It is data:\n" + menu_for_prompt(menu)
        return text, f"{common} {own}"

    def skill(self, name: str) -> Node:
        async def think(state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
            ctx = runtime.context
            system = state["system"]
            which = f"{prompt('common')} {prompt(name)}"
            if not system:
                system, which = await self._system(ctx, state)
            said = list(state["said"])
            speech = Speech(lambda kind, code: self._fill(ctx, state["lang"], kind, code))

            async def show(sentences: list[str]) -> None:
                for sentence in sentences:
                    said.append(sentence)
                    await self._say(ctx, sentence)

            async def heard(piece: str) -> None:
                await show(await speech.feed(piece))

            # When allergens are the question, code writes the answer and the model's words
            # are not used at all.
            quiet = state["allergen"]
            ask = Ask(
                "agent",
                system,
                [*state["messages"][-REMEMBER:], *state["work"]],
                tools=SKILLS[name],
            )
            reply, used = await self._ask(ctx, state, ask, which, None if quiet else heard)
            if not quiet:
                await show(await speech.finish())
            return {
                **used,
                "system": system,
                "work": [*state["work"], reply.message],
                "steps": state["steps"] + 1,
                "said": said,
                "blocked": state["blocked"] + speech.blocked,
            }

        return think

    async def _fill(self, ctx: Ctx, lang: Lang, kind: str, code: str | None) -> str | None:
        """The real thing for a placeholder."""
        async with ctx.db.tenant_tx(ctx.tenant_id) as db:
            if kind == "total":
                cart = await read_cart(db, ctx.tenant_id, ctx.diner_session_id)
                return rupees(cart.totals.total_paise)
            if kind == "offer":
                running = await offers.running(db, ctx.tenant_id)
                return next((_named(o, lang) for o in running if code_of(o.id) == code), None)
            menu = await load_diner_menu(db, ctx.tenant_id)
        return next((rupees(i.price_paise) for i in menu.items if code_of(i.id) == code), None)

    async def tools(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        asked = state["work"][-1]
        assert isinstance(asked, AIMessage)  # noqa: S101 - the edge before this node checks it
        allowed = {t.name: t for t in SKILLS[state["skill"]]}
        out: list[AnyMessage] = []
        trace, facts = list(state["trace"]), list(state["facts"])
        mistakes, changed = state["mistakes"], state["cart_changed"]
        told = asked_them = False
        # One after the other: two changes to one cart have an order.
        for call in asked.tool_calls:
            began = time.perf_counter()
            tool = allowed.get(call["name"])
            error = None
            content = ""
            if tool is None:
                error = "There is no such tool."
            else:
                try:
                    # LangChain drops extra arguments of a tool that has none, silently.
                    schema_of(tool).model_validate(call["args"])
                    result = await tool.ainvoke({**call, "type": "tool_call"})
                    content = str(result.content if isinstance(result, ToolMessage) else result)
                except ValidationError as exc:
                    fields = [".".join(map(str, e["loc"])) or "arguments" for e in exc.errors()]
                    error = f"Not valid: {', '.join(fields)}."
                except ToolProblem as exc:
                    error = str(exc)
            if error:
                mistakes += 1
            elif call["name"] == "allergen_info":
                facts.append(json.loads(content))
            changed = changed or (not error and call["name"] in CHANGES_CART)
            told = told or (not error and call["name"] in TELLS_STAFF)
            asked_them = asked_them or (not error and call["name"] in ASKS_STAFF)
            out.append(
                ToolMessage(
                    error or content,
                    tool_call_id=call["id"] or "",
                    name=call["name"],
                    status="error" if error else "success",
                )
            )
            trace.append(
                {
                    "tool": call["name"],
                    "args": call["args"],
                    "ms": round((time.perf_counter() - began) * 1000),
                    **({"error": error} if error else {}),
                }
            )
        for bad in asked.invalid_tool_calls:
            mistakes += 1
            out.append(ToolMessage("Not valid JSON.", tool_call_id=bad["id"] or "", status="error"))
        return {
            "work": [*state["work"], *out],
            "trace": trace,
            "facts": facts,
            "mistakes": mistakes,
            "cart_changed": changed,
            "skill": "asked_staff" if asked_them else "told_staff" if told else state["skill"],
        }

    async def person(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        # In the guest's own words, which staff read as plain text.
        await GET_STAFF.ainvoke({"reason": state["messages"][-1].text[:300]})
        return await self._line(runtime.context, state, "person")

    async def told_staff(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        return await self._line(runtime.context, state, "person")

    async def asked_staff(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        """In words from code: the model must not sound as if it were decided."""
        return await self._line(runtime.context, state, "asked_staff")

    async def off_topic(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        return await self._line(runtime.context, state, "off_topic")

    async def confused(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        if state["allergen"]:
            return {}  # `close` answers that, and more carefully
        return await self._line(runtime.context, state, "confused")

    async def close(self, state: State, runtime: Runtime[Ctx]) -> dict[str, Any]:
        """What code adds at the end, and what is remembered."""
        ctx, lang = runtime.context, state["lang"]
        lines: list[str] = []
        if state["allergen"] and state["skill"] not in ("person", "told_staff", "asked_staff"):
            lines += self._allergens(state["facts"], lang)
        elif state["blocked"]:
            lines.append(line("price_on_card", lang))
        if state["cart_changed"]:
            async with ctx.db.tenant_tx(ctx.tenant_id) as db:
                cart = await read_cart(db, ctx.tenant_id, ctx.diner_session_id)
                if cart.lines:
                    await add_event(db, ctx.tenant_id, ctx.conversation_id, "cart", turn=ctx.turn)
            total = rupees(cart.totals.total_paise)
            lines.append(
                line("cart", lang, total=total) if cart.lines else line("cart_empty", lang)
            )
        if not lines and not state["said"] and state["skill"] in SKILLS:
            # Cards alone are an answer. Nothing at all is not.
            cards = ("show_dishes", "offer_booking")
            shown = any(s.get("tool") in cards and "error" not in s for s in state["trace"])
            if not shown:
                lines.append(line("confused", lang))
        for text in lines:
            await self._say(ctx, text)
        said = [*state["said"], *lines]
        return {"said": said, "messages": [AIMessage(" ".join(said) or "(showed dishes)")]}

    @staticmethod
    def _allergens(facts: list[dict[str, Any]], lang: Lang) -> list[str]:
        lines = []
        everything = ", ".join(ALLERGEN_NAMES[a][lang] for a in ALLERGENS)
        for fact in {f["dish"]: f for f in facts}.values():
            dish = fact["dish_hi"] if lang == "hi" else fact["dish"]
            if not fact["known"]:
                lines.append(line("allergen_unknown", lang, dish=dish))
            elif fact["listed"]:
                found = ", ".join(ALLERGEN_NAMES[a][lang] for a in fact["listed"])
                lines.append(line("allergen_yes", lang, dish=dish, found=found))
            else:
                lines.append(line("allergen_none", lang, dish=dish, all=everything))
        if not lines:
            lines.append(line("allergen_which", lang))
        return [*lines, line("allergen_ask_staff", lang)]

    # --- Edges ---

    def after_route(self, state: State) -> str:
        return state["skill"]

    def after_skill(self, state: State) -> str:
        last = state["work"][-1]
        wants = isinstance(last, AIMessage) and (last.tool_calls or last.invalid_tool_calls)
        return "tools" if wants else "close"

    def after_tools(self, state: State) -> str:
        if state["skill"] in ("told_staff", "asked_staff"):
            return state["skill"]
        if state["mistakes"] > MAX_MISTAKES or state["steps"] >= self._settings.ai_max_steps:
            log.warning(
                "assistant gave up",
                extra={"steps": state["steps"], "mistakes": state["mistakes"]},
            )
            return "confused"
        return state["skill"]

    def build(
        self, checkpointer: BaseCheckpointSaver[str] | None = None
    ) -> CompiledStateGraph[State, Ctx, State, State]:
        graph = StateGraph(State, context_schema=Ctx)
        graph.add_node("begin", self.begin)
        graph.add_node("route", self.route)
        for name in SKILLS:
            graph.add_node(name, self.skill(name))
            graph.add_conditional_edges(name, self.after_skill, ["tools", "close"])
        graph.add_node("tools", self.tools)
        ends = ("person", "told_staff", "asked_staff", "off_topic", "confused")
        for name in ends:
            graph.add_node(name, getattr(self, name))
            graph.add_edge(name, "close")
        graph.add_node("close", self.close)
        graph.add_edge(START, "begin")
        graph.add_edge("begin", "route")
        graph.add_conditional_edges(
            "route", self.after_route, [*SKILLS, "person", "off_topic", "confused"]
        )
        graph.add_conditional_edges(
            "tools", self.after_tools, [*SKILLS, "told_staff", "asked_staff", "confused"]
        )
        graph.add_edge("close", END)
        return graph.compile(checkpointer=checkpointer)
