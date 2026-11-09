"""Evidence-backed visible offers, isolated from full-menu/SKU completeness."""
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from .evidence import read_capture, register_capture
from .menu_observations import record_menu_observations, parse_menu_cards
from .normalizer import get_packaging, get_brand, unit_500ml
from .settings import ROOT
from .store import rows, connect, digest, now


def start_session(context_path: Path, shop_id: str, confirmation_id: str):
    _, metadata = read_capture(context_path)
    confirmation = rows('SELECT * FROM location_channel_confirmations WHERE id=?', (confirmation_id,))
    if not confirmation:
        raise ValueError('location_confirmation_required')
    elapsed = (datetime.fromisoformat(metadata['observed_at']) - datetime.fromisoformat(confirmation[0]['observed_at'])).total_seconds()
    if not 0 <= elapsed <= 900:
        raise ValueError('menu_start_outside_fresh_location_window')
    # Reuse strict channel/package/version/header/discovery provenance checks.
    record_menu_observations(context_path, context_path, shop_id, confirmation_id, navigation_reviewed=True)
    session = uuid4().hex
    with connect() as db:
        db.execute('''INSERT INTO menu_collection_sessions
            (id,shop_id,confirmation_id,context_evidence_id,status,reason,checkpoint_json,started_at,updated_at)
            VALUES(?,?,?,?,'partial','categories_and_variants_unverified','{}',?,?)''',
            (session, shop_id, confirmation_id, context_path.stem, metadata['observed_at'], now()))
    return session


def session_context(session_id):
    result = rows('''SELECT ms.*,lc.location_id,e.xml_path FROM menu_collection_sessions ms
                     JOIN location_channel_confirmations lc ON lc.id=ms.confirmation_id
                     JOIN evidence e ON e.id=ms.context_evidence_id WHERE ms.id=?''', (session_id,))
    if not result:
        raise ValueError('unknown_menu_session')
    return result[0]


def record_page(session_id, path: Path):
    session = session_context(session_id)
    if session['status'] not in {'partial', 'running'}:
        raise ValueError('menu_session_not_collecting')
    return record_menu_observations(path, ROOT/session['xml_path'], session['shop_id'], session['confirmation_id'], navigation_reviewed=True)


def qualify_visible_offers(session_id, path: Path):
    """Only unambiguous direct-add beer offers with explicit volume/pack.

    This does not assert a platform SKU ID, invisible variants, or complete menu.
    Selectable offers require a separate verified selection adapter.
    """
    session = session_context(session_id)
    record_page(session_id, path)
    xml, metadata = read_capture(path)
    cards = parse_menu_cards(xml)
    names = Counter(item['name'] for item in cards)
    accepted = []; gaps = []
    with connect() as db:
        register_capture(db, path, metadata)
        for card in cards:
            if card['beer_classification'] != 'beer':
                continue
            volume, pack, bundle = get_packaging(card['name'])
            reason = None
            if names[card['name']] != 1:
                reason = 'same_name_offer_ambiguous'
            elif not card['direct_add_offer']:
                reason = 'variant_selection_required'
            elif not volume or not pack or bundle:
                reason = 'explicit_single_offer_packaging_required'
            elif card['price_semantics'] != 'standard_display' or card['primary_display_price'] is None:
                reason = 'ordinary_display_price_unverified'
            if reason:
                gaps.append({'name': card['name'], 'reason': reason})
                continue
            # Scope unknown platform IDs to the session, not a cross-shop/global name.
            sku = digest('observed-direct-offer', session_id, card['name'], volume, pack)
            price = digest('qualified-price', sku, path.stem)
            db.execute('''INSERT OR IGNORE INTO products
                (id,shop_id,source_spu_id,source_sku_id,name,brand,volume_ml,pack_count,is_bundle,category,origin,created_at)
                VALUES(?,?,NULL,NULL,?,?,?,?,0,'beer','live_ui',?)''',
                (sku, session['shop_id'], card['name'], get_brand(card['name']), volume, pack, metadata['observed_at']))
            db.execute('''INSERT OR IGNORE INTO prices
                (id,sku_id,location_id,observed_at,current_price,price_per_500ml,origin,confidence)
                VALUES(?,?,?,?,?,?,'live_ui','observed_local_offer')''',
                (price, sku, session['location_id'], metadata['observed_at'], card['primary_display_price'],
                 unit_500ml(card['primary_display_price'], volume, pack)))
            db.execute('''INSERT OR IGNORE INTO qualified_price_proofs
                VALUES(?,?,?,?,?,'direct_add_offer_explicit_packaging','standard_display')''',
                (price, session_id, path.stem, card['name'], json.dumps({'volume_ml': volume, 'pack_count': pack}, sort_keys=True)))
            db.execute("UPDATE shops SET beer_status='visible_beer' WHERE id=?", (session['shop_id'],))
            accepted.append(price)
    return {'qualified_visible_offer_prices': len(accepted), 'price_ids': accepted, 'gaps': gaps,
            'platform_sku_ids_verified': False, 'all_variants_verified': False}


def save_session_progress(session_id, checkpoint, *, status='partial', reason='categories_and_variants_unverified'):
    if status not in {'partial', 'needs_review', 'blocked'}:
        # Completion must be implemented with category and SKU end proofs first.
        raise ValueError('menu_completion_proof_not_implemented')
    with connect() as db:
        if not db.execute('UPDATE menu_collection_sessions SET status=?,reason=?,checkpoint_json=?,updated_at=? WHERE id=?',
                          (status, reason, json.dumps(checkpoint, ensure_ascii=False), now(), session_id)).rowcount:
            raise ValueError('unknown_menu_session')
