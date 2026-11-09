"""Single-SKU cart quote transactions, deliberately separate from menu quotes.

Missing amounts are never inferred from arithmetic or absence of a UI label.
The ledger is written before cart mutation; an unfinished transaction blocks next.
"""
from decimal import Decimal, InvalidOperation
from pathlib import Path
import csv
import json
import os
import hashlib
from uuid import uuid4

HEADERS = ['province','city','sampling_location','store','name','price',
           'original_price','sales','product_discount','full_reduction_activity',
           'coupon','red_packet_amount']
AMOUNTS = ['original_price','price','product_discount','full_reduction_activity',
           'coupon','red_packet_amount']


def money(value):
    if value is None or isinstance(value, bool):
        raise ValueError('amount_missing')
    try:
        result = Decimal(str(value))
    except InvalidOperation as ex:
        raise ValueError('invalid_amount') from ex
    if not result.is_finite() or result < 0 or result != result.quantize(Decimal('.01')):
        raise ValueError('invalid_amount')
    return result


def validate_quote(quote):
    """Validate an evidenced estimate, not a universal or paid price.

    Evidence references must be verified against captures by the caller before
    construction; this pure function also serves offline/manual review.
    """
    for key in ['province','city','sampling_location','store','name','variant',
                'target_id','price_basis','scenario_fingerprint']:
        if not quote.get(key):
            raise ValueError('identity_missing:' + key)
    if quote.get('quantity') != 1:
        raise ValueError('single_unit_required')
    if quote.get('source') != 'live_ui':
        raise ValueError('live_source_required')
    if quote.get('price_basis') != 'estimated_goods_after_four_discounts':
        raise ValueError('wrong_price_basis')
    if not quote.get('identity_verified') or not quote.get('scenario_stable'):
        raise ValueError('identity_or_scenario_unverified')
    amounts = {key: money(quote.get(key)) for key in AMOUNTS}
    proof = quote.get('amount_evidence', {})
    for key in AMOUNTS:
        entry = proof.get(key, {})
        if not entry.get('capture_id') or not entry.get('raw_text'):
            raise ValueError('amount_evidence_missing:' + key)
        if entry.get('role') not in {'displayed_total','explicit_none'}:
            raise ValueError('amount_role_unverified:' + key)
        if entry.get('role') == 'explicit_none' and amounts[key] != 0:
            raise ValueError('none_must_be_zero:' + key)
    expected = amounts['original_price'] - sum(amounts[k] for k in AMOUNTS[2:])
    if expected != amounts['price']:
        raise ValueError('goods_amount_reconciliation_failed')
    if amounts['price'] < Decimal('1') or quote.get('first_bottle_offer'):
        raise ValueError('excluded_low_or_first_bottle_price')
    return {key: format(value, '.2f') for key, value in amounts.items()}


