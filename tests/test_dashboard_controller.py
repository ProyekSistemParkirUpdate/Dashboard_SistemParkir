import sys, os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def test_dashboard_controller_import():
    from app.controllers import dashboard_controller

    assert dashboard_controller is not None
