"""Test environment: the suite runs the app the way a deployment does, with an admin token set.

Without this the write guard refuses every write in the tests, which is the correct production
behaviour but not what an app-level test is trying to exercise.
"""
import os

if not os.environ.get("ADMIN_TOKEN"):
    os.environ["ADMIN_TOKEN"] = "test-admin-token"
