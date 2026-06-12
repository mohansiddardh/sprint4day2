import os
import sys
import time
import json
import uuid
import logging
import threading
import queue
import subprocess
import ctypes
from ctypes import wintypes

# ==============================================================================
# WINDOWS TYPE DEFINITIONS & CONSTANTS FOR USER32 INTERACTION
# ==============================================================================
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Virtual key codes
VK_BACK = 0x08
VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_S = 0x53
VK_V = 0x56
VK_F4 = 0x73

KEYEVENTF_KEYUP = 0x0002
GMEM_MOVEABLE = 0x0002
CF_UNICODETEXT = 13

# Setup ctypes argument and return types
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL

WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
user32.EnumWindows.argtypes = [WNDENUMPROC, ctypes.c_void_p]
user32.EnumWindows.restype = wintypes.BOOL

# ==============================================================================
# LOGGING ENHANCEMENT
# ==============================================================================
class BCILogFormatter(logging.Formatter):
    """Custom formatter to format log lines with module prefix and color codes."""
    COLOR_MAP = {
        'DEBUG': '\033[36m',     # Cyan
        'INFO': '\033[32m',      # Green
        'WARNING': '\033[33m',   # Yellow
        'ERROR': '\033[31m',     # Red
        'CRITICAL': '\033[41m\033[37m' # White on Red
    }
    RESET = '\033[0m'

    def format(self, record):
        # Determine the module prefix from extra context or the logger name
        module_prefix = getattr(record, 'module_prefix', 'BCI_CORE')
        record.module_prefix_str = f"[{module_prefix}]"
        
        # Format the message
        log_fmt = "[%(asctime)s] [%(levelname)-8s] %(module_prefix_str)-20s %(message)s"
        formatter = logging.Formatter(log_fmt, datefmt='%Y-%m-%d %H:%M:%S')
        formatted = formatter.format(record)
        
        # Apply color for console if it is a TTY/supported
        if sys.stdout.isatty() and record.levelname in self.COLOR_MAP:
            return f"{self.COLOR_MAP[record.levelname]}{formatted}{self.RESET}"
        return formatted

