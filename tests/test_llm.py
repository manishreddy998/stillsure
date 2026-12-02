import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from stillsure.agent import MemoryAgent
from stillsure.llm import OpenAIReader, build_prompt


class FakeModel(BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeModel.seen.append(body)
        prompt = body["messages"][-1]["content"]
        answer = "Your best score is 132 points." if "132 points" in prompt else "I do not know."
        out = json.dumps({"choices": [{"message": {"content": answer}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


def test_prompt_lists_notes():
    p = build_prompt("What is my score?", ["a", "b"])
    assert "Note 1. a" in p and "Note 2. b" in p and p.endswith("Question. What is my score?")


def test_reader_calls_endpoint_once_and_caches(tmp_path):
    server = HTTPServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    try:
        reader = OpenAIReader("tiny", url, cache_dir=str(tmp_path))
        agent = MemoryAgent(reader=reader)
        agent.write(1, "I just got my highest score in Ticket to Ride, 132 points!")
        first = agent.answer("What is my highest score in Ticket to Ride?")[0]
        second = agent.answer("What is my highest score in Ticket to Ride?")[0]
        assert first == second == "Your best score is 132 points."
        assert reader.calls == 1
        assert FakeModel.seen[0]["temperature"] == 0
    finally:
        server.shutdown()
