def test_app_and_all_routes_import():
    """Catches import-time errors (e.g. a field shadowing a module) that unit tests miss."""
    from pamoq.main import app

    paths = set(app.openapi()["paths"])
    assert {"/health", "/connections", "/workspace", "/datasets/{dataset_id}/ask"} <= paths
