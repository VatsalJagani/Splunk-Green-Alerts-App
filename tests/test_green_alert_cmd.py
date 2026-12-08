import json

import pytest


def statuses(rows):
    return [(r.get("host"), r["status"]) for r in rows]


def test_red_alerts_every_run_and_green_once(run):
    assert statuses(run([{"status": "red"}])) == [(None, "red")]
    assert statuses(run([{"status": "red"}])) == [(None, "red")]       # still broken: alert again
    assert statuses(run([{"status": "green"}])) == [(None, "green")]   # resolved: one green alert
    assert run([{"status": "green"}]) == []                            # still fine: quiet


def test_first_green_is_quiet_on_later_runs(run):
    # Regression: a group first seen as GREEN was stored as RED, so its second GREEN run
    # raised a false "resolved" alert.
    assert run([{"status": "green"}]) == []
    assert run([{"status": "green"}]) == []
    assert statuses(run([{"status": "red"}])) == [(None, "red")]


def test_groups_are_tracked_separately(run):
    rows = [{"host": "a", "status": "red"}, {"host": "b", "status": "green"}]
    assert statuses(run(rows, groupbyfields="host")) == [("a", "red")]
    rows = [{"host": "a", "status": "green"}, {"host": "b", "status": "green"}]
    assert statuses(run(rows, groupbyfields="host")) == [("a", "green")]


def test_changing_groupby_resets_only_this_alerts_state(run, kvstore):
    run([{"host": "a", "status": "red"}], groupbyfields="host")
    run([{"status": "red"}], alertname="Other alert")
    assert len(kvstore.collections["green_alerts_data_collection"]) == 2

    # Changing the group-by fields must delete this alert's rows only, using a JSON
    # query in the URL (it used to send a Python dict in the request body).
    run([{"host": "a", "site": "x", "status": "green"}], groupbyfields="host,site")

    deletes = [c for c in kvstore.calls if c[0] == "DELETE"]
    assert len(deletes) == 1
    assert json.loads(deletes[0][3]["query"]) == {"alert_name": "Disk full"}
    remaining = kvstore.collections["green_alerts_data_collection"].values()
    assert {r["alert_name"] for r in remaining} == {"Disk full", "Other alert"}
    details = kvstore.collections["green_alerts_details_collection"]
    assert details["Disk full"]["groupby_field_names"] == "host,site"


def test_alert_name_with_slash_stays_in_its_collection(run, kvstore):
    name = "../../../../services/server/info"
    assert statuses(run([{"status": "red"}], alertname=name)) == [(None, "red")]
    assert name in kvstore.collections["green_alerts_details_collection"]
    assert statuses(run([{"status": "red"}], alertname=name)) == [(None, "red")]


def test_multivalue_groupby_and_missing_status(run):
    rows = [{"host": ["a", "b"], "status": "RED "}, {"host": "c"}]
    assert run(rows, groupbyfields="host") == [{"host": ["a", "b"], "status": "RED "}]


def test_alert_name_falls_back_to_saved_search_label(run, kvstore):
    run([{"status": "red"}], alertname=None, label="Saved alert")
    assert "Saved alert" in kvstore.collections["green_alerts_details_collection"]


def test_delete_without_query_is_refused(kvstore):
    import green_alert_cmd

    cmd = green_alert_cmd.GreenAlertCommand()
    cmd.session_key = "k"
    with pytest.raises(ValueError):
        cmd.delete_kvstore_lookup_by_query("green_alerts_data_collection", {})
