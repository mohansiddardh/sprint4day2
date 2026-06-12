import os
import sys
import time
import json
import queue
import logging
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

# Import core automation modules
from bci_automation import BCICommandProcessor, SimulationRunner, session_tracker, GUI_CALLBACKS

# ==============================================================================
# MODERN DARK THEME STYLE CONSTANTS
# ==============================================================================
BG_DARK = "#121212"       # Main background
BG_PANEL = "#1E1E1E"      # Panel background
BG_CARD = "#2A2A2A"       # Stats card background
FG_PRIMARY = "#FFFFFF"    # Primary text
FG_SECONDARY = "#B0BEC5"  # Secondary / muted text

COLOR_ACCENT = "#00E5FF"  # Cyan (Notepad / Active context)
COLOR_SUCCESS = "#00E676" # Neon Green (Success / Explorer)
COLOR_WARNING = "#FF9100" # Orange (Cooldown)
COLOR_ERROR = "#FF5252"   # Neon Red (Failures / Low Confidence)
COLOR_BORDER = "#333333"

# ==============================================================================
# MAIN DASHBOARD CLASS
# ==============================================================================
class BCIDashboardApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Neuro-Automation Control Dashboard")
        self.root.geometry("1100x750")
        self.root.minsize(1000, 680)
        self.root.configure(bg=BG_DARK)

        # Thread-safe queue for inter-thread communication (GUI poller)
        self.gui_queue = queue.Queue()
        
        # State variables
        self.workspace_dir = os.path.dirname(os.path.abspath(__file__))
        self.processor = None
        self.runner = None
        self.simulation_thread = None
        self.confidence_history = [0.0] * 30
        self.active_app = "Notepad"
        self.log_count = 0

        # Tkinter Variables
        self.json_file_var = tk.StringVar(value=os.path.join(self.workspace_dir, "all_bci_commands_128hz.json"))
        self.threshold_var = tk.DoubleVar(value=0.85)
        self.cooldown_var = tk.DoubleVar(value=1.5)
        self.speed_var = tk.DoubleVar(value=5.0)

        # Set up GUI Callbacks in core module
        GUI_CALLBACKS["on_log"] = self.on_bci_log
        GUI_CALLBACKS["on_stats"] = self.on_bci_stats
        GUI_CALLBACKS["on_app_change"] = self.on_bci_app_change

        self.setup_styles()
        self.create_widgets()
        
        # Initialize the manual processor
        self.reinit_processor()

        # Start periodic GUI queue poller (every 50ms)
        self.root.after(50, self.poll_queue)

    def setup_styles(self):
        """Configure ttk styles to match our premium dark theme."""
        style = ttk.Style()
        style.theme_use("clam")
        
        # Configure standard widgets
        style.configure(".", bg=BG_DARK, fg=FG_PRIMARY, fieldbackground=BG_PANEL, bordercolor=COLOR_BORDER)
        style.configure("TFrame", background=BG_DARK)
        
        # Panels
        style.configure("Panel.TFrame", background=BG_PANEL, relief="flat", borderwidth=0)
        
        # Buttons
        style.configure("TButton", background=BG_CARD, foreground=FG_PRIMARY, font=("Segoe UI", 10, "bold"), borderwidth=1, focuscolor="")
        style.map("TButton",
                  background=[("active", "#424242"), ("disabled", "#1A1A1A")],
                  foreground=[("disabled", "#555555")])
                  
        style.configure("Accent.TButton", background=COLOR_ACCENT, foreground="#000000", font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#00B8D4")])

        style.configure("Success.TButton", background=COLOR_SUCCESS, foreground="#000000", font=("Segoe UI", 10, "bold"))
        style.map("Success.TButton", background=[("active", "#00C853")])

        style.configure("Stop.TButton", background=COLOR_ERROR, foreground=FG_PRIMARY, font=("Segoe UI", 10, "bold"))
        style.map("Stop.TButton", background=[("active", "#D50000")])

        # Entry fields
        style.configure("TEntry", fieldbackground=BG_DARK, foreground=FG_PRIMARY, borderwidth=1, relief="solid")
        
        # Labels
        style.configure("TLabel", background=BG_DARK, foreground=FG_PRIMARY, font=("Segoe UI", 10))
        style.configure("PanelTitle.TLabel", background=BG_PANEL, foreground=COLOR_ACCENT, font=("Segoe UI", 12, "bold"))
        style.configure("Header.TLabel", background=BG_DARK, foreground=COLOR_ACCENT, font=("Segoe UI", 16, "bold"))

    def create_widgets(self):
        """Construct the layout grid and components."""
        # Main Layout Grid
        self.root.columnconfigure(0, weight=4, minsize=400) # Left Column: Controls & Manual
        self.root.columnconfigure(1, weight=6, minsize=550) # Right Column: Monitor & Visualization
        self.root.rowconfigure(0, weight=0)                 # Top Header
        self.root.rowconfigure(1, weight=1)                 # Main Content

        # ==============================================================================
        # 1. TOP HEADER BANNER
        # ==============================================================================
        header_frame = tk.Frame(self.root, bg=BG_DARK, height=60)
        header_frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=15, pady=10)
        header_frame.columnconfigure(0, weight=1)
        
        title_label = ttk.Label(header_frame, text="🧠 NEURO-AUTOMATION CONTROL DASHBOARD", style="Header.TLabel")
        title_label.grid(row=0, column=0, sticky="w")

        self.status_indicator = tk.Label(header_frame, text="● SIMULATION IDLE", bg=BG_DARK, fg=FG_SECONDARY, font=("Segoe UI", 10, "bold"))
        self.status_indicator.grid(row=0, column=1, sticky="e")

        # Separator line
        sep = tk.Frame(self.root, bg=COLOR_BORDER, height=2)
        sep.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(55, 0), padx=15)

        # ==============================================================================
        # 2. LEFT COLUMN: CONTROLS & MANUAL OVERRIDE
        # ==============================================================================
        left_column = ttk.Frame(self.root)
        left_column.grid(row=1, column=0, sticky="nsew", padx=15, pady=(10, 15))
        left_column.rowconfigure(0, weight=0) # Config panel
        left_column.rowconfigure(1, weight=1) # Manual trigger panel
        left_column.columnconfigure(0, weight=1)

        # A. CONFIGURATION PANEL
        config_panel = ttk.Frame(left_column, style="Panel.TFrame")
        config_panel.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        config_panel.columnconfigure(0, weight=1)
        
        # Inside config container (with padding)
        config_inner = tk.Frame(config_panel, bg=BG_PANEL, padx=15, pady=15)
        config_inner.grid(row=0, column=0, sticky="ew")
        config_inner.columnconfigure(1, weight=1)

        ttk.Label(config_inner, text="SYSTEM INITIALIZATION & SETTINGS", style="PanelTitle.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 15))

        # JSON File Path Selection
        ttk.Label(config_inner, text="BCI Commands File:", background=BG_PANEL).grid(row=1, column=0, sticky="w", pady=5)
        self.file_entry = ttk.Entry(config_inner, textvariable=self.json_file_var, font=("Segoe UI", 9))
        self.file_entry.grid(row=1, column=1, sticky="ew", padx=(5, 5), pady=5)
        self.browse_btn = ttk.Button(config_inner, text="Browse", width=8, command=self.browse_file)
        self.browse_btn.grid(row=1, column=2, sticky="e", pady=5)

        # Sliders Container
        sliders_frame = tk.Frame(config_inner, bg=BG_PANEL)
        sliders_frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=10)
        sliders_frame.columnconfigure(1, weight=1)

        # 1. Confidence Threshold
        ttk.Label(sliders_frame, text="Confidence Threshold:", background=BG_PANEL).grid(row=0, column=0, sticky="w", pady=5)
        self.thresh_slider = tk.Scale(sliders_frame, from_=0.50, to=1.00, resolution=0.01, orient="horizontal", variable=self.threshold_var, bg=BG_PANEL, fg=FG_PRIMARY, highlightthickness=0, troughcolor=BG_DARK, activebackground=COLOR_ACCENT, command=self.update_params_realtime)
        self.thresh_slider.grid(row=0, column=1, sticky="ew", padx=10, pady=5)
        self.thresh_val_label = ttk.Label(sliders_frame, text="0.85", background=BG_PANEL, width=5, font=("Segoe UI", 10, "bold"))
        self.thresh_val_label.grid(row=0, column=2, sticky="w", pady=5)

        # 2. Cooldown Duration
        ttk.Label(sliders_frame, text="Cooldown Duration (s):", background=BG_PANEL).grid(row=1, column=0, sticky="w", pady=5)
        self.cooldown_slider = tk.Scale(sliders_frame, from_=0.1, to=5.0, resolution=0.1, orient="horizontal", variable=self.cooldown_var, bg=BG_PANEL, fg=FG_PRIMARY, highlightthickness=0, troughcolor=BG_DARK, activebackground=COLOR_ACCENT, command=self.update_params_realtime)
        self.cooldown_slider.grid(row=1, column=1, sticky="ew", padx=10, pady=5)
        self.cooldown_val_label = ttk.Label(sliders_frame, text="1.5s", background=BG_PANEL, width=5, font=("Segoe UI", 10, "bold"))
        self.cooldown_val_label.grid(row=1, column=2, sticky="w", pady=5)

        # 3. Speed Factor
        ttk.Label(sliders_frame, text="Simulation Speed:", background=BG_PANEL).grid(row=2, column=0, sticky="w", pady=5)
        self.speed_slider = tk.Scale(sliders_frame, from_=1.0, to=20.0, resolution=0.5, orient="horizontal", variable=self.speed_var, bg=BG_PANEL, fg=FG_PRIMARY, highlightthickness=0, troughcolor=BG_DARK, activebackground=COLOR_ACCENT, command=self.update_params_realtime)
        self.speed_slider.grid(row=2, column=1, sticky="ew", padx=10, pady=5)
        self.speed_val_label = ttk.Label(sliders_frame, text="5.0x", background=BG_PANEL, width=5, font=("Segoe UI", 10, "bold"))
        self.speed_val_label.grid(row=2, column=2, sticky="w", pady=5)

        # Start/Stop Buttons
        btn_frame = tk.Frame(config_inner, bg=BG_PANEL)
        btn_frame.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        btn_frame.columnconfigure(0, weight=1)
        btn_frame.columnconfigure(1, weight=1)

        self.start_btn = ttk.Button(btn_frame, text="⚡ START SIMULATION", style="Success.TButton", command=self.start_simulation)
        self.start_btn.grid(row=0, column=0, sticky="ew", padx=(0, 5), ipady=5)

        self.stop_btn = ttk.Button(btn_frame, text="🛑 STOP SIMULATION", style="Stop.TButton", state="disabled", command=self.stop_simulation)
        self.stop_btn.grid(row=0, column=1, sticky="ew", padx=(5, 0), ipady=5)

        # B. MANUAL TRIGGER PANEL (OPERATING PANEL)
        manual_panel = ttk.Frame(left_column, style="Panel.TFrame")
        manual_panel.grid(row=1, column=0, sticky="nsew")
        manual_panel.rowconfigure(0, weight=1)
        manual_panel.columnconfigure(0, weight=1)

        manual_inner = tk.Frame(manual_panel, bg=BG_PANEL, padx=12, pady=12)
        manual_inner.grid(row=0, column=0, sticky="nsew")
        manual_inner.columnconfigure(0, weight=1)
        manual_inner.columnconfigure(1, weight=1)

        ttk.Label(manual_inner, text="MANUAL OPERATING CONSOLE", style="PanelTitle.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 10))

        # Instructions
        instruction_text = "Select application-specific actions below. Clicking a button automatically switches target context and executes that operation instantly."
        inst_lbl = tk.Label(manual_inner, text=instruction_text, bg=BG_PANEL, fg=FG_SECONDARY, font=("Segoe UI", 8), wraplength=350, justify="left")
        inst_lbl.grid(row=1, column=0, sticky="w", pady=(0, 10))

        # Context Switcher Row
        context_frame = tk.Frame(manual_inner, bg=BG_PANEL)
        context_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        context_frame.columnconfigure(0, weight=1)
        
        self.m_lift_btn = ttk.Button(context_frame, text="🔄 Lift (Toggle Active Target Context)", style="Accent.TButton", command=lambda: self.trigger_manual_command("Lift"))
        self.m_lift_btn.grid(row=0, column=0, sticky="ew", ipady=3)

        # 1. NOTEPAD COMMANDS LABEL FRAME (LEFT COLUMN)
        np_container = tk.Frame(manual_inner, bg=BG_PANEL)
        np_container.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        np_container.columnconfigure(0, weight=1)
        
        np_lf = tk.LabelFrame(np_container, text=" 📝 NOTEPAD CONTROLS ", bg=BG_PANEL, fg=COLOR_ACCENT, font=("Segoe UI", 9, "bold"), bd=1, relief="solid", highlightbackground=COLOR_BORDER)
        np_lf.grid(row=0, column=0, sticky="ew", padx=(0,5), ipady=5)
        np_lf.columnconfigure(0, weight=1)
        np_lf.columnconfigure(1, weight=1)
        
        ttk.Button(np_lf, text="📂 Open / Focus Notepad", command=lambda: self.trigger_app_command("Notepad", "Push")).grid(row=0, column=0, sticky="ew", padx=5, pady=4, ipady=2)
        ttk.Button(np_lf, text="💧 Inject Drop Text", command=lambda: self.trigger_app_command("Notepad", "Drop")).grid(row=0, column=1, sticky="ew", padx=5, pady=4, ipady=2)
        ttk.Button(np_lf, text="➡️ Append Right Text", command=lambda: self.trigger_app_command("Notepad", "Right")).grid(row=1, column=0, sticky="ew", padx=5, pady=4, ipady=2)
        ttk.Button(np_lf, text="⬅️ Backspace Last Word", command=lambda: self.trigger_app_command("Notepad", "Left")).grid(row=1, column=1, sticky="ew", padx=5, pady=4, ipady=2)
        ttk.Button(np_lf, text="🚪 Save & Close Notepad", command=lambda: self.trigger_app_command("Notepad", "Pull")).grid(row=2, column=0, columnspan=2, sticky="ew", padx=5, pady=4, ipady=2)
        
        # 2. FILE EXPLORER COMMANDS LABEL FRAME (RIGHT COLUMN)
        exp_container = tk.Frame(manual_inner, bg=BG_PANEL)
        exp_container.grid(row=3, column=1, sticky="ew", pady=(0, 10))
        exp_container.columnconfigure(0, weight=1)
        
        exp_lf = tk.LabelFrame(exp_container, text=" 📁 FILE EXPLORER CONTROLS ", bg=BG_PANEL, fg=COLOR_SUCCESS, font=("Segoe UI", 9, "bold"), bd=1, relief="solid", highlightbackground=COLOR_BORDER)
        exp_lf.grid(row=0, column=0, sticky="ew", ipady=5)
        exp_lf.columnconfigure(0, weight=1)
        exp_lf.columnconfigure(1, weight=1)
        
        ttk.Button(exp_lf, text="📂 Open Folder", command=lambda: self.trigger_app_command("File Explorer", "Push")).grid(row=0, column=0, sticky="ew", padx=5, pady=4, ipady=2)
        ttk.Button(exp_lf, text="💧 Archive Logs", command=lambda: self.trigger_app_command("File Explorer", "Drop")).grid(row=0, column=1, sticky="ew", padx=5, pady=4, ipady=2)
        ttk.Button(exp_lf, text="➡️ Open Latest File", command=lambda: self.trigger_app_command("File Explorer", "Right")).grid(row=1, column=0, sticky="ew", padx=5, pady=4, ipady=2)
        ttk.Button(exp_lf, text="⬅️ Smart Undo Item", command=lambda: self.trigger_app_command("File Explorer", "Left")).grid(row=1, column=1, sticky="ew", padx=5, pady=4, ipady=2)
        ttk.Button(exp_lf, text="🧹 Folder Cleanup", command=lambda: self.trigger_app_command("File Explorer", "Pull")).grid(row=2, column=0, columnspan=2, sticky="ew", padx=5, pady=4, ipady=2)


        # ==============================================================================
        # 3. RIGHT COLUMN: MONITORS & VISUALIZATIONS
        # ==============================================================================
        right_column = ttk.Frame(self.root)
        right_column.grid(row=1, column=1, sticky="nsew", padx=(0, 15), pady=(10, 15))
        right_column.rowconfigure(0, weight=0) # Active Application context bar
        right_column.rowconfigure(1, weight=3) # Confidence graph
        right_column.rowconfigure(2, weight=4) # Scrolling terminal
        right_column.rowconfigure(3, weight=3) # Statistics cards grid
        right_column.columnconfigure(0, weight=1)

        # A. ACTIVE CONTEXT BANNER
        self.context_banner = tk.Frame(right_column, bg=COLOR_ACCENT, height=45)
        self.context_banner.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.context_label = tk.Label(self.context_banner, text="ACTIVE APPLICATION CONTROL TARGET: NOTEPAD", bg=COLOR_ACCENT, fg="#000000", font=("Segoe UI", 11, "bold"))
        self.context_label.pack(pady=10)

        # B. DYNAMIC CONFIDENCE CHART PANEL
        chart_panel = ttk.Frame(right_column, style="Panel.TFrame")
        chart_panel.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        chart_panel.rowconfigure(0, weight=1)
        chart_panel.columnconfigure(0, weight=1)
        
        chart_inner = tk.Frame(chart_panel, bg=BG_PANEL, padx=10, pady=10)
        chart_inner.grid(row=0, column=0, sticky="nsew")
        chart_inner.columnconfigure(0, weight=1)
        chart_inner.rowconfigure(1, weight=1)

        ttk.Label(chart_inner, text="BCI SIGNAL CONFIDENCE LIVE PLOT", style="PanelTitle.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 5))
        
        # Real-time Chart Canvas
        self.chart_canvas = tk.Canvas(chart_inner, bg=BG_DARK, highlightthickness=1, highlightbackground=COLOR_BORDER)
        self.chart_canvas.grid(row=1, column=0, sticky="nsew")
        # Redraw chart on resize
        self.chart_canvas.bind("<Configure>", lambda e: self.draw_chart())

        # C. REAL-TIME LOG TERMINAL PANEL
        log_panel = ttk.Frame(right_column, style="Panel.TFrame")
        log_panel.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
        log_panel.rowconfigure(0, weight=1)
        log_panel.columnconfigure(0, weight=1)

        log_inner = tk.Frame(log_panel, bg=BG_PANEL, padx=10, pady=10)
        log_inner.grid(row=0, column=0, sticky="nsew")
        log_inner.columnconfigure(0, weight=1)
        log_inner.rowconfigure(1, weight=1)

        ttk.Label(log_inner, text="LIVE SYSTEM LOG TERMINAL", style="PanelTitle.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 5))
        
        # Text widget for console output
        self.terminal = tk.Text(log_inner, bg=BG_DARK, fg=FG_PRIMARY, font=("Consolas", 9), highlightthickness=1, highlightbackground=COLOR_BORDER, wrap="none")
        self.terminal.grid(row=1, column=0, sticky="nsew")
        
        # Terminal Scrollbar
        scrollbar = ttk.Scrollbar(log_inner, orient="vertical", command=self.terminal.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.terminal.configure(yscrollcommand=scrollbar.set)
        
        # Create text tags for coloring
        self.terminal.tag_config("INFO", foreground="#00E676")
        self.terminal.tag_config("WARNING", foreground="#FF9100")
        self.terminal.tag_config("ERROR", foreground="#FF5252")
        self.terminal.tag_config("DEBUG", foreground="#00E5FF")
        self.terminal.tag_config("MUTED", foreground="#757575")

        # D. STATISTICS CARDS GRID
        stats_panel = ttk.Frame(right_column, style="Panel.TFrame")
        stats_panel.grid(row=3, column=0, sticky="nsew")
        stats_panel.rowconfigure(0, weight=1)
        stats_panel.columnconfigure(0, weight=1)

        stats_inner = tk.Frame(stats_panel, bg=BG_PANEL, padx=10, pady=10)
        stats_inner.grid(row=0, column=0, sticky="nsew")
        
        # 2x3 Grid for stats cards
        for c in range(6):
            stats_inner.columnconfigure(c, weight=1)
        stats_inner.rowconfigure(0, weight=1)

        # Create cards
        self.cards = {}
        self.create_stats_card(stats_inner, 0, "TOTAL LOADED", "total_received", "0", COLOR_ACCENT)
        self.create_stats_card(stats_inner, 1, "CONF FILTERED", "filtered_conf", "0", COLOR_ERROR)
        self.create_stats_card(stats_inner, 2, "COOLDOWN FILT", "filtered_cooldown", "0", COLOR_WARNING)
        self.create_stats_card(stats_inner, 3, "EXECUTED", "executed", "0", COLOR_SUCCESS)
        self.create_stats_card(stats_inner, 4, "FAILURES", "failures", "0", COLOR_ERROR)
        self.create_stats_card(stats_inner, 5, "AVG EXEC TIME", "avg_exec", "0.0 ms", COLOR_ACCENT)

    def create_stats_card(self, parent, col, title, key, default_val, accent_color):
        """Builds a single dark-themed stats card."""
        card_frame = tk.Frame(parent, bg=BG_CARD, highlightthickness=1, highlightbackground=COLOR_BORDER)
        card_frame.grid(row=0, column=col, sticky="nsew", padx=3, pady=5)
        
        # Mini top bar
        accent_bar = tk.Frame(card_frame, bg=accent_color, height=3)
        accent_bar.pack(fill="x", side="top")
        
        # Title Label
        title_lbl = tk.Label(card_frame, text=title, bg=BG_CARD, fg=FG_SECONDARY, font=("Segoe UI", 7, "bold"))
        title_lbl.pack(pady=(5, 0))
        
        # Value Label
        val_lbl = tk.Label(card_frame, text=default_val, bg=BG_CARD, fg=FG_PRIMARY, font=("Segoe UI", 12, "bold"))
        val_lbl.pack(pady=(0, 5))
        
        self.cards[key] = val_lbl

    # ==============================================================================
    # APP LOGIC & SYSTEM HANDLERS
    # ==============================================================================
    def browse_file(self):
        filename = filedialog.askopenfilename(initialdir=self.workspace_dir, title="Select BCI Commands JSON", filetypes=(("JSON files", "*.json"), ("All files", "*.*")))
        if filename:
            self.json_file_var.set(filename)

    def update_params_realtime(self, *args):
        """Applies configuration settings to sliders and running instances in real-time."""
        thresh = self.threshold_var.get()
        cooldown = self.cooldown_var.get()
        speed = self.speed_var.get()

        # Update text labels
        self.thresh_val_label.configure(text=f"{thresh:.2f}")
        self.cooldown_val_label.configure(text=f"{cooldown:.1f}s")
        self.speed_val_label.configure(text=f"{speed:.1f}x")

        # Set variables in active components if initialized
        if self.processor:
            self.processor.confidence_filter.threshold = thresh
            self.processor.cooldown_manager.cooldown_duration = cooldown
        if self.runner:
            self.runner.speed_factor = speed

    def reinit_processor(self):
        """Initializes/Re-initializes the BCI processor with UI-configured settings."""
        self.processor = BCICommandProcessor(
            self.workspace_dir,
            threshold=self.threshold_var.get(),
            cooldown=self.cooldown_var.get()
        )
        self.update_params_realtime()

    def trigger_app_command(self, target_app, cmd_name):
        """Programmatically switches target app context and dispatches the command."""
        if self.processor:
            self.processor.controller.active_app = target_app
            self.update_app_banner(target_app)
        self.trigger_manual_command(cmd_name)

    def trigger_manual_command(self, cmd_name):
        """Fires a manual operation command in a background thread so as not to freeze the UI."""
        self.reinit_processor() # Ensure parameters match current sliders
        
        def run():
            cmd_dict = {
                "Command": cmd_name,
                "Confidence_Score": 1.0, # Manual override has full confidence
                "Timestamp": time.time(),
                "Is_Actionable": True
            }
            self.gui_queue.put(("LOG", "INFO", "MANUAL", f"Manually dispatched override command '{cmd_name}'"))
            result = self.processor.process_command(cmd_dict)
            self.gui_queue.put(("LOG", "DEBUG", "MANUAL", f"Result: {result}"))
            
        threading.Thread(target=run, daemon=True).start()

    def start_simulation(self):
        """Starts the simulator execution in a background worker thread."""
        json_path = self.json_file_var.get()
        if not os.path.exists(json_path):
            messagebox.showerror("Error", f"BCI JSON file not found at:\n{json_path}")
            return

        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.file_entry.configure(state="disabled")
        self.browse_btn.configure(state="disabled")
        self.status_indicator.configure(text="● SIMULATION RUNNING", fg=COLOR_SUCCESS)

        self.log_count = 0
        self.terminal.delete("1.0", tk.END)
        self.confidence_history = [0.0] * 30
        self.draw_chart()

        # Build runner
        self.runner = SimulationRunner(
            json_path,
            self.workspace_dir,
            speed_factor=self.speed_var.get(),
            threshold=self.threshold_var.get()
        )
        
        # Override the processor inside runner with the sliders
        self.runner.processor.cooldown_manager.cooldown_duration = self.cooldown_var.get()
        self.processor = self.runner.processor

        def run_thread():
            try:
                self.runner.start()
            except Exception as e:
                self.gui_queue.put(("LOG", "ERROR", "SIMULATOR", f"Crash in runner thread: {e}"))
            finally:
                self.gui_queue.put(("SIM_FINISHED", None))

        self.simulation_thread = threading.Thread(target=run_thread, daemon=True)
        self.simulation_thread.start()

    def stop_simulation(self):
        """Kills the active simulator loop."""
        if self.runner:
            self.runner.stop()
            self.gui_queue.put(("LOG", "WARNING", "SIMULATOR", "Kill signal sent to simulation loop"))

    def handle_simulation_finished(self):
        """Resets controls back to idle state once the simulation ends."""
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.file_entry.configure(state="normal")
        self.browse_btn.configure(state="normal")
        self.status_indicator.configure(text="● SIMULATION IDLE", fg=FG_SECONDARY)
        messagebox.showinfo("Simulation Completed", "BCI JSON simulation play successfully completed.")

    # ==============================================================================
    # EVENT LISTENER CALLBACKS (CALLED FROM BACKGROUND WORKER THREADS)
    # ==============================================================================
    def on_bci_log(self, level, module, message):
        """Callback: Receives logs from the backend processor and forwards to the queue."""
        self.gui_queue.put(("LOG", level, module, message))

    def on_bci_stats(self, stats_dict):
        """Callback: Receives stats dict updates and forwards to the queue."""
        self.gui_queue.put(("STATS", stats_dict))
        # Also log the confidence if statistics were recorded
        # Note: in bci_automation.py, stats callback is printed at command execution.
        # We can fetch confidence scores by mapping incoming queues.
        # But we'll also append scores when logs indicate confidence filter passes or rejects.

    def on_bci_app_change(self, new_app):
        """Callback: Context switch event handler."""
        self.gui_queue.put(("APP_CHANGE", new_app))

    # ==============================================================================
    # DYNAMIC GRAPH DRAWING (REAL-TIME CONFIDENCE LINE CHART)
    # ==============================================================================
    def draw_chart(self):
        """Draws the dynamic line chart on the Tkinter canvas."""
        canvas = self.chart_canvas
        canvas.delete("all")
        
        w = canvas.winfo_width()
        h = canvas.winfo_height()
        if w <= 10 or h <= 10:
            return
            
        padding_x = 40
        padding_y = 20
        chart_w = w - padding_x - 10
        chart_h = h - (padding_y * 2)

        # Draw grid lines (0.0, 0.25, 0.5, 0.75, 1.0)
        grid_values = [0.0, 0.25, 0.5, 0.75, 1.0]
        for val in grid_values:
            y = padding_y + chart_h - (val * chart_h)
            canvas.create_line(padding_x, y, w - 10, y, fill="#252525", width=1)
            # Label
            canvas.create_text(20, y, text=f"{val:.2f}", fill=FG_SECONDARY, font=("Consolas", 8))

        # Helper mapping function (val to canvas y coordinate)
        def to_y(val):
            return padding_y + chart_h - (val * chart_h)

        # Draw the target threshold line
        thresh_val = self.threshold_var.get()
        y_thresh = to_y(thresh_val)
        canvas.create_line(padding_x, y_thresh, w - 10, y_thresh, fill=COLOR_ERROR, dash=(5, 3), width=1)
        canvas.create_text(w - 50, y_thresh - 7, text=f"Threshold ({thresh_val:.2f})", fill=COLOR_ERROR, font=("Segoe UI", 7, "bold"))

        # Plot the data points
        hist = self.confidence_history
        n = len(hist)
        points = []
        for i, val in enumerate(hist):
            x = padding_x + i * (chart_w / (n - 1))
            y = to_y(val)
            points.extend([x, y])

        # Draw connecting line
        if len(points) >= 4:
            canvas.create_line(*points, fill=COLOR_ACCENT, width=2)

        # Draw circle nodes
        for i, val in enumerate(hist):
            x = padding_x + i * (chart_w / (n - 1))
            y = to_y(val)
            node_color = COLOR_SUCCESS if val >= thresh_val else COLOR_ERROR
            # If val is 0.0, it's just padding, make it look muted
            if val == 0.0:
                node_color = "#333333"
            canvas.create_oval(x-3, y-3, x+3, y+3, fill=node_color, outline=BG_DARK, width=1)

    # ==============================================================================
    # THREAD-SAFE GUI POLLER & QUEUE PROCESSOR
    # ==============================================================================
    def poll_queue(self):
        """Checks the queue for incoming messages from threads and updates GUI widgets."""
        while True:
            try:
                event_type, *args = self.gui_queue.get_nowait()
            except queue.Empty:
                break

            if event_type == "LOG":
                level, module, message = args
                self.write_to_terminal(level, module, message)
                
                # Check if message contains confidence details so we can plot it in the graph
                # Examples:
                # "Command rejected: Confidence 0.774 < 0.85"
                # "Injected text: BCI Drop Action at Timestamp: 86.0 (Confidence: 0.885)"
                if "confidence" in message.lower() or "rejected:" in message.lower() or "completed in" in message.lower() or "filtered" in message.lower():
                    # Parse double confidence value out
                    import re
                    match = re.search(r"confidence[^\d]*(\d+\.\d+)", message.lower())
                    if not match:
                        match = re.search(r"score[^\d]*(\d+\.\d+)", message.lower())
                    if not match:
                        match = re.search(r"score[:\s]+(\d+\.\d+)", message.lower())
                    if not match:
                        # try any decimal number
                        match = re.search(r"(\d+\.\d+)", message)
                    if match:
                        try:
                            score = float(match.group(1))
                            if 0.0 <= score <= 1.0:
                                self.confidence_history.append(score)
                                if len(self.confidence_history) > 30:
                                    self.confidence_history.pop(0)
                                self.draw_chart()
                        except ValueError:
                            pass

            elif event_type == "STATS":
                stats = args[0]
                self.update_stats_display(stats)

            elif event_type == "APP_CHANGE":
                new_app = args[0]
                self.update_app_banner(new_app)

            elif event_type == "SIM_FINISHED":
                self.handle_simulation_finished()

        # Re-schedule the queue poller
        self.root.after(50, self.poll_queue)

    def write_to_terminal(self, level, module, message):
        """Appends log text inside the scrolling terminal box with custom log level tagging."""
        self.log_count += 1
        # Truncate oldest text if buffer gets extremely large
        if self.log_count > 1000:
            self.terminal.delete("1.0", "2.0")
            
        timestamp = time.strftime("%H:%M:%S")
        log_line = f"[{timestamp}] [{module}] {message}\n"
        
        # Insert log
        self.terminal.insert(tk.END, log_line, level)
        self.terminal.see(tk.END)

    def update_stats_display(self, stats):
        """Updates numerical indicators inside the dashboard stats grid cards."""
        self.cards["total_received"].configure(text=str(stats["total_received"]))
        self.cards["filtered_conf"].configure(text=str(stats["total_filtered_confidence"]))
        self.cards["filtered_cooldown"].configure(text=str(stats["total_filtered_cooldown"]))
        self.cards["executed"].configure(text=str(stats["total_executed"]))
        self.cards["failures"].configure(text=str(stats["total_failed"]))
        
        avg_ms = stats["avg_exec_time"] * 1000
        self.cards["avg_exec"].configure(text=f"{avg_ms:.1f} ms")

    def update_app_banner(self, active_app):
        """Toggles context background color and updates neon banner text."""
        self.active_app = active_app
        if active_app == "Notepad":
            self.context_banner.configure(bg=COLOR_ACCENT)
            self.context_label.configure(text="ACTIVE APPLICATION CONTROL TARGET: NOTEPAD", bg=COLOR_ACCENT, fg="#000000")
        else:
            self.context_banner.configure(bg=COLOR_SUCCESS)
            self.context_label.configure(text="ACTIVE APPLICATION CONTROL TARGET: FILE EXPLORER", bg=COLOR_SUCCESS, fg="#000000")

# ==============================================================================
# MAIN GUI STARTUP
# ==============================================================================
if __name__ == "__main__":
    # Start Flask web dashboard server and open in default browser
    import threading, webbrowser, time
    from bci_server import run_server
    
    # Run Flask server in a background daemon thread
    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()
    
    # Give the server a moment to start
    time.sleep(1)
    webbrowser.open("http://127.0.0.1:5000")
    
    # Keep the main thread alive while the server is running
    try:
        while server_thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
