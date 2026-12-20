from pathlib import Path

from fastapi.testclient import TestClient

from chicago_euchre_server.app import create_app


def test_without_a_built_page_the_root_says_the_server_is_running(tmp_path: Path) -> None:
    with TestClient(create_app(static=tmp_path / "missing")) as client:
        response = client.get("/")
    assert response.status_code == 200 and "server is running" in response.text


def test_a_built_page_is_served_and_the_socket_and_health_check_still_win(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>the page</h1>")
    with TestClient(create_app(static=tmp_path)) as client:
        assert "the page" in client.get("/").text
        assert client.get("/healthz").json()["status"] == "ok"
        with client.websocket_connect("/ws") as ws:
            ws.send_text("{}")
