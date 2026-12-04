import os
from typing import TypedDict

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain.chat_models import init_chat_model
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, START, END

import exposure

load_dotenv()


# ---------- The AI "form": a short briefing for the treasurer ----------
class Briefing(BaseModel):
    headline: str = Field(description="One-line headline, maximum 15 words")
    summary: str = Field(description="3 to 5 plain-language sentences for a treasurer")


model = init_chat_model(os.environ["MODEL_NAME"], model_provider="google_genai")

briefing_chain = ChatPromptTemplate.from_messages([
    ("system",
     "You are a treasury analyst assistant. Write a short briefing for the treasurer "
     "using ONLY the facts provided. Never calculate, change or invent any number. "
     "Do not give investment advice. Say which items need approval and from whom."),
    ("human", "FACTS:\n{facts}"),
]) | model.with_structured_output(Briefing)


# ---------- STATE: the shared form passed from step to step ----------
class FxState(TypedDict):
    findings: list    # every bucket checked (calculated by code)
    actions: list     # only the ones that break policy
    headline: str     # written by the AI
    summary: str      # written by the AI
    status: str


# ---------- NODES: the steps ----------
def analyze(state: FxState):
    findings = exposure.analyze()                       # plain Python, no AI
    actions = [f for f in findings if f["status"] != "OK"]
    return {"findings": findings, "actions": actions}


def explain(state: FxState):
    facts = "\n".join(exposure.describe(f) for f in state["actions"])
    briefing = briefing_chain.invoke({"facts": facts})  # AI only explains
    return {"headline": briefing.headline, "summary": briefing.summary}


def pending_approval(state: FxState):
    return {"status": "PENDING HUMAN APPROVAL"}


def no_action(state: FxState):
    return {
        "headline": "All exposures are within policy",
        "summary": "No hedging action is needed.",
        "status": "NO ACTION NEEDED",
    }


# ---------- DECISION ----------
def route(state: FxState):
    return "explain" if state["actions"] else "no_action"


# ---------- THE FLOWCHART ----------
graph = StateGraph(FxState)
graph.add_node("analyze", analyze)
graph.add_node("explain", explain)
graph.add_node("pending_approval", pending_approval)
graph.add_node("no_action", no_action)

graph.add_edge(START, "analyze")
graph.add_conditional_edges("analyze", route, {"explain": "explain", "no_action": "no_action"})
graph.add_edge("explain", "pending_approval")
graph.add_edge("pending_approval", END)
graph.add_edge("no_action", END)

fx_app = graph.compile()


if __name__ == "__main__":
    result = fx_app.invoke({})
    print(f"FX exposure check as of {exposure.AS_OF}\n")
    print("--- Calculated by code ---")
    for f in result["findings"]:
        print(" *", exposure.describe(f))
    print("\n--- Written by AI ---")
    print("HEADLINE:", result["headline"])
    print(result["summary"])
    print("\nSTATUS:", result["status"])
