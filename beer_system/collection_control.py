"""Pause collection separately from access restrictions and read-only diagnostics."""
import json
from .settings import ROOT


class CollectionPaused(RuntimeError):
    pass


def assert_collection_enabled():
    path = ROOT / 'data' / 'collection_pause.json'
    if not path.exists():
        return
    try:
        state = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as error:
        raise CollectionPaused('collection_pause_state_unreadable') from error
    if state.get('status') != 'active':
        raise CollectionPaused('collection_paused_explicit_resume_required')
