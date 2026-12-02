"""The supervisor, the specialists, approvals and conversations, end to end through /runs."""

from langchain_core.messages import AIMessage, ToolMessage

from tests.conftest import OTHER_TOKEN, ask, decide


def test_how_questions_are_answered_from_the_help_pages(client, model):
    model.use("search_help", query="price tolerance")
    model.say("A price up to 2% above the PO price is accepted.")
    body = ask(client, "How much over the PO price is accepted?").json()
    assert body["status"] == "done" and body["answer"].startswith("A price up to 2%")
    assert body["sources"][0]["source"] == "matching.md"
    assert [s["kind"] for s in body["steps"]] == ["tool", "answer"]
    assert body["model"] == "Local model (Qwen)"


def test_supervisor_delegates_and_the_specialist_works_privately(client, model, core):
    model.delegate("collections", "List overdue invoices")
    model.use("get_receivables", only_overdue=True)
    model.say("Corner Cafe owes EUR 200.00, 9 days overdue, high late risk.")
    model.say("Corner Cafe is overdue: EUR 200.00, 9 days.")
    body = ask(client, "Who is overdue?").json()
    assert body["answer"] == "Corner Cafe is overdue: EUR 200.00, 9 days."
    assert [(s["agent"], s["kind"]) for s in body["steps"]] == [
        ("supervisor", "delegate"), ("collections", "tool"), ("collections", "report"), ("supervisor", "answer")]
    supervisor_tools, specialist_tools = model.calls[0]["tools"], model.calls[1]["tools"]
    assert supervisor_tools == ["search_help", "delegate"]
    assert "get_receivables" in specialist_tools and "approve_supplier_invoice" not in specialist_tools
    final = model.calls[-1]["messages"]
    assert any(isinstance(m, ToolMessage) and "Corner Cafe owes" in m.content for m in final)  # the report
    assert not any(isinstance(m, AIMessage) and any(c["name"] == "get_receivables" for c in m.tool_calls)
                   for m in final)  # the specialist's own tool calls stay out of the supervisor's view
    assert all(r.headers["authorization"] == "Bearer person-token" for r in core.requests)
    assert core.posts() == []


def test_an_action_waits_for_approval_then_runs_with_the_approvers_token(client, model, core):
    model.delegate("payables", "Approve SI-00001")
    model.use("approve_supplier_invoice", invoice_number="SI-00001")
    first = ask(client, "Approve Bean Brothers' invoice").json()
    assert first["status"] == "waiting" and first["answer"] is None
    assert first["approval"]["title"] == "Approve for payment"
    assert "pay EUR 400.00" in first["approval"]["summary"] and first["approval"]["agent"] == "Payables agent"
    assert core.posts() == []  # nothing happened yet

    model.say("Approved SI-00001; EUR 400.00 will be paid.")
    model.say("Done: SI-00001 is approved for EUR 400.00.")
    second = decide(client, first["thread_id"], approved=True).json()
    assert second["status"] == "done" and second["answer"].startswith("Done: SI-00001")
    assert core.posts() == [("/supplier-invoices/si-1/approve", None, "Bearer person-token")]
    kinds = [s["kind"] for s in second["steps"]]
    assert kinds == ["approval", "action", "report", "answer"]
    tool_result = model.calls[-2]["messages"][-1]
    assert '"done": true' in tool_result.content


def test_a_declined_action_changes_nothing(client, model, core):
    model.delegate("collections", "Send due reminders")
    model.use("send_reminders")
    first = ask(client, "Send the reminders").json()
    assert first["approval"]["summary"].startswith("Email 1 due reminder(s) to Corner Cafe")
    model.say("The person declined; no reminders were sent.")
    model.say("OK, no reminders were sent.")
    second = decide(client, first["thread_id"], approved=False).json()
    assert second["answer"] == "OK, no reminders were sent."
    assert core.posts() == []
    assert "declined" in model.calls[-2]["messages"][-1].content


def test_specialists_cannot_use_other_agents_tools(client, model, core):
    model.delegate("collections", "Approve SI-00001")
    model.use("approve_supplier_invoice", invoice_number="SI-00001")
    model.say("I cannot approve supplier invoices.")
    model.say("The Collections agent cannot approve supplier invoices.")
    body = ask(client, "approve it").json()
    assert body["status"] == "done" and core.posts() == []
    assert "not one of your tools" in model.calls[2]["messages"][-1].content


