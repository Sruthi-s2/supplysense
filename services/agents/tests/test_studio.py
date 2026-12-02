"""Workflows (scheduled agent runs), the approvals inbox and run history."""

from datetime import date, datetime

from tests.conftest import OTHER_TOKEN, TOKEN, ask, decide

OWNER = {"Authorization": f"Bearer {TOKEN}"}
COLLEAGUE = {"Authorization": f"Bearer {OTHER_TOKEN}"}  # AP and AR, not an owner


def enable(client, key="morning-collections", run_at="08:00", headers=OWNER):
    return client.put(f"/studio/workflows/{key}?company=ember", json={"enabled": True, "run_at": run_at},
                      headers=headers)


def script_reminders(model):
    model.delegate("collections", "Review overdue invoices and prepare due reminders")
    model.use("send_reminders")


def test_workflows_are_listed_with_this_companys_settings(client):
    body = client.get("/studio/workflows?company=ember", headers=OWNER).json()
    assert [w["key"] for w in body["workflows"]] == ["morning-collections", "matching-exceptions", "low-stock",
                                                     "new-orders"]
    assert body["workflows"][0]["enabled"] is False and body["workflows"][0]["can_change"] is True
    saved = enable(client, run_at="07:15").json()["workflows"][0]
    assert (saved["enabled"], saved["run_at"]) == (True, "07:15")


def test_only_owners_and_admins_manage_workflows(client):
    assert enable(client, headers=COLLEAGUE).status_code == 403
    assert client.post("/studio/workflows/low-stock/run?company=ember", headers=COLLEAGUE).status_code == 403
    assert enable(client, run_at="25:00").status_code == 422
    assert client.put("/studio/workflows/nope?company=ember", json={"enabled": True, "run_at": "08:00"},
                      headers=OWNER).status_code == 404


def test_a_workflow_reads_as_the_agent_and_waits_in_the_inbox(client, model, core):
    script_reminders(model)
    run = client.post("/studio/workflows/morning-collections/run?company=ember", headers=OWNER).json()
    assert run["status"] == "waiting" and run["approval"]["title"] == "Send payment reminders"
    workflow_calls = [r for r in core.requests if r.headers.get("x-agent-token")]
    assert workflow_calls and all("authorization" not in r.headers for r in workflow_calls)
    assert core.posts() == []
    assert "Scheduled workflow" in model.calls[0]["messages"][-1].content

    # A colleague (not the owner who pressed Run now) sees it in the inbox and approves it with their own token.
    inbox = client.get("/studio/runs?company=ember&status=waiting", headers=COLLEAGUE).json()
    assert [(r["kind"], r["title"], r["started_by"]) for r in inbox] == [("workflow", "Morning collections",
                                                                         "workflow")]
    model.say("Sent the due reminder to Corner Cafe.")
    model.say("Morning collections: 1 reminder sent to Corner Cafe.")
    done = decide(client, run["thread_id"], True, token=OTHER_TOKEN).json()
    assert done["status"] == "done"
    assert core.posts() == [("/collections/reminders/run", None, f"Bearer {OTHER_TOKEN}")]
    assert client.get("/studio/runs?company=ember&status=waiting", headers=COLLEAGUE).json() == []

    detail = client.get(f"/studio/runs/{run['thread_id']}?company=ember", headers=OWNER).json()
    assert detail["conversation"][0]["answer"] == "Morning collections: 1 reminder sent to Corner Cafe."
    assert [s["kind"] for s in detail["steps"]] == ["delegate", "approval", "action", "report", "answer"]
    assert detail["steps"][1]["detail"].startswith("Approved by u-2:")  # who approved is kept (audit)
    listed = client.get("/studio/workflows?company=ember", headers=OWNER).json()["workflows"][0]
    assert listed["last_run"]["status"] == "done"


def test_run_details_show_the_waiting_approval(client, model):
    model.delegate("sales", "Accept SO-00005")
    model.use("accept_sales_order", order_number="SO-00005")
    run = ask(client, "accept SO-00005").json()
    detail = client.get(f"/studio/runs/{run['thread_id']}?company=ember", headers=OWNER).json()
    assert detail["status"] == "waiting" and detail["approval"]["summary"].startswith("Accept SO-00005")
    assert detail["conversation"] == [{"question": "accept SO-00005", "answer": None}]


def test_conversations_stay_private_workflow_runs_are_shared(client, model):
    model.say("Hello.")
    mine = ask(client, "hi").json()
    assert [r["id"] for r in client.get("/studio/runs?company=ember", headers=OWNER).json()] == [mine["thread_id"]]
    assert client.get("/studio/runs?company=ember", headers=COLLEAGUE).json() == []
    assert client.get(f"/studio/runs/{mine['thread_id']}?company=ember", headers=COLLEAGUE).status_code == 404


def test_the_scheduler_runs_each_workflow_once_a_day_from_its_time(client, model):
    enable(client, run_at="08:00")
    tick = client.app.state.tick
    assert tick(datetime(2026, 12, 2, 7, 59)) == []
    script_reminders(model)
    assert tick(datetime(2026, 12, 2, 8, 1)) == ["ember/morning-collections"]
    assert tick(datetime(2026, 12, 2, 15, 0)) == []  # already ran today
    assert len(client.get("/studio/runs?company=ember&status=waiting", headers=OWNER).json()) == 1
    model.delegate("collections", "again")
    model.use("send_reminders")
    assert tick(datetime(2026, 12, 3, 9, 0)) == ["ember/morning-collections"]  # the next day


def test_a_failing_workflow_is_marked_failed(client, model):
    enable(client, run_at="08:00")
    model.fail = True
    assert client.app.state.tick(datetime(2026, 12, 2, 8, 0)) == ["ember/morning-collections"]
    runs = client.get("/studio/runs?company=ember", headers=OWNER).json()
    assert runs[0]["status"] == "failed"


def test_is_due_rules():
    from app.workflows import is_due

    now = datetime(2026, 12, 2, 8, 30)
    assert is_due("08:00", None, now) and is_due("08:30", date(2026, 12, 1), now)
    assert not is_due("08:31", None, now) and not is_due("08:00", date(2026, 12, 2), now)


def test_model_info_names_the_models_but_never_the_key(client):
    info = client.get("/model-info").json()
    assert info["local"]["model"] and info["cloud"]["provider"] in ("bedrock", "anthropic", "openai")
    assert set(info["cloud"]) == {"provider", "name", "model", "key_set"}
    assert "sk-" not in str(info)
