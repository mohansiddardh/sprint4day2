import os
import time
import shutil
from bci_automation import BCICommandProcessor, session_tracker

def test_filesystem_automation():
    workspace_dir = os.path.dirname(os.path.abspath(__file__))
    print(f"Testing advanced File Explorer automations in: {workspace_dir}\n")
    
    # Initialize processor
    processor = BCICommandProcessor(workspace_dir, threshold=0.85, cooldown=0.0) # Set cooldown=0.0 for instant testing
    
    # Ensure active context starts in File Explorer
    processor.controller.active_app = "File Explorer"
    
    # Clean workspace from previous tests to have a clean slate
    print("[1/6] Cleaning up previous test directories...")
    processor.controller.execute_explorer_pull()
    
    # 1. Create a dummy BCI file 1
    print("\n[2/6] Dispatching: Right (Create File 1)")
    processor.controller.active_app = "File Explorer"
    res1 = processor.process_command({"Command": "Right", "Confidence_Score": 0.95, "Timestamp": 100.0})
    print(f"Result: {res1}")
    time.sleep(0.5)
    
    # 2. Create a dummy BCI file 2
    print("\n[3/6] Dispatching: Right (Create File 2)")
    processor.controller.active_app = "File Explorer"
    res2 = processor.process_command({"Command": "Right", "Confidence_Score": 0.95, "Timestamp": 101.0})
    print(f"Result: {res2}")
    time.sleep(0.5)
    
    # Check that both files exist
    file1_path = os.path.join(workspace_dir, "bci_right_100.txt")
    file2_path = os.path.join(workspace_dir, "bci_right_101.txt")
    print(f"File 1 Exists? {os.path.exists(file1_path)}")
    print(f"File 2 Exists? {os.path.exists(file2_path)}")
    
    # 3. Undo latest creation (should delete File 2)
    print("\n[4/6] Dispatching: Left (Smart Undo)")
    processor.controller.active_app = "File Explorer"
    res_undo = processor.process_command({"Command": "Left", "Confidence_Score": 0.95, "Timestamp": 102.0})
    print(f"Result: {res_undo}")
    
    # Check that File 2 is deleted but File 1 remains
    print(f"File 1 Exists? {os.path.exists(file1_path)} (Should be True)")
    print(f"File 2 Exists? {os.path.exists(file2_path)} (Should be False)")
    
    # 4. Auto-Archive (should consolidate File 1 into an archive folder and generate a summary)
    print("\n[5/6] Dispatching: Drop (Auto-Archive)")
    processor.controller.active_app = "File Explorer"
    res_archive = processor.process_command({"Command": "Drop", "Confidence_Score": 0.95, "Timestamp": 200.0})
    print(f"Result: {res_archive}")
    
    # Verify archive exists
    archive_dir = os.path.join(workspace_dir, "archive_200")
    print(f"Archive Folder Exists? {os.path.exists(archive_dir)}")
    if os.path.exists(archive_dir):
        print("Archive Directory Contents:")
        print(os.listdir(archive_dir))
        
    # 5. Clean up workspace empty folders
    # Create an empty bci_drop folder
    dummy_empty_dir = os.path.join(workspace_dir, "bci_drop_999")
    os.makedirs(dummy_empty_dir, exist_ok=True)
    print(f"\nCreated temporary empty folder: {dummy_empty_dir}")
    print(f"Folder exists? {os.path.exists(dummy_empty_dir)}")
    
    print("\n[6/6] Dispatching: Pull (Workspace Cleanup)")
    processor.controller.active_app = "File Explorer"
    res_clean = processor.process_command({"Command": "Pull", "Confidence_Score": 0.95, "Timestamp": 300.0})
    print(f"Result: {res_clean}")
    print(f"Temporary empty folder exists? {os.path.exists(dummy_empty_dir)} (Should be False)")
    
    print("\nFilesystem automation verification completed.")

if __name__ == "__main__":
    test_filesystem_automation()
