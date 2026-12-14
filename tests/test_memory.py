"""Follow-ups should see the two sides of the same chat and the appropriate paper context."""

import json

from atlas.agent import Agent
from atlas.settings import Settings
from atlas.replay import replay_file
from atlas.planning import DIALOGUE_BUDGET, planning_input


async def test_clarification_persists_after_restart_and_stays_in_its_chat(agent, tmp_path):
    agent.model.replies.append({"action": "clarify", "question": "My capabilities or tools in a paper?"})
    first = await agent.ask("tools", "Which tools do you have?")
    assert "dialogue" not in agent.model.requests[0]

    restarted = Agent(Settings(tmp_path), model=agent.model)
    restarted.model.replies.extend(
        [
            {"action": "chat", "answer": "I can search papers with search_papers."},
            {"action": "chat", "answer": "We discussed my tools."},
            {"action": "chat", "answer": "This chat is new."},
        ]
    )

    second = await restarted.ask("tools", "Yes, capabilities")
    assert restarted.model.requests[-1]["dialogue"] == [{"user": first["message"], "assistant": first["answer"], "action": "clarify"}]
    assert second["action"] == "chat"
    assert "search_papers" in second["answer"]
    assert restarted.library.turns("tools") == [first, second]

    await restarted.ask("tools", "What did we discuss?")
    assert [turn["assistant"] for turn in restarted.model.requests[-1]["dialogue"]] == [first["answer"], second["answer"]]

    await restarted.ask("new", "What did we discuss?")
    assert "dialogue" not in restarted.model.requests[-1]


async def test_long_chat_reaches_the_planner_and_survives_reload(agent):
    for i in range(40):
        agent.library.save_turn("long", {"message": f"Step {i}", "answer": "acknowledged", "action": "chat"})

    message = "a" * 800 + "important detail" + "b" * 600
    reply = "x" * 1050
    agent.library.save_turn("long", {"message": message, "answer": reply, "steps": ["private"], "trace_url": "private"})
    agent.model.replies.append({"action": "chat", "answer": "Step 0"})
    await agent.ask("long", "What did I say first?")

    history = agent.model.requests[-1]["dialogue"]
    assert len(history) == 41
    assert history[0]["user"] == "Step 0"
    assert history[-1]["user"] == message
    assert history[-1]["assistant"] == reply
    assert "private" not in str(history)
    assert len(agent.library.turns("long")) == 42


def test_budget_prefers_complete_recent_exchanges():
    turns = [{"message": f"{i} " + "x" * 4000, "answer": "y" * 3000, "action": "chat"} for i in range(20)]
    messages = planning_input("Follow up", None, turns)["dialogue"]

    assert 0 < len(messages) < len(turns)
    assert [m["user"] for m in messages] == [t["message"] for t in turns[-len(messages) :]]
    assert len(json.dumps(messages)) <= DIALOGUE_BUDGET

    oversized = {"message": "first " + "x" * DIALOGUE_BUDGET + " end", "answer": "y" * DIALOGUE_BUDGET + " done"}
    (message,) = planning_input("Follow up", None, [*turns, oversized])["dialogue"]
    assert message["user"].startswith("first ") and message["user"].endswith(" end")
    assert message["assistant"].endswith(" done")
    assert len(json.dumps(message, ensure_ascii=False)) <= DIALOGUE_BUDGET


async def test_table_follow_up_passes_the_last_condition_to_the_translator(agent, paper):
    scan = {"action": "scan", "tables": ["1"]}
    rows = {"a": "A1", "b": "A2"}
    agent.model.replies.extend(
        [
            scan,
            {"variables": rows, "condition": "a - b >= 2"},
            scan,
            {"variables": rows, "condition": "a - b >= 3"},
        ]
    )
    first = await agent.ask("first", "Where does Alpha beat Beta by at least 2 points?")
    second = await agent.ask("first", "And if the margin is 3?")

    for request in agent.model.requests[-2:]:
        assert request["dialogue"][-1]["assistant"] == first["answer"]
        assert request["last_scan"] == first["selection"]["scan"]
        assert "90.6" not in str(request)

    assert [row["name"] for row in second["selection"]["rows"] if row["matched"]] == ["fr"]

    changed = planning_input("Same question", paper, [first], paper.model_copy(update={"id": "b" * 20}))
    assert changed["dialogue"][0]["same_papers"] is False
    assert "last_scan" not in changed


async def test_previous_answer_is_context_and_cannot_supply_a_new_quote(agent):
    agent.model.replies.extend(
        [
            {"action": "chat", "answer": "You mentioned a claim about a hidden baseline."},
            {"action": "read", "query": "baseline"},
            {"answer": "The authors used a hidden baseline.", "quotes": [{"id": 1, "text": "a claim about a hidden baseline"}]},
        ]
    )
    first = await agent.ask("first", "What did I say about a hidden baseline?")
    second = await agent.ask("first", "Does the paper mention it?")

    assert agent.model.requests[-1]["dialogue"][0]["assistant"] == first["answer"]
    assert second["quotes"] == []
    assert "insufficient evidence" in second["answer"]


async def test_research_follow_up_has_context_at_each_model_call(agent):
    agent.model.replies.extend(
        [
            {"action": "clarify", "question": "Do you mean sentence embeddings?"},
            {"action": "research", "query": "sentence embeddings"},
            {"ids": [1]},
            {"citations": [{"study": 1, "excerpt": 1}]},
            {"answer": "They used averaging.", "findings": [{"study": 1, "excerpt": 1, "finding": "They averaged representations."}]},
        ]
    )
    first = await agent.ask("study", "How do they encode sentences?")
    second = await agent.ask("study", "Yes, exactly.")

    for request in agent.model.requests[1:]:
        assert request["dialogue"][0]["assistant"] == first["answer"]

    assert second["studies"][0]["finding"] == "They averaged representations."
    history = planning_input("Which study?", None, [first, second])["dialogue"]
    assert "Embedding methods" in history[-1]["assistant"]
    assert "They averaged representations." in history[-1]["assistant"]


async def test_chat_trace_is_a_recorded_exchange_without_a_pdf(agent, tmp_path):
    trace_id = "1" * 32
    root = {"traceId": trace_id, "id": "root", "name": "research-atlas", "output": {"action": "chat", "answer": "Hello."}}
    path = tmp_path / "chat.json"
    path.write_text(json.dumps({"traces": [{"traceId": trace_id, "observations": [root]}]}))

    assert await replay_file(agent.library, path) == [{"traceId": trace_id, "action": "chat", "replayed": False}]
