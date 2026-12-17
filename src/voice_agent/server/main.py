import asyncio
import email.utils
import logging
from http import HTTPStatus

from websockets.asyncio.server import ServerConnection, serve
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

<<<<<<< HEAD
from voice_agent.config import load_settings, setup_logging
from voice_agent.shared import protocol
=======
from voice_agent.config import Settings, load_settings, setup_logging
from voice_agent.server.providers.gemini_live import GeminiLiveProvider
from voice_agent.server.session import AgentSession
from voice_agent.server.tools.basic import build_default_registry
>>>>>>> dff0dd9d2048b84096ad70f61b4affcefc1bb4b4

log = logging.getLogger(__name__)

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Maaya Voice Agent</title>
  <style>
    :root { color-scheme: dark; font-family: system-ui, -apple-system, sans-serif; }
    body { margin: 0; background: #0f1117; color: #e6edf3; display: grid; place-items: center; min-height: 100vh; }
    main { width: min(680px, 92vw); background: #161b22; border: 1px solid #30363d; border-radius: 12px; padding: 20px; box-sizing: border-box; }
    header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
    h1 { font-size: 1.1rem; margin: 0; }
    #status { font-size: 0.85rem; padding: 4px 10px; border-radius: 999px; background: #21262d; color: #8b949e; }
    #status.ready { background: #132e1d; color: #3fb950; }
    #status.error { background: #3b1719; color: #f85149; }
    #log { height: 320px; overflow-y: auto; background: #0d1117; border: 1px solid #30363d; border-radius: 8px; padding: 12px; margin-bottom: 12px; font-size: 0.95rem; line-height: 1.5; }
    .msg { margin: 6px 0; }
    .msg.user { color: #79c0ff; }
    .msg.agent { color: #e6edf3; }
    .msg.system { color: #8b949e; font-size: 0.85rem; }
    .msg.error { color: #f85149; }
    form { display: flex; gap: 8px; }
    input { flex: 1; background: #0d1117; color: #e6edf3; border: 1px solid #30363d; border-radius: 8px; padding: 10px 12px; font-size: 0.95rem; }
    button { background: #238636; color: #fff; border: 0; border-radius: 8px; padding: 10px 16px; font-weight: 600; cursor: pointer; }
    button.secondary { background: #21262d; color: #c9d1d9; }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
  </style>
</head>
<body>
  <main>
    <header>
      <h1>Maaya Voice Agent</h1>
      <span id="status">Connecting...</span>
    </header>
    <div id="log"></div>
    <form id="form">
      <input id="input" type="text" placeholder="Type a message..." autocomplete="off" disabled />
      <button id="send" type="submit" disabled>Send</button>
      <button id="toggle" type="button" class="secondary">Disconnect</button>
    </form>
  </main>
  <script>
    const statusEl = document.getElementById("status");
    const logEl = document.getElementById("log");
    const formEl = document.getElementById("form");
    const inputEl = document.getElementById("input");
    const sendEl = document.getElementById("send");
    const toggleEl = document.getElementById("toggle");

    let ws = null;

    function append(cls, text) {
      const div = document.createElement("div");
      div.className = "msg " + cls;
      div.textContent = text;
      logEl.appendChild(div);
      logEl.scrollTop = logEl.scrollHeight;
    }

    function setConnected(ready) {
      inputEl.disabled = !ready;
      sendEl.disabled = !ready;
      if (ready) inputEl.focus();
    }

    function connect() {
      const proto = location.protocol === "https:" ? "wss://" : "ws://";
      statusEl.textContent = "Connecting...";
      statusEl.className = "";
      ws = new WebSocket(proto + location.host);

      ws.addEventListener("open", () => {
        ws.send(JSON.stringify({ type: "start" }));
        toggleEl.textContent = "Disconnect";
      });

      ws.addEventListener("message", (event) => {
        if (typeof event.data !== "string") return;
        const msg = JSON.parse(event.data);
        if (msg.type === "ready") {
          statusEl.textContent = "Ready";
          statusEl.className = "ready";
          setConnected(true);
          append("system", "Connected to server.");
        } else if (msg.type === "transcript") {
          append(msg.role || "agent", (msg.role || "agent") + ": " + (msg.text || ""));
<<<<<<< HEAD
        } else if (msg.type === "error") {
=======
        } else if (msg.type === "tool_call") {
          append("system", "tool: " + msg.name + "(" + JSON.stringify(msg.args || {}) + ")");
        } else if (msg.type === "error") {
          statusEl.textContent = "Error";
          statusEl.className = "error";
>>>>>>> dff0dd9d2048b84096ad70f61b4affcefc1bb4b4
          append("error", "error: " + (msg.message || ""));
        }
      });

      ws.addEventListener("close", () => {
        statusEl.textContent = "Disconnected";
        statusEl.className = "";
        setConnected(false);
        toggleEl.textContent = "Reconnect";
        append("system", "Disconnected.");
      });

      ws.addEventListener("error", () => {
        statusEl.textContent = "Error";
        statusEl.className = "error";
      });
    }

    formEl.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = inputEl.value.trim();
      if (!text || !ws || ws.readyState !== WebSocket.OPEN) return;
      append("user", "you: " + text);
      ws.send(JSON.stringify({ type: "text", text }));
      inputEl.value = "";
    });

    toggleEl.addEventListener("click", () => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "stop" }));
        ws.close();
      } else {
        connect();
      }
    });

    connect();
  </script>
</body>
</html>
"""


def process_request(connection: ServerConnection, request: Request) -> Response | None:
    """Serve the browser UI for plain HTTP requests; allow WebSocket upgrades through."""
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return None
    path = request.path.split("?", 1)[0]
    if path == "/":
        body = INDEX_HTML.encode("utf-8")
        headers = Headers(
            [
                ("Date", email.utils.formatdate(usegmt=True)),
                ("Connection", "close"),
                ("Content-Length", str(len(body))),
                ("Content-Type", "text/html; charset=utf-8"),
            ]
        )
        return Response(HTTPStatus.OK.value, HTTPStatus.OK.phrase, headers, body)
    if path == "/favicon.ico":
        return Response(
            HTTPStatus.NO_CONTENT.value,
            HTTPStatus.NO_CONTENT.phrase,
            Headers([("Connection", "close")]),
            b"",
        )
    return connection.respond(HTTPStatus.NOT_FOUND, "Not found\n")


<<<<<<< HEAD
async def handle(websocket: ServerConnection) -> None:
    """Runs once per connected client."""
    log.info("client connected")
    try:
        async for message in websocket:
            if isinstance(message, bytes):
                continue  # audio is handled from step 4
            try:
                msg = protocol.decode(message)
            except protocol.ProtocolError as exc:
                await websocket.send(protocol.encode(protocol.ERROR, message=str(exc)))
                continue

            if msg["type"] == protocol.START:
                await websocket.send(protocol.encode(protocol.READY))
            elif msg["type"] == protocol.TEXT:
                text = msg.get("text", "")
                await websocket.send(
                    protocol.encode(protocol.TRANSCRIPT, role="agent", text=f"echo: {text}")
                )
            elif msg["type"] == protocol.STOP:
                break
=======
async def handle(websocket: ServerConnection, settings: Settings) -> None:
    """Runs once per connected client."""
    log.info("client connected")
    tools = build_default_registry()
    provider = GeminiLiveProvider(settings=settings, tools=tools)
    session = AgentSession(websocket=websocket, provider=provider, tools=tools)
    try:
        await session.run()
>>>>>>> dff0dd9d2048b84096ad70f61b4affcefc1bb4b4
    finally:
        log.info("client disconnected")


async def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    async with serve(
<<<<<<< HEAD
        handle, settings.host, settings.port, process_request=process_request
=======
        lambda ws: handle(ws, settings),
        settings.host,
        settings.port,
        process_request=process_request,
>>>>>>> dff0dd9d2048b84096ad70f61b4affcefc1bb4b4
    ) as server:
        log.info(
            "listening on http://%s:%d (ws://%s:%d)",
            settings.host,
            settings.port,
            settings.host,
            settings.port,
        )
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass