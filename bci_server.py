import os
import threading
import time
from flask import Flask, jsonify, request, send_from_directory

# Import core components
from bci_automation import session_tracker, BCICommandProcessor, WindowsAutomationController

# Determine workspace path (directory containing this script)
WORKSPACE_DIR = os.path.abspath(os.path.dirname(__file__))

# Global processor instance (initialized lazily)
_processor = None


def get_processor():
    global _processor
    if _processor is None:
        # Initialize a processor with default thresholds
        _processor = BCICommandProcessor(WORKSPACE_DIR)
    return _processor

# Flask app configuration
app = Flask(__name__, static_folder=os.path.join(WORKSPACE_DIR, "dashboard"), static_url_path="/static")

@app.route('/')
def index():
    # Serve the dashboard HTML file
    return send_from_directory(app.static_folder, "dashboard.html")

@app.route('/stats')
def stats():
    # Build a JSON payload with current session statistics
    stats_data = {
        "session_id": getattr(session_tracker, "session_id", None),
        "active_app": getattr(session_tracker, "current_app", "Notepad"),
        "duration": session_tracker.get_duration(),
        "total_received": getattr(session_tracker, "total_received", 0),
        "total_filtered_confidence": getattr(session_tracker, "total_filtered_confidence", 0),
        "total_filtered_cooldown": getattr(session_tracker, "total_filtered_cooldown", 0),
        "total_executed": getattr(session_tracker, "total_executed", 0),
        "total_failed": getattr(session_tracker, "total_failed", 0),
        "total_retries": getattr(session_tracker, "total_retries", 0),
        "avg_exec_time_ms": session_tracker.get_avg_execution_time() * 1000,
    }
    return jsonify(stats_data)

@app.route('/control', methods=['POST'])
def control():
    data = request.get_json(force=True)
    command = data.get("command")
    if not command:
        return jsonify({"error": "Missing 'command' field"}), 400

    # Prepare a command dict compatible with the existing processor
    cmd_dict = {
        "Command": command,
        "Confidence_Score": 1.0,
        "Timestamp": time.time(),
        "Is_Actionable": True,
    }

    proc = get_processor()
    result = proc.process_command(cmd_dict)
    return jsonify({"result": result})
@app.route('/run_batch', methods=['POST'])
def run_batch():
    """Execute a batch of commands from the all_bci_commands_128hz.json file."""
    import json, os
    json_path = os.path.join(os.path.dirname(__file__), "all_bci_commands_128hz.json")
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            commands = json.load(f)
    except Exception as e:
        return jsonify({"error": f"Failed to load commands: {e}"}), 500

    results = []
    proc = get_processor()
    for cmd in commands:
        if not cmd.get("Command"):
            continue
        result = proc.process_command({
            "Command": cmd["Command"],
            "Confidence_Score": cmd.get("Confidence_Score", 1.0),
            "Timestamp": cmd.get("Timestamp", time.time()),
            "Is_Actionable": cmd.get("Is_Actionable", True),
        })
        results.append({"command": cmd["Command"], "result": result})
    return jsonify({"batch_results": results})

def run_server(port=5000, open_browser=False):
    """Start the Flask development server in a background thread.
    If `open_browser` is True, the default web browser will be opened to the dashboard URL.
    """
    def start_app():
        app.run(host='127.0.0.1', port=port, threaded=True, debug=False, use_reloader=False)

    server_thread = threading.Thread(target=start_app, daemon=True)
    server_thread.start()

    if open_browser:
        time.sleep(1)  # Give the server a moment to start
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{port}/")
    
    return server_thread

if __name__ == "__main__":
    # When executed directly, start the server and open the dashboard in the default browser.
    server = run_server(open_browser=True)
    server.join()
