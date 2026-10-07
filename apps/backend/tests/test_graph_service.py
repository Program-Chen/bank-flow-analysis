from app.services.graph_service import GraphService
from app.api.graph import get_project_graph
import inspect


def test_graph_service_edge_shape():
    edge = GraphService()._edge(
        source="a",
        target="b",
        edge_type="expense",
        amount=100,
        transaction_count=2,
        first_date="2024-01-01",
        last_date="2024-01-02",
        transaction_ids=["t1", "t2", None],
    )

    assert edge["source"] == "a"
    assert edge["target"] == "b"
    assert edge["amount"] == "100.00"
    assert edge["transaction_ids"] == ["t1", "t2"]
    assert edge["public_fund_tags"] == []
    assert edge["detail_truncated"] is False


def test_graph_importance_prioritizes_public_funds_without_marking_illegality():
    service = GraphService()
    ordinary = service._importance(100000, 5, False)
    public = service._importance(100000, 5, True)
    assert public > ordinary
    assert public <= 100


def test_graph_api_exposes_noise_controls_and_safe_defaults():
    signature = inspect.signature(get_project_graph)
    assert signature.parameters["min_amount"].default.default == 10000
    assert signature.parameters["min_count"].default.default == 3
    assert signature.parameters["max_edges"].default.default == 120
    for field in ("scope_type", "scope_id", "include_unknown", "include_platform", "include_internal", "max_edges"):
        assert field in signature.parameters


def test_empty_graph_keeps_scope_and_explanation():
    result = GraphService()._empty_graph("张某的全部账户")
    assert result["nodes"] == []
    assert result["summary"]["scope_label"] == "张某的全部账户"


def test_person_graph_merges_bidirectional_rows_and_deduplicates_transactions():
    service = GraphService()
    focus = "person:p1"
    peer = "counterparty:name:测试人员002"
    base = {
        "first_date": "2024-01-01", "last_date": "2024-01-03",
        "public_fund_tags": set(), "counterparty_accounts": {"a1"}, "source_accounts": {"s1"},
        "source_node": {"id": focus}, "target_node": {"id": peer},
    }
    groups = {
        (peer, focus, "income"): {**base, "source": peer, "target": focus, "edge_type": "income", "amount": 300, "transaction_count": 3, "transaction_ids": ["t1", "t2", "t3"]},
        (focus, peer, "expense"): {**base, "source": focus, "target": peer, "edge_type": "expense", "amount": 100, "transaction_count": 2, "transaction_ids": ["t3", "t4"]},
    }

    merged = next(iter(service._merge_scope_relationships(groups, focus).values()))

    assert merged["edge_type"] == "both"
    assert merged["transaction_count"] == 4
    assert merged["income_count"] == 3
    assert merged["expense_count"] == 2
    assert merged["transaction_ids"] == ["t1", "t2", "t3", "t4"]