def test_invalid_actions_are_explained_without_asking_anyone(client, model):
    model.delegate("payables", "Dispute SI-00002")
    model.use("raise_dispute", invoice_number="SI-00002", reason="price", claimed_amount=10, description="x")
    model.say("Not possible: Offline Co is not connected.")
    model.say("SI-00002 cannot be disputed in SupplySense.")
    body = ask(client, "dispute SI-00002").json()
    assert body["status"] == "done" and body["approval"] is None
    assert "connected suppliers" in model.calls[2]["messages"][-1].content


def test_conversations_continue_and_belong_to_one_person(client, model):
    model.say("Hello! I can help with orders, invoices and payments.")
    first = ask(client, "hi").json()
    model.say("You asked me to say hi.")
    second = ask(client, "what did I just say?", thread_id=first["thread_id"]).json()
    assert second["thread_id"] == first["thread_id"]
    assert [m.content for m in model.calls[-1]["messages"] if m.type == "human"] == ["hi", "what did I just say?"]
    assert ask(client, "hi", thread_id=first["thread_id"], token=OTHER_TOKEN).status_code == 404


def test_one_waiting_action_at_a_time(client, model):
    model.delegate("sales", "Accept SO-00005")
    model.use("accept_sales_order", order_number="SO-00005")
    first = ask(client, "accept SO-00005").json()
    assert first["approval"]["summary"] == "Accept SO-00005 from Hotel Nord: EUR 250.00."
    assert ask(client, "something else", thread_id=first["thread_id"]).status_code == 409
    assert decide(client, first["thread_id"], True, token=OTHER_TOKEN).status_code == 404


def test_cloud_model_falls_back_to_the_local_one(client, model, cloud, core):
    core.ai["use_cloud"] = True
    cloud.fail = True
    model.say("Answered locally.")
    body = ask(client, "hi").json()
    assert body["answer"] == "Answered locally." and body["model"] == "Local model (Qwen)"


def test_cloud_model_when_switched_on(client, model, cloud, core):
    core.ai["use_cloud"] = True
    cloud.say("From the cloud.")
    body = ask(client, "hi").json()
    assert body["model"] == "Amazon Bedrock" and model.calls == []


def test_model_down_is_a_clear_error(client, model):
    model.fail = True
    response = ask(client, "hi")
    assert response.status_code == 503 and "Ollama" in response.json()["detail"]


def test_not_signed_in_or_wrong_company(client, model):
    assert ask(client, "hi", token="nobody").status_code == 401
    assert ask(client, "hi", company="other").status_code == 404
    assert model.calls == []


def test_metrics_count_runs_and_steps(client, model):
    model.say("Hello.")
    ask(client, "hi")
    text = client.get("/metrics").text
    assert 'agent_runs_total{kind="chat",model="Local model (Qwen)",status="done"}' in text
    assert 'agent_steps_total{agent="supervisor",kind="answer"}' in text
    assert 'http_requests_total{method="POST",route="/runs",service="agents",status="200"}' in text


def test_talking_to_one_agent_directly_skips_the_supervisor(client, model, core):
    model.use("get_receivables", only_overdue=True)
    model.say("Corner Cafe owes EUR 200.00, 9 days overdue.")
    body = client.post("/runs", json={"company": "ember", "message": "Who is overdue?", "agent": "collections"},
                       headers={"Authorization": "Bearer person-token"}).json()
    assert body["answer"] == "Corner Cafe owes EUR 200.00, 9 days overdue."
    assert [(s["agent"], s["kind"]) for s in body["steps"]] == [
        ("collections", "delegate"), ("collections", "tool"), ("collections", "report")]
    assert len(model.calls) == 2 and "get_receivables" in model.calls[0]["tools"]  # no supervisor model call
    # A follow-up in the same conversation still goes to the same agent with the history kept.
    model.say("Still Corner Cafe.")
    again = client.post("/runs", json={"company": "ember", "message": "And now?", "agent": "collections",
                                       "thread_id": body["thread_id"]},
                        headers={"Authorization": "Bearer person-token"}).json()
    assert again["answer"] == "Still Corner Cafe."
    assert client.post("/runs", json={"company": "ember", "message": "x", "agent": "nobody"},
                       headers={"Authorization": "Bearer person-token"}).status_code == 422


def test_direct_agent_actions_still_wait_for_approval(client, model, core):
    model.use("send_reminders")
    first = client.post("/runs", json={"company": "ember", "message": "Send the reminders", "agent": "collections"},
                        headers={"Authorization": "Bearer person-token"}).json()
    assert first["status"] == "waiting" and core.posts() == []
    model.say("Sent 1 reminder.")
    done = decide(client, first["thread_id"], True).json()
    assert done["answer"] == "Sent 1 reminder." and core.posts()[0][0] == "/collections/reminders/run"
