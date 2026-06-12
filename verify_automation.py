import os
import time
import logging
from bci_automation import BCICommandProcessor, session_tracker

def run_verification():
    workspace_dir = os.path.dirname(os.path.abspath(__file__))
    print(f"Starting verification run in: {workspace_dir}\n")
    
    # Initialize processor
    processor = BCICommandProcessor(workspace_dir, threshold=0.85, cooldown=1.5)
    
    # Define a custom sequence of test commands to run
    test_sequence = [
        # --- TEST NOTEPAD AUTOMATION ---
        {"Command": "Push", "Confidence_Score": 0.95, "Timestamp": 0.0, "Is_Actionable": True},     # Open Notepad
        {"Command": "Drop", "Confidence_Score": 0.98, "Timestamp": 2.0, "Is_Actionable": True},     # Type text in Notepad
        {"Command": "Right", "Confidence_Score": 0.90, "Timestamp": 4.0, "Is_Actionable": True},    # Type confirmation in Notepad
        {"Command": "Left", "Confidence_Score": 0.96, "Timestamp": 6.0, "Is_Actionable": True},     # Backspace last word in Notepad
        
        # --- TEST CONTEXT SWITCH ---
        {"Command": "Lift", "Confidence_Score": 0.99, "Timestamp": 8.0, "Is_Actionable": True},     # Switch to File Explorer
        
        # --- TEST FILE EXPLORER AUTOMATION ---
        {"Command": "Push", "Confidence_Score": 0.95, "Timestamp": 10.0, "Is_Actionable": True},    # Open File Explorer
        {"Command": "Drop", "Confidence_Score": 0.92, "Timestamp": 12.0, "Is_Actionable": True},    # Create folder in workspace
        {"Command": "Right", "Confidence_Score": 0.97, "Timestamp": 14.0, "Is_Actionable": True},   # Create text file in workspace
        {"Command": "Pull", "Confidence_Score": 0.96, "Timestamp": 16.0, "Is_Actionable": True},    # Close File Explorer
        
        # --- RETURN TO NOTEPAD AND CLOSE ---
        {"Command": "Lift", "Confidence_Score": 0.99, "Timestamp": 18.0, "Is_Actionable": True},    # Switch back to Notepad
        {"Command": "Pull", "Confidence_Score": 0.95, "Timestamp": 20.0, "Is_Actionable": True},    # Save and close Notepad
    ]
    
    session_tracker.start_session()
    
    for i, cmd in enumerate(test_sequence):
        print(f"\n[{i+1}/{len(test_sequence)}] Dispatching Command: {cmd['Command']} (Confidence: {cmd['Confidence_Score']})")
        result = processor.process_command(cmd)
        print(f"Result: {result}")
        # Sleep for 2 seconds between commands to avoid Cooldown blocking (threshold = 1.5s)
        time.sleep(2.0)
        
    session_tracker.end_session()
    print("\nVerification sequence finished.")
    session_tracker.print_dashboard(processor.controller.active_app)

if __name__ == "__main__":
    run_verification()