class ItemLedger:
    """One driver/device lock must cover all UI calls and ledger updates.

    Atomic replacement protects crash recovery. This is not a multi-writer queue.
    UI automation must additionally hold the project's device_lock.
    """
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'current_item.json'

    def read(self):
        return json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else None

    def save(self, state):
        tmp = self.path.with_suffix('.tmp')
        with tmp.open('w', encoding='utf-8') as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, self.path)

    def begin(self, identity, baseline):
        previous = self.read()
        if previous and previous['status'] not in {'complete','deferred_below_minimum'}:
            raise ValueError('unfinished_item_blocks_next')
        if previous and previous['status']=='complete':
            self.export_complete(previous)  # recover an interrupted final export
        if baseline.get('item_count') != 0 or not baseline.get('capture_id') or not baseline.get('verified_empty'):
            raise ValueError('nonempty_or_unknown_cart_hold')
        state = {'item_transaction_id':uuid4().hex,'status':'ready_to_add','identity':identity,'baseline':baseline,
                 'owned_quantity':0,'restore_verified':False,'events':[]}
        self.save(state)
        return state

    def prepare_add(self):
        state = self.read()
        if not state or state['status'] != 'ready_to_add':
            raise ValueError('add_not_allowed')
        state['status'] = 'add_intent_persisted'
        self.save(state)  # before the UI click; a crash here requires readback

    def retry_same_item(self, identity, baseline):
        """Retry a safely restored failure, preserving its failed evidence.

        This cannot select another product/variant or erase an owned addition.
        """
        state=self.read()
        if (not state or state['status']!='incomplete_restored' or state['identity']!=identity
            or state.get('owned_quantity')!=0 or not state.get('restore_verified')):
            raise ValueError('retry_requires_same_restored_item')
        if baseline.get('item_count')!=0 or not baseline.get('verified_empty') or not baseline.get('capture_id'):
            raise ValueError('retry_requires_empty_baseline')
        history=self.directory/'failed_attempts';history.mkdir(exist_ok=True)
        key=state.get('item_transaction_id') or uuid4().hex
        path=history/(key+'.json');tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,path)
        retried={'item_transaction_id':uuid4().hex,'previous_attempt_id':key,'status':'ready_to_add',
                 'identity':identity,'baseline':baseline,'owned_quantity':0,'restore_verified':False,'events':[]}
        self.save(retried)

    def confirm_added(self, identity, quantity, capture_id):
        state = self.read()
        if state['status'] != 'add_intent_persisted' or identity != state['identity'] or quantity != 1 or not capture_id:
            raise ValueError('added_item_readback_mismatch')
        state.update(status='in_cart', owned_quantity=1, added_evidence=capture_id)
        self.save(state)

    def confirm_unapplied_add(self, baseline):
        state=self.read()
        if not state or state['status']!='add_intent_persisted' or state.get('owned_quantity')!=0:
            raise ValueError('unapplied_add_state_mismatch')
        if baseline.get('item_count')!=0 or not baseline.get('verified_empty') or not baseline.get('capture_id'):
            raise ValueError('unapplied_add_requires_empty_readback')
        state.update(status='incomplete_restored',restore_verified=True,owned_quantity=0,
                     restored_evidence=baseline['capture_id'],add_outcome='not_applied_empty_cart_verified')
        self.save(state)

    def defer_below_minimum(self, record):
        """User-approved exception: restored, under minimum, unknowns remain NULL."""
        state=self.read()
        if (not state or state['status']!='incomplete_restored' or state.get('owned_quantity')!=0
            or not state.get('restore_verified')):
            raise ValueError('deferral_requires_restored_cart')
        cart=state.get('cart_readback',{})
        if not cart.get('minimum_order_gap') or money(cart['minimum_order_gap'])<=0 or cart.get('checkout_available'):
            raise ValueError('deferral_requires_evidenced_minimum_order_gap')
        if not cart.get('missing'):raise ValueError('deferral_requires_missing_fields')
        for key,value in state['identity'].items():
            if record.get(key)!=value:raise ValueError('deferred_identity_mismatch')
        for key in AMOUNTS:
            value=cart.get('amounts',{}).get(key)
            if record.get(key)!=value:raise ValueError('deferred_amount_mismatch')
        if record.get('quantity')!=1 or not record.get('target_id') or not record.get('amount_evidence'):
            raise ValueError('deferred_provenance_missing')
        state.update(status='deferred_below_minimum',deferred_record=record,
                     deferral_basis='user_approved_null_backlog_continue',policy_decision_pending=False)
        folder=self.directory/'deferred_items';folder.mkdir(exist_ok=True)
        key=state.get('item_transaction_id') or uuid4().hex
        tmp=folder/(key+'.tmp');tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
        os.replace(tmp,folder/(key+'.json'));self.save(state)

    def quote(self, quote):
        state = self.read()
        if state['status'] != 'in_cart':
            raise ValueError('single_item_cart_not_verified')
        for key, value in state['identity'].items():
            if quote.get(key) != value:
                raise ValueError('quote_identity_mismatch:' + key)
        state['candidate_quote'] = quote
        self.save(state)  # preserve failed/incomplete quote too
        normalized = validate_quote(quote)
        state['quote'] = {**quote, **normalized}
        state['status'] = 'quoted_needs_restore'
        self.save(state)

    def prepare_restore(self, identity, quantity, capture_id, *, device_allowed):
        state = self.read()
        if not device_allowed:
            raise ValueError('blocked_no_cleanup_actions')
        if state['status'] not in {'in_cart','quoted_needs_restore'} or state['owned_quantity'] != 1:
            raise ValueError('restore_not_owned')
        if identity != state['identity'] or quantity != 1 or not capture_id:
            raise ValueError('cart_changed_hold')
        state.update(status='restore_intent_persisted', restore_before=capture_id)
        self.save(state)

    def restored(self, baseline):
        state = self.read()
        if state['status'] != 'restore_intent_persisted':
            raise ValueError('restore_not_started')
        if baseline.get('item_count') != 0 or not baseline.get('verified_empty') or not baseline.get('capture_id'):
            raise ValueError('restore_not_verified')
        state.update(restore_verified=True, owned_quantity=0, restored_evidence=baseline['capture_id'])
        state['status'] = 'complete' if state.get('quote') else 'incomplete_restored'
        self.save(state)
        if state['status'] == 'complete':
            self.export_complete(state)

    def export_complete(self, state):
        if state.get('status') != 'complete' or not state.get('restore_verified'):
            raise ValueError('incomplete_not_exportable')
        archive=self.directory/'completed_items'
        archive.mkdir(exist_ok=True)
        identity=state.get('item_transaction_id') or hashlib.sha256(json.dumps(
            [state['identity'],state['baseline']],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        archive_path=archive/(identity+'.json')
        temporary=archive_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
        os.replace(temporary,archive_path)
        completed=[json.loads(p.read_text(encoding='utf-8')) for p in sorted(archive.glob('*.json'))]
        if any(s.get('status')!='complete' or not s.get('restore_verified') for s in completed):
            raise ValueError('invalid_completed_archive')
        # Rebuild from durable transactions, never overwrite earlier products or
        # append duplicates on crash recovery. Each variant remains its own row.
        path = self.directory / '逐商品完整报价.csv'
        tmp = path.with_suffix('.tmp')
        with tmp.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=HEADERS)
            writer.writeheader()
            for item in completed:
                writer.writerow({k: item['quote'].get(k) if item['quote'].get(k) is not None else 'NULL' for k in HEADERS})
        os.replace(tmp, path)
