"""Offscreen UI tests (M19, M16, M17, M20, S16, S18, S23).

These build the real widgets without a display. They are skipped when PySide6
is unavailable so the backend suite still runs on a bare interpreter.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from scaffolder_app.ui.palette import fuzzy_score  # noqa: E402
from scaffolder_app.ui.services import Services  # noqa: E402
from scaffolder_app.ui.styles import build_stylesheet  # noqa: E402
from scaffolder_app.ui.theme import (  # noqa: E402
    DARK, LIGHT, Theme, build_theme, system_is_dark,
)


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication(["pytest"])
    return app


@pytest.fixture()
def ui(qapp, tmp_path):
    services = Services.bootstrap(root=tmp_path / "app", use_legacy=False)
    app = QApplication.instance()
    app.setStyleSheet(build_stylesheet(build_theme("light")))
    return qapp, services


# ---------------------------------------------------------------------------
# Theme system (M16/M15)
# ---------------------------------------------------------------------------

def test_light_and_dark_expose_identical_tokens():
    assert set(LIGHT) == set(DARK), "both palettes must define the same tokens"


def test_theme_preference_resolution():
    assert build_theme("light").name == "light"
    assert build_theme("dark").name == "dark"
    assert build_theme("system").name in ("light", "dark")
    assert build_theme("nonsense").name in ("light", "dark")


def test_theme_token_access():
    theme = Theme("light", LIGHT)
    assert theme["bg"] == LIGHT["bg"]
    assert theme.get("missing", "fallback") == "fallback"
    assert theme.is_dark is False


def test_stylesheet_generated_from_tokens():
    for name, palette in (("light", LIGHT), ("dark", DARK)):
        css = build_stylesheet(Theme(name, palette))
        assert palette["bg"] in css
        assert palette["primary"] in css
        assert "QPushButton#Primary" in css


def test_system_is_dark_returns_bool():
    assert isinstance(system_is_dark(), bool)


# ---------------------------------------------------------------------------
# Sidebar (M19/S16/N6)
# ---------------------------------------------------------------------------

def test_sidebar_shows_empty_state_until_projects_exist(ui):
    from scaffolder_app.ui.panels.sidebar import Sidebar

    _, _ = ui
    sidebar = Sidebar(build_theme("light"))
    sidebar.set_projects([])
    assert sidebar.stack.currentWidget() is sidebar.empty

    sidebar.set_projects([{
        "name": "alpha", "path": "/tmp/alpha", "repo_state": "SYNCED",
        "visibility": "private", "pinned": False, "group": "",
        "notes": "", "missing": False,
    }])
    assert sidebar.stack.currentWidget() is sidebar.list
    assert sidebar.list.count() == 1


def test_sidebar_filter_switches_to_no_results(ui):
    from scaffolder_app.ui.panels.sidebar import Sidebar

    _, _ = ui
    sidebar = Sidebar(build_theme("light"))
    sidebar.set_projects([{
        "name": "alpha", "path": "/tmp/alpha", "repo_state": "LOCAL_ONLY",
        "visibility": "private", "pinned": False, "group": "",
        "notes": "", "missing": False,
    }], query="zzz")
    assert sidebar.stack.currentWidget() is sidebar.no_results


def test_sidebar_pinned_projects_sort_first(ui):
    from scaffolder_app.ui.panels.sidebar import Sidebar

    _, _ = ui
    sidebar = Sidebar(build_theme("light"))
    projects = [
        {"name": "zebra", "path": "/z", "repo_state": "SYNCED",
         "visibility": "private", "pinned": True, "group": "", "notes": "",
         "missing": False},
        {"name": "apple", "path": "/a", "repo_state": "SYNCED",
         "visibility": "private", "pinned": False, "group": "", "notes": "",
         "missing": False},
    ]
    sidebar.set_projects(projects)
    first = sidebar.list.item(0).data(0x0100)
    assert first == "zebra"


# ---------------------------------------------------------------------------
# Widgets (S16/M19)
# ---------------------------------------------------------------------------

def test_badge_tones_render(ui):
    from scaffolder_app.ui.widgets import Badge

    _, _ = ui
    theme = build_theme("light")
    for tone in ("neutral", "primary", "success", "warning", "danger", "info"):
        badge = Badge("label", tone, theme)
        badge.restyle(theme, tone)
        assert badge.minimumHeight() == 20


def test_empty_state_action_signal(ui):
    from scaffolder_app.ui.widgets import EmptyState

    _, _ = ui
    fired = []
    widget = EmptyState("Nothing", "Nothing here", "Create",
                        build_theme("light"))
    widget.action_triggered.connect(lambda: fired.append(True))
    widget.button.click()
    assert fired == [True]


def test_toasts_can_be_stacked_repeatedly(ui):
    """Regression: a deleted C++ Toast must never be touched again.

    Reproduces ``RuntimeError: Internal C++ object (Toast) already deleted``
    raised from ToastHost.show() when messages arrive in quick succession.
    """
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QWidget

    from scaffolder_app.ui.widgets import ToastHost

    app, _ = ui
    window = QWidget()
    window.resize(900, 700)
    window.show()
    host = ToastHost(window, build_theme("light"))
    try:
        for index in range(12):
            host.show(f"message {index}", "success")
            app.processEvents()
        assert len(host._toasts) > 0

        # Force the dismiss -> deleteLater path, then interact again.
        for weak in list(host._toasts):
            toast = weak()
            if toast is not None:
                toast._dismiss()
        for _ in range(5):
            app.processEvents()
            app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        host.show("after cleanup", "warning")
        host._layout()
        app.processEvents()

        host.clear()
        app.processEvents()
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_theme_switch_keeps_toast_host(ui):
    """Switching theme must not strand live toasts."""
    from scaffolder_app.ui.main_window import MainWindow

    app, services = ui
    window = MainWindow(services)
    try:
        host_before = window.toast
        window.toggle_theme()
        app.processEvents()
        assert window.toast is host_before
        window.toast_ok("theme switched")
        app.processEvents()
    finally:
        window.close()
        app.processEvents()


# ---------------------------------------------------------------------------
# Async scopes (S18): a list load must not block an action.
# ---------------------------------------------------------------------------

def test_task_runner_scopes_are_independent(ui):
    from scaffolder_app.ui.async_runner import TaskRunner

    app, _ = ui
    runner = TaskRunner()
    results = []
    runner.run(lambda progress: results.append("bg"), scope="background",
               on_done=lambda _r: None)
    runner.wait_for(5000)
    app.processEvents()
    assert results == ["bg"]
    assert runner.busy("action") is False


def test_task_runner_reports_errors(ui):
    from scaffolder_app.ui.async_runner import TaskRunner

    app, _ = ui
    runner = TaskRunner()
    seen = []
    runner.run(lambda progress: (_ for _ in ()).throw(ValueError("boom")),
               scope="action", on_error=lambda exc: seen.append(exc))
    runner.wait_for(5000)
    app.processEvents()
    assert seen and isinstance(seen[0], ValueError)


# ---------------------------------------------------------------------------
# Command palette (N7/N14)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("query,text,expected", [
    ("np", "New project", True),
    ("commit", "Commit changes", True),
    ("xyz", "Commit changes", False),
    ("", "anything", True),
])
def test_fuzzy_matching(query, text, expected):
    assert (fuzzy_score(query, text) > 0) is expected


def test_fuzzy_prefers_prefix_matches():
    assert fuzzy_score("com", "Commit changes") > fuzzy_score("com", "Change the commit")


def test_palette_filters_and_runs(ui):
    from scaffolder_app.ui.palette import Command, CommandPalette

    _, _ = ui
    ran = []
    commands = [Command("New project", "Create", lambda: ran.append("new")),
                Command("Push", "Remote", lambda: ran.append("push"))]
    palette = CommandPalette(None, build_theme("light"), commands, ["demo"])
    palette.input.setText("push")
    assert palette.list.count() == 1
    palette._activate(palette.list.item(0))
    assert ran == ["push"]


# ---------------------------------------------------------------------------
# Whole window (M14/M17/M19)
# ---------------------------------------------------------------------------

def test_main_window_builds_and_reacts_to_selection(ui):
    from scaffolder_app.ui.main_window import MainWindow

    app, services = ui
    window = MainWindow(services)
    try:
        window.show()
        app.processEvents()
        assert window.right_stack.currentWidget() is window.empty_state

        template = services.root / "tpl"
        (template / "src").mkdir(parents=True)
        (template / "README.md").write_text("# {{project_name}}\n",
                                            encoding="utf-8")
        (template / "src" / "{{module_name}}.py").write_text("x = 1\n",
                                                             encoding="utf-8")
        services.scaffolder.create_template_from_folder(
            "basic", template, ignore=[".git"],
            placeholders={"module_name": ""})
        project = services.scaffolder.create_project(
            "demo", "basic", services.root / "work" / "demo",
            {"module_name": "demo", "project_name": "demo"},
            account=None, create_repo=False)

        window._refresh_projects()
        window.select_project(project["name"])
        app.processEvents()

        assert window.current_project == "demo"
        assert window.right_stack.currentWidget() is window.workspace
        assert window.workspace.versions.view.topLevelItemCount() == 1
        assert window.workspace.header.title.text() == "demo"
    finally:
        window.close()
        app.processEvents()


def test_window_state_persists(tmp_path):
    from scaffolder_app.ui.platform import WindowState

    path = tmp_path / "state.json"
    state = WindowState(path)
    state.set("current_project", "demo")
    state.set("filter", "de")
    state.save()

    reloaded = WindowState(path)
    assert reloaded.get("current_project") == "demo"
    assert reloaded.get("filter") == "de"


def test_window_state_tolerates_corrupt_file(tmp_path):
    from scaffolder_app.ui.platform import WindowState

    path = tmp_path / "state.json"
    path.write_text("{ not json", encoding="utf-8")
    state = WindowState(path)
    assert state.get("missing", "default") == "default"


# ---------------------------------------------------------------------------
# New project dialog
# ---------------------------------------------------------------------------

@pytest.fixture()
def new_project(ui, tmp_path):
    from scaffolder_app.ui.dialogs.project_dialogs import NewProjectDialog

    dialogs = []

    def build(**overrides):
        options = {
            "templates": [{"name": "basic", "placeholders": {}}],
            "accounts": ["alice", "bob"],
            "default_path": str(tmp_path / "default"),
            "on_submit": lambda _name, _data: None,
        }
        options.update(overrides)
        dialog = NewProjectDialog(None, build_theme("light"), **options)
        dialogs.append(dialog)
        return dialog

    yield build
    for dialog in dialogs:
        dialog._check_timer.stop()
        dialog.deleteLater()


def test_new_project_preview_button_is_in_dialog_and_works(new_project, monkeypatch):
    from scaffolder_app.ui.dialogs import project_dialogs

    shown = []
    monkeypatch.setattr(project_dialogs, "_show_preview",
                        lambda _p, _t, name, data: shown.append((name, data)))
    dialog = new_project(on_preview=lambda name: {"files": [name]})
    dialog.show()
    assert dialog.preview_button.isVisible()
    dialog.preview_button.click()
    assert shown == [("basic", {"files": ["basic"]})]


def test_new_project_name_edit_keeps_browsed_folder(new_project, tmp_path, monkeypatch):
    from scaffolder_app.ui.dialogs import project_dialogs

    dialog = new_project()
    dialog.name.setText("one")
    assert dialog.payload()["dest"] == str(tmp_path / "default" / "one")
    monkeypatch.setattr(project_dialogs, "browse_folder",
                        lambda *_a: str(tmp_path / "picked"))
    dialog._browse()
    dialog.name.setText("two")
    assert dialog.payload()["dest"] == str(tmp_path / "picked" / "two")


def test_new_project_name_edit_keeps_typed_destination(new_project):
    from PySide6.QtTest import QTest

    dialog = new_project()
    dialog.dest.clear()
    QTest.keyClicks(dialog.dest, "typed-folder")
    dialog.name.setText("one")
    assert dialog.payload()["dest"] == "typed-folder"


@pytest.mark.parametrize("saved, expected", [
    ("bob", "bob"), (None, None), ("removed-account", None)])
def test_new_project_preselects_default_account(new_project, saved, expected):
    data = new_project(default_account=saved).payload()
    assert data["account"] == expected
    assert data["create_repo"] is (expected is not None)


def test_new_project_respects_auto_create_repo_setting(new_project):
    dialog = new_project(default_account="alice", auto_create_repo=False)
    assert dialog.payload()["create_repo"] is False
    assert not dialog.visibility_private.isEnabled()
    dialog.create_repo.click()
    dialog.account.setCurrentIndex(dialog.account.findData("bob"))
    assert dialog.payload()["create_repo"] is True, "the user's click wins"


def test_new_project_auto_create_applies_when_account_is_picked(new_project):
    dialog = new_project()
    assert dialog.payload()["create_repo"] is False
    dialog.account.setCurrentIndex(dialog.account.findData("alice"))
    assert dialog.payload()["create_repo"] is True


def test_main_window_passes_saved_settings_to_new_project(ui, monkeypatch):
    from scaffolder_app.ui import main_window

    _app, services = ui
    services.memory.set_settings({"default_owner": "alice",
                                  "auto_create_repo": False})
    monkeypatch.setattr(services.memory, "list_templates",
                        lambda: [{"name": "basic"}])
    seen = {}

    class FakeDialog:
        def __init__(self, *_args, **kwargs):
            seen.update(kwargs)

        def exec(self):
            return 0

    monkeypatch.setattr(main_window, "NewProjectDialog", FakeDialog)
    window = main_window.MainWindow(services)
    try:
        window.new_project()
    finally:
        window.close()
    assert seen["default_account"] == "alice"
    assert seen["auto_create_repo"] is False
