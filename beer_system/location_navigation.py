"""Bounded native location selection contract. No GPS, deep links or invented POIs."""
from dataclasses import dataclass, field
from typing import Protocol
from .probe import block_reason


@dataclass(frozen=True)
class AddressTarget:
    city_code: str
    city_name: str
    district_code: str
    district_name: str
    query: str
    channel: str


@dataclass(frozen=True)
class Candidate:
    key: str
    label: str
    city_code: str | None
    district_code: str | None
    address: str = ""


@dataclass
class AddressScreen:
    xml: str
    source: str = "synthetic"
    evidence_id: str | None = None
    city_code: str | None = None
    district_code: str | None = None
    channel: str | None = None
    selected_label: str | None = None
    deliverable: bool | None = None
    candidates: list[Candidate] = field(default_factory=list)
    empty_search_results: bool = False


class NativeAddressUI(Protocol):
    def capture(self) -> AddressScreen: ...
    def open_picker(self) -> None: ...
    def select_city(self, city_code: str, city_name: str) -> None: ...
    def search(self, query: str) -> None: ...
    def choose(self, candidate_key: str) -> None: ...


class NavigationStop(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


class NativeLocationNavigator:
    def __init__(self, ui: NativeAddressUI, max_steps=12, max_candidates=5):
        if not 1 <= max_steps <= 30 or not 1 <= max_candidates <= 10:
            raise ValueError("invalid_navigation_limits")
        self.ui, self.max_steps, self.max_candidates = ui, max_steps, max_candidates
        self.trace: list[dict] = []
        self.steps = 0
        self.live = True

    def read(self, state):
        if self.steps >= self.max_steps:
            raise NavigationStop("partial", "navigation_step_limit")
        screen = self.ui.capture()
        self.steps += 1
        reason = block_reason(screen.xml)
        self.trace.append({"state": state, "evidence_id": screen.evidence_id})
        if reason:
            raise NavigationStop("blocked", reason)
        self.live &= screen.source == "live_ui" and bool(screen.evidence_id)
        return screen

    def action(self, state, method, *args):
        self.read(state + "_before")
        method(*args)
        return self.read(state + "_after")

    def select(self, target: AddressTarget):
        self.trace, self.steps, self.live = [], 0, True
        if target.channel not in {"flash", "food"}:
            raise ValueError("invalid_channel")
        try:
            screen = self.action("open_picker", self.ui.open_picker)
            if screen.city_code != target.city_code:
                screen = self.action("select_city", self.ui.select_city, target.city_code, target.city_name)
            if screen.city_code != target.city_code:
                raise NavigationStop("needs_review", "city_not_confirmed")
            screen = self.action("search_poi", self.ui.search, target.query)
            if screen.city_code == target.city_code and screen.empty_search_results:
                raise NavigationStop('public_poi_not_found','confirmed_city_query_has_no_public_results')
            candidates = [c for c in screen.candidates[:self.max_candidates]
                          if c.city_code == target.city_code and c.district_code == target.district_code and c.address]
            if not candidates:
                raise NavigationStop("needs_review", "candidate_region_unconfirmed")
            identities: dict[str, Candidate] = {}
            for item in candidates:
                if item.key in identities and identities[item.key] != item:
                    raise NavigationStop("needs_review", "candidate_identity_ambiguous")
                identities[item.key] = item
            # UI order is a bounded sampling preference, not a uniqueness claim.
            # Other valid POIs remain available for expansion after marginal-gain checks.
            exact=[item for item in candidates if item.label==target.query.strip()]
            if len(exact)>1:
                raise NavigationStop('needs_review','exact_poi_label_ambiguous')
            # Shorter public labels reduce header truncation. These are all
            # actually observed full-region rows, never generated places.
            def preference(item):
                return (any(word in item.label for word in ('外卖柜','快递柜','停车','入口','出口')),len(item.label))
            candidate = exact[0] if exact else min(candidates,key=preference)
            screen = self.action("choose_poi", self.ui.choose, candidate.key)
            if (screen.city_code != target.city_code or screen.district_code != target.district_code or
                    screen.selected_label != candidate.label):
                raise NavigationStop("needs_review", "selected_address_readback_mismatch")
            if screen.channel != target.channel or screen.deliverable is not True:
                raise NavigationStop("address_selected_delivery_unverified", "channel_delivery_not_confirmed")
            status = "address_confirmed" if self.live else "simulated_address_confirmed"
            return {"status": status, "live_verified": self.live,
                    "candidate": candidate, "trace": self.trace, "auto_retry": False}
        except NavigationStop as stop:
            return {"status": stop.status, "reason": stop.reason, "live_verified": False,
                    "trace": self.trace, "auto_retry": False}


class MockNativeAddressUI:
    """Synthetic state transitions only; never produces production confirmation."""
    def __init__(self, screens):
        self.screens = screens
        self.state = "initial"
        self.actions = []

    def capture(self):
        return self.screens[self.state]

    def open_picker(self):
        self.actions.append("open_picker")
        self.state = "picker"

    def select_city(self, city_code, city_name):
        self.actions.append(("select_city", city_code, city_name))
        self.state = "city"

    def search(self, query):
        self.actions.append(("search", query))
        self.state = "results"

    def choose(self, candidate_key):
        self.actions.append(("choose", candidate_key))
        self.state = "selected"