def setup_logger():
    logger = logging.getLogger("BCIAutomation")
    logger.setLevel(logging.DEBUG)
    
    # Avoid duplicate handlers
    if logger.handlers:
        return logger

    # Log to file
    file_handler = logging.FileHandler("bci_automation.log", mode="w", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    # Simple formatter for file
    file_fmt = logging.Formatter("[%(asctime)s] [%(levelname)-8s] [%(module_prefix_str)-20s] %(message)s", datefmt='%Y-%m-%d %H:%M:%S')
    
    # We subclass Formatter slightly for file to match format
    class FileFormatter(logging.Formatter):
        def format(self, record):
            record.module_prefix_str = getattr(record, 'module_prefix', 'BCI_CORE')
            return super().format(record)
    
    file_handler.setFormatter(FileFormatter("[%(asctime)s] [%(levelname)-8s] [%(module_prefix_str)-20s] %(message)s", datefmt='%Y-%m-%d %H:%M:%S'))
    logger.addHandler(file_handler)

    # Log to console
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(BCILogFormatter())
    logger.addHandler(console_handler)

    return logger

logger = setup_logger()

# GUI Callbacks configuration for real-time visualization integration
GUI_CALLBACKS = {
    "on_log": None,       # fn(level_name, module, msg)
    "on_stats": None,     # fn(stats_dict)
    "on_app_change": None  # fn(new_app_name)
}

def log_msg(level, module, msg):
    logger.log(level, msg, extra={'module_prefix': module})
    if GUI_CALLBACKS["on_log"]:
        try:
            level_name = logging.getLevelName(level)
            GUI_CALLBACKS["on_log"](level_name, module, msg)
        except Exception:
            pass

# ==============================================================================
# SESSION TRACKING MODULE
# ==============================================================================
class BCISessionTracker:
    def __init__(self):
        self.session_id = str(uuid.uuid4())[:8]
        self.start_time = None
        self.end_time = None
        self.total_received = 0
        self.total_filtered_confidence = 0
        self.total_filtered_cooldown = 0
        self.total_executed = 0
        self.total_failed = 0
        self.total_retries = 0
        self.execution_times = []
        self._lock = threading.Lock()

    def start_session(self):
        self.start_time = time.time()
        log_msg(logging.INFO, "SESSION", f"Started BCI Automation Session {self.session_id}")

    def end_session(self):
        self.end_time = time.time()
        log_msg(logging.INFO, "SESSION", f"Ended BCI Automation Session {self.session_id}")

    def get_duration(self):
        if not self.start_time:
            return 0.0
        end = self.end_time if self.end_time else time.time()
        return end - self.start_time

    def record_received(self):
        with self._lock:
            self.total_received += 1

    def record_filtered_confidence(self):
        with self._lock:
            self.total_filtered_confidence += 1

    def record_filtered_cooldown(self):
        with self._lock:
            self.total_filtered_cooldown += 1

    def record_executed(self, duration):
        with self._lock:
            self.total_executed += 1
            self.execution_times.append(duration)

    def record_failed(self):
        with self._lock:
            self.total_failed += 1

    def record_retry(self):
        with self._lock:
            self.total_retries += 1

    def get_avg_execution_time(self):
        with self._lock:
            if not self.execution_times:
                return 0.0
            return sum(self.execution_times) / len(self.execution_times)

    def print_dashboard(self, current_app="Notepad"):
        duration = self.get_duration()
        avg_exec = self.get_avg_execution_time()
        
        dashboard = (
            "\n"
            "===========================================================\n"
            "               BCI LIVE COMMAND STATS COUNTER              \n"
            "===========================================================\n"
            f" Session ID          : {self.session_id}\n"
            f" Active Application  : {current_app}\n"
            f" Elapsed Duration    : {duration:.2f} s\n"
            "-----------------------------------------------------------\n"
            f" Commands Loaded     : {self.total_received}\n"
            f" Filtered (Conf)     : {self.total_filtered_confidence}  (Threshold < 0.85)\n"
            f" Filtered (Cooldown) : {self.total_filtered_cooldown}  (Interval < 1.5s)\n"
            f" Successfully Exec   : {self.total_executed}\n"
            f" Execution Failures  : {self.total_failed}\n"
            f" Execution Retries   : {self.total_retries}\n"
            f" Avg Execution Time  : {avg_exec*1000:.2f} ms\n"
            "===========================================================\n"
        )
        sys.stdout.write(dashboard)
        sys.stdout.flush()

        if GUI_CALLBACKS["on_stats"]:
            try:
                stats = {
                    "session_id": self.session_id,
                    "current_app": current_app,
                    "duration": duration,
                    "total_received": self.total_received,
                    "total_filtered_confidence": self.total_filtered_confidence,
                    "total_filtered_cooldown": self.total_filtered_cooldown,
                    "total_executed": self.total_executed,
                    "total_failed": self.total_failed,
                    "total_retries": self.total_retries,
                    "avg_exec_time": avg_exec
                }
                GUI_CALLBACKS["on_stats"](stats)
            except Exception:
                pass

session_tracker = BCISessionTracker()

# ==============================================================================
# CONFIDENCE FILTER & COOLDOWN MANAGEMENT SYSTEM
# ==============================================================================
class ConfidenceFilter:
    def __init__(self, threshold=0.85):
        self.threshold = threshold

    def passes(self, confidence_score):
        passes_filter = confidence_score >= self.threshold
        if not passes_filter:
            log_msg(logging.DEBUG, "CONFIDENCE_FILTER", f"Command rejected: Confidence {confidence_score:.3f} < {self.threshold}")
        return passes_filter

class CooldownManager:
    def __init__(self, cooldown_duration=1.5):
        self.cooldown_duration = cooldown_duration
        self.last_execution_time = 0.0
        self._lock = threading.Lock()

    def is_cooldown_active(self):
        with self._lock:
            current_time = time.time()
            elapsed = current_time - self.last_execution_time
            if elapsed < self.cooldown_duration:
                log_msg(logging.DEBUG, "COOLDOWN", f"Cooldown active: {elapsed:.2f}s elapsed of required {self.cooldown_duration}s")
                return True
            return False

    def update_last_execution(self):
        with self._lock:
            self.last_execution_time = time.time()
            log_msg(logging.DEBUG, "COOLDOWN", "Cooldown timer updated to current execution timestamp")

# ==============================================================================
# EXECUTION LOCK MECHANISM
# ==============================================================================
class ExecutionLock:
    def __init__(self):
        self._lock = threading.Lock()

    def acquire(self, command_name, timeout=5.0):
        log_msg(logging.DEBUG, "LOCK_MECHANISM", f"Attempting to acquire execution lock for command '{command_name}'")
        acquired = self._lock.acquire(timeout=timeout)
        if acquired:
            log_msg(logging.DEBUG, "LOCK_MECHANISM", f"Lock successfully ACQUIRED for '{command_name}'")
        else:
            log_msg(logging.WARNING, "LOCK_MECHANISM", f"Lock ACQUISITION TIMEOUT for '{command_name}' (Execution busy!)")
        return acquired

    def release(self, command_name):
        log_msg(logging.DEBUG, "LOCK_MECHANISM", f"Releasing execution lock from command '{command_name}'")
        try:
            self._lock.release()
            log_msg(logging.DEBUG, "LOCK_MECHANISM", f"Lock successfully RELEASED from '{command_name}'")
        except RuntimeError:
            log_msg(logging.ERROR, "LOCK_MECHANISM", f"Failed to release lock from '{command_name}': Lock was not acquired by this thread")

# ==============================================================================
# WINDOWS AUTOMATION CONTROLLER (USING CTYPES)
# ==============================================================================
class WindowsAutomationController:
    def __init__(self, workspace_path):
        self.workspace_path = os.path.abspath(workspace_path)
        self.active_app = "Notepad"
        self.notepad_file_path = os.path.join(self.workspace_path, "bci_output.txt")
        # Ensure file exists at start
        if not os.path.exists(self.notepad_file_path):
            with open(self.notepad_file_path, "w", encoding="utf-8") as f:
                f.write("=== BCI AUTOMATION OUTPUT FILE ===\n")

    def toggle_context(self):
        old_app = self.active_app
        if self.active_app == "Notepad":
            self.active_app = "File Explorer"
        else:
            self.active_app = "Notepad"
        log_msg(logging.INFO, "AUTOMATION", f"Target App Switched: {old_app} -> {self.active_app}")
        
        if GUI_CALLBACKS["on_app_change"]:
            try:
                GUI_CALLBACKS["on_app_change"](self.active_app)
            except Exception:
                pass
                
        return f"Switched target context to {self.active_app}"

    def set_clipboard_text(self, text):
        """Standard Windows clipboard writer using ctypes."""
        if not user32.OpenClipboard(None):
            return False
        try:
            user32.EmptyClipboard()
            encoded = (text + '\0').encode('utf-16le')
            h_global = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
            ptr = kernel32.GlobalLock(h_global)
            ctypes.memmove(ptr, encoded, len(encoded))
            kernel32.GlobalUnlock(h_global)
            user32.SetClipboardData(CF_UNICODETEXT, h_global)
        finally:
            user32.CloseClipboard()
        return True

    def get_visible_windows(self, class_name=None, title_contains=None):
        """Finds handles of visible windows matching class name and/or title contains."""
        hwnds = []
        def callback(hwnd, extra):
            if not user32.IsWindowVisible(hwnd):
                return True
            
            buf_class = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, buf_class, 256)
            c_name = buf_class.value
            
            buf_title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf_title, 256)
            t_name = buf_title.value
            
            match = True
            if class_name and class_name.lower() not in c_name.lower():
                match = False
            if title_contains and title_contains.lower() not in t_name.lower():
                match = False
                
            if match:
                hwnds.append(hwnd)
            return True
        
        user32.EnumWindows(WNDENUMPROC(callback), 0)
        return hwnds

    def focus_window(self, hwnd):
        """Restores and sets a window to the foreground."""
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        else:
            user32.ShowWindow(hwnd, 5)  # SW_SHOW
        
        # Alt-key trick to ensure SetForegroundWindow succeeds
        user32.keybd_event(0x12, 0, 0, 0) # Alt down
        time.sleep(0.01)
        user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0) # Alt up
        
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.1)

    def simulate_key(self, vk_code):
        user32.keybd_event(vk_code, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)

    def simulate_shortcut(self, mod_vk, key_vk):
        user32.keybd_event(mod_vk, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(key_vk, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(key_vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)
        user32.keybd_event(mod_vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)

    def force_delete_path(self, path):
        """Robust force delete of folders and files, clearing read-only flags and handling sync locks."""
        import stat
        import shutil
        
        def remove_readonly(func, p, excinfo):
            try:
                os.chmod(p, stat.S_IWRITE)
                func(p)
            except Exception:
                pass

        if os.path.exists(path):
            if os.path.isdir(path):
                try:
                    shutil.rmtree(path)
                except Exception:
                    # Retry once with readonly remover after a brief sleep for Windows handles
                    time.sleep(0.1)
                    try:
                        shutil.rmtree(path, onerror=remove_readonly)
                    except Exception:
                        # Fallback to kernel-level command prompt override if OneDrive/sync blocks it
                        try:
                            subprocess.run(["cmd.exe", "/c", "rd", "/s", "/q", path], capture_output=True, check=True)
                        except Exception as e:
                            raise OSError(f"Could not force-delete directory {path}: {e}")
            else:
                try:
                    os.chmod(path, stat.S_IWRITE)
                    os.remove(path)
                except Exception:
                    time.sleep(0.1)
                    try:
                        os.remove(path)
                    except Exception:
                        try:
                            subprocess.run(["cmd.exe", "/c", "del", "/f", "/q", path], capture_output=True, check=True)
                        except Exception as ex:
                            raise OSError(f"Could not force-delete file {path}: {ex}")

    # --------------------------------------------------------------------------
    # NOTEPAD AUTOMATION
    # --------------------------------------------------------------------------
    def find_notepad(self):
        hwnds = self.get_visible_windows(class_name="Notepad")
        # Check if the title matches our specific file
        for hwnd in hwnds:
            buf_title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf_title, 256)
            title = buf_title.value
            if "bci_output" in title.lower() or "notepad" in title.lower():
                return hwnd
        return hwnds[0] if hwnds else None

    def execute_notepad_push(self):
        """Open Notepad opening the target file, or focus it if already open."""
        hwnd = self.find_notepad()
        if hwnd:
            log_msg(logging.INFO, "AUTOMATION", "Notepad window found. Focusing...")
            self.focus_window(hwnd)
        else:
            log_msg(logging.INFO, "AUTOMATION", f"Notepad window not found. Launching with {self.notepad_file_path}...")
            subprocess.Popen(["notepad.exe", self.notepad_file_path])
            # Wait for launch and search
            for _ in range(10):
                time.sleep(0.2)
                hwnd = self.find_notepad()
                if hwnd:
                    self.focus_window(hwnd)
                    break
            if not hwnd:
                raise RuntimeError("Failed to launch and locate Notepad window")
        return "Notepad focused/opened"

    def inject_text_into_notepad(self, text):
        """Types text by putting it on the clipboard and sending Ctrl+V to active Notepad."""
        hwnd = self.find_notepad()
        if not hwnd:
            raise RuntimeError("Notepad window is not running")
        
        self.focus_window(hwnd)
        
        # First write to the underlying file as backup / source of truth
        with open(self.notepad_file_path, "a", encoding="utf-8") as f:
            f.write(text)
            
        # Paste into Notepad window
        if self.set_clipboard_text(text):
            self.simulate_shortcut(VK_CONTROL, VK_V)
            log_msg(logging.DEBUG, "AUTOMATION", f"Injected text via Clipboard: {repr(text)}")
        else:
            raise RuntimeError("Failed to write text to Windows clipboard")
        return f"Injected text: {text.strip()}"

    def execute_notepad_left(self):
        """Left action: backspace in Notepad (Ctrl+Backspace deletes last word)."""
        hwnd = self.find_notepad()
        if not hwnd:
            raise RuntimeError("Notepad window is not running")
        self.focus_window(hwnd)
        # Send Ctrl+Backspace to delete the last word
        self.simulate_shortcut(VK_CONTROL, VK_BACK)
        # Also clean up the backup file: remove the last word/whitespace
        if os.path.exists(self.notepad_file_path):
            with open(self.notepad_file_path, "r", encoding="utf-8") as f:
                content = f.read()
            words = content.rstrip().rsplit(" ", 1)
            new_content = words[0] + " " if len(words) > 1 else ""
            with open(self.notepad_file_path, "w", encoding="utf-8") as f:
                f.write(new_content)
        log_msg(logging.INFO, "AUTOMATION", "Sent backspace shortcut to Notepad")
        return "Deleted last word in Notepad"

    def execute_notepad_pull(self):
        """Save and close Notepad."""
        hwnd = self.find_notepad()
        if not hwnd:
            return "Notepad was already closed"
        self.focus_window(hwnd)
        # Save (Ctrl + S)
        self.simulate_shortcut(VK_CONTROL, VK_S)
        time.sleep(0.3)
        # Close (WM_CLOSE = 0x0010)
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
        log_msg(logging.INFO, "AUTOMATION", "Saved and sent close signal to Notepad")
        return "Closed Notepad window"

    # --------------------------------------------------------------------------
    # FILE EXPLORER AUTOMATION
    # --------------------------------------------------------------------------
    def copy_file(self, src, dst):
        """Copy a file from src to dst using shutil, ensuring destination directory exists."""
        import shutil
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            log_msg(logging.INFO, "AUTOMATION", f"Copied file from {src} to {dst}")
            return f"Copied {src} to {dst}"
        except Exception as e:
            log_msg(logging.ERROR, "AUTOMATION", f"Failed to copy file from {src} to {dst}: {e}")
            raise

        hwnds = self.get_visible_windows(class_name="CabinetWClass")
        # Check folder names
        workspace_folder = os.path.basename(self.workspace_path)
        for hwnd in hwnds:
            buf_title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf_title, 256)
            title = buf_title.value
            if workspace_folder.lower() in title.lower():
                return hwnd
        return hwnds[0] if hwnds else None

    def move_file(self, src, dst):
        """Move a file from src to dst using shutil, ensuring destination directory exists."""
        import shutil
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(src, dst)
            log_msg(logging.INFO, "AUTOMATION", f"Moved file from {src} to {dst}")
            return f"Moved {src} to {dst}"
        except Exception as e:
            log_msg(logging.ERROR, "AUTOMATION", f"Failed to move file from {src} to {dst}: {e}")
            raise

        """Open workspace directory in File Explorer, or focus it if already open."""
        hwnd = self.find_explorer()
        if hwnd:
            log_msg(logging.INFO, "AUTOMATION", "File Explorer window found. Focusing...")
            self.focus_window(hwnd)
        else:
            log_msg(logging.INFO, "AUTOMATION", f"File Explorer not open. Launching workspace path: {self.workspace_path}...")
            # Use os.startfile to launch explorer at target directory
            os.startfile(self.workspace_path)
            for _ in range(10):
                time.sleep(0.2)
                hwnd = self.find_explorer()
                if hwnd:
                    self.focus_window(hwnd)
                    break
            if not hwnd:
                raise RuntimeError("Failed to launch and locate File Explorer window")
        return "File Explorer focused/opened"

    def delete_file(self, path):
        """Delete a file or directory robustly using force_delete_path."""
        try:
            self.force_delete_path(path)
            log_msg(logging.INFO, "AUTOMATION", f"Deleted {path}")
            return f"Deleted {path}"
        except Exception as e:
            log_msg(logging.ERROR, "AUTOMATION", f"Failed to delete {path}: {e}")
            raise

        """Auto-Archive & Summarize: Consolidated BCI files to archive directory."""
        archive_name = f"archive_{int(timestamp)}"
        archive_path = os.path.join(self.workspace_path, archive_name)
        os.makedirs(archive_path, exist_ok=True)

        import shutil
        archived_files = []
        
        # Scan workspace
        for item in os.listdir(self.workspace_path):
            item_path = os.path.join(self.workspace_path, item)
            # Skip folders, directories, scripts, and logs that are locked
            if os.path.isfile(item_path):
                if item.startswith("bci_right_") and item.endswith(".txt"):
                    try:
                        shutil.move(item_path, os.path.join(archive_path, item))
                        archived_files.append(item)
                    except Exception as e:
                        log_msg(logging.WARNING, "AUTOMATION", f"Failed to move file {item}: {e}")
                elif item == "bci_automation.log":
                    # Copy active log since moving it would fail (it is open)
                    try:
                        shutil.copy2(item_path, os.path.join(archive_path, "bci_automation_backup.log"))
                        archived_files.append("bci_automation_backup.log (copied)")
                    except Exception as e:
                        log_msg(logging.WARNING, "AUTOMATION", f"Failed to copy active log: {e}")

        # Write index summary file
        summary_path = os.path.join(archive_path, "archive_summary.md")
        with open(summary_path, "w", encoding="utf-8") as sf:
            sf.write(f"# BCI Archive Summary Run {int(timestamp)}\n\n")
            sf.write(f"**Date Generated:** {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            sf.write(f"**BCI Trigger:** Drop Command (Confidence validated)\n\n")
            sf.write("## Consolidated Workspace Files\n")
            if archived_files:
                for f in archived_files:
                    sf.write(f"- {f}\n")
            else:
                sf.write("- No files found to archive.\n")
                
        log_msg(logging.INFO, "AUTOMATION", f"Archived {len(archived_files)} files into {archive_name}")
        return f"Archived {len(archived_files)} files to {archive_name}"

    def execute_explorer_left(self):
        """Smart Undo Deletion: Identifies and deletes the most recently modified BCI output folder/file."""
        candidates = []
        for item in os.listdir(self.workspace_path):
            item_path = os.path.join(self.workspace_path, item)
            # Match folders or files generated by BCI automation
            is_bci_generated = (
                item.startswith("bci_drop_") or 
                item.startswith("bci_right_") or 
                item.startswith("archive_")
            )
            if is_bci_generated:
                candidates.append((item_path, os.path.getmtime(item_path)))
                
        if not candidates:
            log_msg(logging.WARNING, "AUTOMATION", "Smart Undo: No BCI-generated folders or files found to delete.")
            return "Smart Undo: No target found"

        # Sort by modification time descending
        candidates.sort(key=lambda x: x[1], reverse=True)
        latest_path, _ = candidates[0]
        latest_name = os.path.basename(latest_path)
        
        # Delete the item robustly using force_delete_path
        try:
            self.force_delete_path(latest_path)
            log_msg(logging.INFO, "AUTOMATION", f"Smart Undo: Successfully deleted latest BCI item '{latest_name}'")
            return f"Smart Undo deleted: {latest_name}"
        except Exception as e:
            raise RuntimeError(f"Smart Undo failed to delete '{latest_name}': {e}")

    def execute_explorer_right(self, timestamp):
        """Auto-Open Latest Data: Finds latest modified text/md file and opens it in Notepad, switching context."""
        candidates = []
        for item in os.listdir(self.workspace_path):
            item_path = os.path.join(self.workspace_path, item)
            # Check for other text files (e.g. bci_output, index summaries) modified recently
            if os.path.isfile(item_path) and (item.endswith(".txt") or item.endswith(".md")):
                # Don't check bci_automation.log or other large system logs, focus on user files
                if item != "bci_automation.log" and item != "all_bci_commands_128hz.json":
                    candidates.append((item_path, os.path.getmtime(item_path)))

        if candidates:
            # Sort by modification time descending
            candidates.sort(key=lambda x: x[1], reverse=True)
            latest_file = candidates[0][0]
            latest_name = os.path.basename(latest_file)
            
            log_msg(logging.INFO, "AUTOMATION", f"Latest text file found: {latest_name}. Switching target context to Notepad...")
            # Redirect notepad automation target file
            self.notepad_file_path = latest_file
            
            # Switch active app context
            self.active_app = "Notepad"
            if GUI_CALLBACKS["on_app_change"]:
                try:
                    GUI_CALLBACKS["on_app_change"]("Notepad")
                except Exception:
                    pass
            
            # Launch/focus Notepad opening the file
            self.execute_notepad_push()
            return f"Opened {latest_name} in Notepad"
            
        else:
            # Fallback: create a log/txt file in the workspace directory
            file_name = f"bci_right_{int(timestamp)}.txt"
            file_path = os.path.join(self.workspace_path, file_name)
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(f"BCI Right fallback executed at timestamp: {timestamp}\n")
            log_msg(logging.INFO, "AUTOMATION", f"Created fallback text file: {file_path}")
            return f"Created fallback file {file_name}"

    def execute_explorer_pull(self):
        """Workspace Cleanup: Deletes empty BCI folders and empty text files in workspace."""
        deleted_folders = 0
        deleted_files = 0
        
        for item in os.listdir(self.workspace_path):
            item_path = os.path.join(self.workspace_path, item)
            if os.path.isdir(item_path):
                # Clean empty directories starting with bci_drop_ or archive_
                if (item.startswith("bci_drop_") or item.startswith("archive_")):
                    try:
                        # Check if directory is empty
                        if not os.listdir(item_path):
                            self.force_delete_path(item_path)
                            deleted_folders += 1
                    except Exception as e:
                        log_msg(logging.WARNING, "AUTOMATION", f"Failed to clean folder {item}: {e}")
            elif os.path.isfile(item_path):
                # Clean empty text files starting with bci_right_
                if item.startswith("bci_right_") and item.endswith(".txt"):
                    try:
                        if os.path.getsize(item_path) == 0:
                            self.force_delete_path(item_path)
                            deleted_files += 1
                    except Exception as e:
                        log_msg(logging.WARNING, "AUTOMATION", f"Failed to remove empty file {item}: {e}")
                        
        log_msg(logging.INFO, "AUTOMATION", f"Workspace clean complete: deleted {deleted_folders} empty folders and {deleted_files} files.")
        return f"Cleaned {deleted_folders} empty folders and {deleted_files} files"


# ==============================================================================
# RETRY FAILURE SYSTEM & TIMER INTEGRATION
# ==============================================================================
class BCICommandProcessor:
    def __init__(self, workspace_path, threshold=0.85, cooldown=1.5):
        self.controller = WindowsAutomationController(workspace_path)
        self.confidence_filter = ConfidenceFilter(threshold)
        self.cooldown_manager = CooldownManager(cooldown)
        self.exec_lock = ExecutionLock()
        
    def process_command(self, cmd_dict):
        """Processes a single BCI command dictionary: filters it, locks execution, executes with retries."""
        session_tracker.record_received()
        
        command = cmd_dict.get("Command")
        confidence = cmd_dict.get("Confidence_Score", 0.0)
        timestamp = cmd_dict.get("Timestamp", 0.0)
        is_actionable = cmd_dict.get("Is_Actionable", False)
        
        # 1. Apply Command Confidence Filter
        if not self.confidence_filter.passes(confidence):
            session_tracker.record_filtered_confidence()
            return f"Filtered command '{command}' due to low confidence ({confidence:.3f})"

        # 2. Skip Neutral commands (they represent idle states, no action needed)
        if command == "Neutral":
            return "Neutral command - Idle"
            
        # 3. Apply Cooldown Management System
        if self.cooldown_manager.is_cooldown_active():
            session_tracker.record_filtered_cooldown()
            return f"Filtered command '{command}' due to Cooldown active"

        # 4. Acquire Execution Lock
        if not self.exec_lock.acquire(command):
            session_tracker.record_failed()
            return f"Failed command '{command}': Execution Lock blocked"

        # 5. Execute Command under Lock with Retry Failure System and Timer
        start_time = time.perf_counter()
        action_desc = "None"
        success = False
        max_retries = 3
        
        # Register execution timestamp for Cooldown
        self.cooldown_manager.update_last_execution()
        
        try:
            for attempt in range(1, max_retries + 1):
                try:
                    action_desc = self._dispatch_automation(command, confidence, timestamp)
                    success = True
                    break
                except Exception as ex:
                    session_tracker.record_retry()
                    log_msg(logging.WARNING, "RETRY_SYSTEM", f"Attempt {attempt}/{max_retries} failed for '{command}': {ex}")
                    if attempt < max_retries:
                        time.sleep(0.5)
                    else:
                        raise ex
        except Exception as final_ex:
            log_msg(logging.ERROR, "AUTOMATION", f"Final execution failed for '{command}': {final_ex}")
            session_tracker.record_failed()
        finally:
            end_time = time.perf_counter()
            exec_duration = end_time - start_time
            self.exec_lock.release(command)
            
            if success:
                session_tracker.record_executed(exec_duration)
                log_msg(logging.INFO, "COMMAND_TIMER", f"Command '{command}' completed in {exec_duration * 1000:.2f} ms. Action: {action_desc}")
                
        # Display Stats Dashboard after processing a command
        session_tracker.print_dashboard(self.controller.active_app)
        
        return f"Executed '{command}' with result: {action_desc}"

    def _dispatch_automation(self, command, confidence, timestamp):
        """Dispatches the command to specific Automation Controller action based on target context."""
        app = self.controller.active_app
        
        # Lift is context switch (universal)
        if command == "Lift":
            return self.controller.toggle_context()
        
        # Explorer commands should work regardless of current active app
        explorer_commands = {
            "Push": self.controller.execute_explorer_push,
            "Drop": lambda: self.controller.execute_explorer_drop(timestamp),
            "Left": self.controller.execute_explorer_left,
            "Right": lambda: self.controller.execute_explorer_right(timestamp),
            "Pull": self.controller.execute_explorer_pull,
        }
        if command in explorer_commands:
            return explorer_commands[command]()
        
        if app == "Notepad":
            if command == "Push":
                return self.controller.execute_notepad_push()
            elif command == "Drop":
                text = f"BCI Drop Action at Timestamp: {timestamp} (Confidence: {confidence:.3f})\n"
                return self.controller.inject_text_into_notepad(text)
            elif command == "Left":
                return self.controller.execute_notepad_left()
            elif command == "Right":
                text = f"[Right Action] Command Processed Successfully!\n"
                return self.controller.inject_text_into_notepad(text)
            elif command == "Pull":
                return self.controller.execute_notepad_pull()
        
        elif app == "File Explorer":
            if command == "Copy":
                src = cmd_dict.get("src")
                dst = cmd_dict.get("dst")
                if not src or not dst:
                    raise ValueError("Copy command requires 'src' and 'dst' fields")
                return self.controller.copy_file(src, dst)
            elif command == "Move":
                src = cmd_dict.get("src")
                dst = cmd_dict.get("dst")
                if not src or not dst:
                    raise ValueError("Move command requires 'src' and 'dst' fields")
                return self.controller.move_file(src, dst)
            elif command == "Delete":
                path = cmd_dict.get("path")
                if not path:
                    raise ValueError("Delete command requires 'path' field")
                return self.controller.delete_file(path)
                
        raise NotImplementedError(f"Command '{command}' is not supported in active context '{app}'")

# ==============================================================================
# COMMAND QUEUE FRAMEWORK & SIMULATION RUNNER
# ==============================================================================
class SimulationRunner:
    def __init__(self, json_path, workspace_path, speed_factor=1.0, threshold=0.85):
        self.json_path = json_path
        self.workspace_path = workspace_path
        self.speed_factor = speed_factor
        self.cmd_queue = queue.Queue()
        self.processor = BCICommandProcessor(workspace_path, threshold=threshold)
        self.is_running = False
        self.worker_thread = None

    def start(self):
        log_msg(logging.INFO, "SIMULATOR", f"Initializing Simulation Runner (Speed Factor: {self.speed_factor}x)")
        
        # Load commands from JSON
        if not os.path.exists(self.json_path):
            log_msg(logging.CRITICAL, "SIMULATOR", f"BCI Commands file not found at: {self.json_path}")
            return
            
        with open(self.json_path, "r", encoding="utf-8") as f:
            commands_list = json.load(f)
            
        log_msg(logging.INFO, "SIMULATOR", f"Loaded {len(commands_list)} commands from {os.path.basename(self.json_path)}")
        
        # Start worker thread
        self.is_running = True
        self.worker_thread = threading.Thread(target=self._queue_worker, name="QueueWorker", daemon=True)
        self.worker_thread.start()
        
        # Start session tracking
        session_tracker.start_session()
        
        # Feed commands to queue simulating the timestamps
        last_timestamp = 0.0
        for cmd_dict in commands_list:
            if not self.is_running:
                break
                
            current_timestamp = cmd_dict.get("Timestamp", 0.0)
            delay = current_timestamp - last_timestamp
            
            # Apply speed factor to delay
            if delay > 0 and self.speed_factor > 0:
                time.sleep(delay / self.speed_factor)
                
            self.cmd_queue.put(cmd_dict)
            last_timestamp = current_timestamp
            
        # Wait for the queue to clear
        self.cmd_queue.join()
        self.is_running = False
        
        # End Session
        session_tracker.end_session()
        session_tracker.print_dashboard(self.processor.controller.active_app)

    def stop(self):
        self.is_running = False
        log_msg(logging.WARNING, "SIMULATOR", "Simulation manually stopped")

    def _queue_worker(self):
        """Worker thread that consumes commands from the queue sequentially."""
        log_msg(logging.DEBUG, "QUEUE_WORKER", "Queue worker thread started")
        while self.is_running or not self.cmd_queue.empty():
            try:
                cmd_dict = self.cmd_queue.get(timeout=1.0)
            except queue.Empty:
                continue
                
            try:
                result = self.processor.process_command(cmd_dict)
                log_msg(logging.DEBUG, "QUEUE_WORKER", f"Processed queue item. Result: {result}")
            except Exception as e:
                log_msg(logging.ERROR, "QUEUE_WORKER", f"Uncaught exception processing command: {e}")
            finally:
                self.cmd_queue.task_done()
                
        log_msg(logging.DEBUG, "QUEUE_WORKER", "Queue worker thread terminated")

# ==============================================================================
# MAIN ENTRYPOINT
# ==============================================================================
if __name__ == "__main__":
    # Project settings
    workspace_dir = os.path.dirname(os.path.abspath(__file__))
    json_file = os.path.join(workspace_dir, "all_bci_commands_128hz.json")
    
    # Check if a specific speed factor is passed as an argument (defaults to 5.0 for snappy validation)
    speed = 5.0
    if len(sys.argv) > 1:
        try:
            speed = float(sys.argv[1])
        except ValueError:
            pass
            
    print("\nStarting Windows Application Automation via BCI Commands...")
    print(f"Project Directory: {workspace_dir}")
    print(f"BCI File: {json_file}")
    print(f"Speed Factor: {speed}x (Simulated commands will run {speed}x faster than recorded timestamps)")
    print("Press Ctrl+C to terminate the automation script.\n")
    
    runner = SimulationRunner(json_file, workspace_dir, speed_factor=speed, threshold=0.85)
    try:
        runner.start()
    except KeyboardInterrupt:
        runner.stop()
        print("\nAutomation terminated by user.")
