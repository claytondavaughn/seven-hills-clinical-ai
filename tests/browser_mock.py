"""Serve the real static app and run the Lambda handler against offline test doubles."""
from http.server import HTTPServer, SimpleHTTPRequestHandler
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
from test_patient_intelligence import FakeTable, event, output, lf, ps

STORE = FakeTable()

def offline_ai(data):
    questions = lf.required(data)
    if questions:
        return dict(status='needs_information', documentation_flags=['Prototype documentation fields must be addressed.'],
                    recommended_assessments=[], follow_up_questions=questions, narrative='', interventions=[])
    return output(data)

class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args): pass

    def do_GET(self):
        if self.path == '/health':
            self.send_response(200); self.end_headers(); return
        super().do_GET()

    def do_POST(self):
        global STORE
        if self.path == '/mock-reset':
            STORE = FakeTable()
            self.send_response(200); self.end_headers(); return
        if self.path != '/mock-review':
            self.send_error(404); return
        raw = self.rfile.read(int(self.headers['Content-Length']))
        data = json.loads(raw)
        with patch.object(lf,'Store',side_effect=lambda sub: ps.Store(sub,STORE,STORE)), patch.object(lf,'call_ai',offline_ai):
            result=lf.lambda_handler(event(data),None)
        self.send_response(result['statusCode'])
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(result['body'].encode())

HTTPServer(('127.0.0.1',8765),Handler).serve_forever()
