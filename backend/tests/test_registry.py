"""Agent registry: skills extend the system prompt; tool overrides change prompts, not schema."""
import pytest

from gsa.agent import registry


class FakeDB:
    def __init__(self):
        self.t = {k: [] for k in ("gs_agent_config", "gs_skills", "gs_tool_config", "gs_config_history")}

    def select(self, table, select=None, order=None, limit=None, **eq):
        return [r for r in self.t[table] if all(r.get(k) == v for k, v in eq.items())]

    def insert(self, table, rows):
        out = []
        for r in rows:
            r = {"id": f"id{len(self.t[table]) + 1}", **r}
            self.t[table].append(r)
            out.append(r)
        return out

    def update(self, table, patch, **eq):
        rows = self.select(table, **eq)
        for r in rows:
            r.update(patch)
        return rows

    def delete(self, table, **eq):
        self.t[table] = [r for r in self.t[table] if not all(r.get(k) == v for k, v in eq.items())]


@pytest.fixture(autouse=True)
def fake_db(monkeypatch):
    db = FakeDB()
    monkeypatch.setattr(registry, "_db", db)
    registry._cache.clear()
    yield db
    registry._cache.clear()


def test_attached_enabled_skills_are_appended():
    assert registry.list_skills() == []        # warm the cache first, as the console does
    on = registry.save_skill(None, "Tone guide", "Write in US English.", True, "n@x")
    off = registry.save_skill(None, "Old rule", "Ignore me.", False, "n@x")
    registry.save("email_composer", None, None, [on["id"], off["id"]], "n@x")
    prompt = registry.effective("email_composer")["system_prompt"]
    assert prompt.startswith("You are a hotel group-sales coordinator")
    assert prompt.endswith("# Skill: Tone guide\nWrite in US English.")
    assert "Ignore me." not in prompt


def test_unknown_skill_is_rejected():
    with pytest.raises(ValueError):
        registry.save("email_composer", None, None, ["nope"], "n@x")


def test_deleting_a_skill_detaches_it():
    sk = registry.save_skill(None, "Tone", "US English.", True, "n@x")
    registry.save("planner", None, None, [sk["id"]], "n@x")
    registry.delete_skill(sk["id"], "n@x")
    assert "Skill:" not in registry.effective("planner")["system_prompt"]


def test_tool_override_changes_prompts_not_schema():
    registry.save_tool("record_facts", "Only stated facts.",
                       {"guests": "Head count.", "not_a_field": "x"}, "n@x")
    t = registry.tool("record_facts")
    assert t["description"] == "Only stated facts."
    assert t["input_schema"]["properties"]["guests"] == {"type": "integer", "description": "Head count."}
    assert "not_a_field" not in t["input_schema"]["properties"]
    registry.reset_tool("record_facts", "n@x")
    assert registry.tool("record_facts")["description"].startswith("Record ONLY facts")


def test_changes_are_logged():
    registry.save("planner", "New prompt", None, [], "n@x")
    h = registry.history("agent", "planner")
    assert h[0]["by"] == "n@x" and h[0]["after"]["system_prompt"] == "New prompt"
