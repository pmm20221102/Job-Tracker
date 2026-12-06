"""JobTracker - Main entry point."""
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database import Database
from ui.app import App


def main():
    # Initialize database
    db = Database()
    print("Database initialized.")

    # Create and run app
    app = App(db)
    print("Starting JobTracker...")
    app.start()


if __name__ == "__main__":
    main()
